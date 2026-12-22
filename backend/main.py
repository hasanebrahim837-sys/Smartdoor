"""
Smart Door Access Control System - FastAPI Backend
===================================================
Main application entry point with all API routes.

Endpoints:
  Public:
    POST /api/verify-face       - Verify a face for door access
    GET  /api/door-status       - Get current door status
    GET  /api/access-page       - Serve the access page (QR landing)
    POST /api/session/create    - Create a short-lived QR access session

  Admin (requires JWT token):
    POST /api/auth/login        - Admin login
    POST /api/register-face     - Register a new authorized user
    GET  /api/users             - List registered users
    DELETE /api/users/{id}      - Remove a registered user
    GET  /api/access-logs       - View access history

Run with:
    uvicorn main:app --host 0.0.0.0 --port 8000 --reload
"""

import io
import uuid
import time
import datetime
import logging
import qrcode
import numpy as np
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, status, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from auth import (
    LoginRequest, TokenResponse, AdminUser,
    authenticate_admin, create_access_token, get_current_admin
)
from database import (
    init_db, get_db,
    create_user, get_all_users, get_user_by_id, delete_user, deactivate_user,
    log_access, get_access_logs, get_daily_attendance
)
from face_recognition_module import FaceRecognitionService
from esp32_controller import ESP32Controller

# ============================================================
# LOGGING
# ============================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

# ============================================================
# APP INITIALIZATION
# ============================================================
app = FastAPI(
    title="Smart Door Access Control System",
    description="IoT-based door access using face recognition, ESP32, and Blynk",
    version="1.0.0"
)

# CORS - allow frontend on different ports during development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Services
face_service = FaceRecognitionService(match_threshold=config.FACE_MATCH_THRESHOLD)


def get_esp32_client() -> ESP32Controller:
    """Return an ESP32 controller always using the latest IP and timeout from .env."""
    import os
    config.reload_config()
    current_ip = os.getenv("ESP32_IP", config.ESP32_IP)
    current_timeout = int(os.getenv("ESP32_TIMEOUT", str(config.ESP32_TIMEOUT)))
    return ESP32Controller(
        esp32_ip=current_ip,
        api_secret=config.ESP32_API_SECRET,
        port=config.ESP32_PORT,
        timeout=current_timeout
    )


# Short-lived QR session store: {session_token: expiry_timestamp}
qr_sessions: dict = {}

# ============================================================
# STATIC FILES (Frontend)
# ============================================================
frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")


# ============================================================
# STARTUP
# ============================================================
@app.on_event("startup")
async def startup_event():
    """Initialize database on startup."""
    init_db()
    logger.info("Smart Door Backend started")
    logger.info(f"ESP32 target: {config.ESP32_IP}:{config.ESP32_PORT}")


# ============================================================
# SCHEMAS
# ============================================================
class DetectFaceRequest(BaseModel):
    image: str = Field(..., description="Base64-encoded camera frame")


class DetectFaceResponse(BaseModel):
    face_detected: bool


class VerifyFaceRequest(BaseModel):
    image: str = Field(..., description="Base64-encoded face image")
    session_token: Optional[str] = Field(None, description="QR session token")


class VerifyFaceResponse(BaseModel):
    access_granted: bool
    user_name: Optional[str] = None
    confidence: Optional[float] = None
    message: str


class RegisterFaceRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Person's name")
    image: str = Field(..., description="Base64-encoded face image")


class UserResponse(BaseModel):
    id: int
    name: str
    created_at: str
    is_active: bool


class AccessLogResponse(BaseModel):
    id: int
    timestamp: str
    user_name: Optional[str]
    access_granted: bool
    confidence: Optional[float]
    method: str
    details: Optional[str]


class DoorStatusResponse(BaseModel):
    status: str
    door: str


class SessionResponse(BaseModel):
    session_token: str
    expires_in: int


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def validate_session(token: Optional[str]) -> bool:
    """Validate a QR session token. Returns True if valid or if sessions are disabled."""
    if token is None:
        # Allow direct access during development; enforce in production
        return True
    
    if token not in qr_sessions:
        return False
    
    if time.time() > qr_sessions[token]:
        # Session expired - clean up
        del qr_sessions[token]
        return False
    
    return True


def cleanup_expired_sessions():
    """Remove expired sessions from the store."""
    current_time = time.time()
    expired = [k for k, v in qr_sessions.items() if current_time > v]
    for k in expired:
        del qr_sessions[k]


# ============================================================
# PUBLIC ENDPOINTS
# ============================================================

@app.get("/")
@app.get("/admin")
@app.get("/api/access-page")
async def root():
    """Serve the access / admin web application."""
    index_path = frontend_dir / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "Smart Door Access Control System API", "docs": "/docs"}


@app.get("/api/qr-code")
async def get_qr_code(
    request: Request,
    with_session: bool = False,
    custom_url: Optional[str] = None
):
    """
    Generate a QR code image (PNG) pointing to the door access page.
    - custom_url: Optional public or LAN URL (e.g. ngrok or local IP)
    - with_session: If True, attaches a short-lived security token
    """
    cleanup_expired_sessions()
    
    # Base URL: either provided custom URL, configured BASE_URL, or auto-detected
    config.reload_config()
    if custom_url and custom_url.strip():
        base = custom_url.strip().rstrip("/")
    elif config.BASE_URL and config.BASE_URL.strip() and "localhost" not in config.BASE_URL:
        base = config.BASE_URL.strip().rstrip("/")
    else:
        base = str(request.base_url).rstrip("/")
        
    target_url = f"{base}/"
    if with_session:
        token = str(uuid.uuid4())
        expiry = time.time() + config.QR_SESSION_EXPIRY_SECONDS
        qr_sessions[token] = expiry
        target_url = f"{base}/?session={token}"

    # Generate QR Code image
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(target_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1e293b", back_color="white")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"X-Target-URL": target_url}
    )


@app.get("/api/qr-info")
async def get_qr_info(
    request: Request,
    with_session: bool = False,
    custom_url: Optional[str] = None
):
    """Get metadata about the QR target URL and session."""
    cleanup_expired_sessions()
    config.reload_config()
    if custom_url and custom_url.strip():
        base = custom_url.strip().rstrip("/")
    elif config.BASE_URL and config.BASE_URL.strip() and "localhost" not in config.BASE_URL:
        base = config.BASE_URL.strip().rstrip("/")
    else:
        base = str(request.base_url).rstrip("/")
        
    token = None
    target_url = f"{base}/"
    if with_session:
        token = str(uuid.uuid4())
        expiry = time.time() + config.QR_SESSION_EXPIRY_SECONDS
        qr_sessions[token] = expiry
        target_url = f"{base}/?session={token}"

    return {
        "target_url": target_url,
        "qr_image_url": f"/api/qr-code?with_session={'true' if with_session else 'false'}" + (f"&custom_url={base}" if custom_url else ""),
        "session_token": token,
        "expires_in": config.QR_SESSION_EXPIRY_SECONDS if with_session else None
    }


@app.post("/api/session/create")
async def create_session():
    """
    Create a short-lived session token for QR code access.
    The QR code encodes a URL with this token.
    """
    cleanup_expired_sessions()
    
    token = str(uuid.uuid4())
    expiry = time.time() + config.QR_SESSION_EXPIRY_SECONDS
    qr_sessions[token] = expiry
    
    logger.info(f"Created QR session: {token[:8]}... (expires in {config.QR_SESSION_EXPIRY_SECONDS}s)")
    
    return SessionResponse(
        session_token=token,
        expires_in=config.QR_SESSION_EXPIRY_SECONDS
    )


@app.post("/api/detect-face", response_model=DetectFaceResponse)
async def detect_face(request: DetectFaceRequest):
    """
    Lightweight endpoint to check if a face is visible in the camera frame.
    Used for automatic face scanning without logging failed attempts.
    """
    image = face_service.decode_image(request.image)
    if image is None:
        return DetectFaceResponse(face_detected=False)

    return DetectFaceResponse(face_detected=face_service.has_face(image))


@app.post("/api/verify-face", response_model=VerifyFaceResponse)
async def verify_face(
    request: VerifyFaceRequest,
    db: Session = Depends(get_db)
):
    """
    Verify a face image for door access.
    
    Workflow:
    1. Validate session token (if provided)
    2. Decode the base64 image
    3. Run basic liveness check
    4. Detect and encode the face
    5. Compare against all registered users
    6. If match found: unlock door via ESP32
    7. Log the access attempt
    """
    # 1. Validate session
    if not validate_session(request.session_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired session. Please scan the QR code again."
        )
    
    # 2. Decode image
    image = face_service.decode_image(request.image)
    if image is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image data. Please try again."
        )
    
    # 3. Detect faces once, then run basic liveness check + encoding
    face_locations = face_service.detect_faces(image)
    if not face_service.basic_liveness_check(image, face_locations=face_locations):
        log_access(db, access_granted=False, details="Failed liveness check")
        return VerifyFaceResponse(
            access_granted=False,
            message="Face verification failed. Please ensure good lighting and face the camera directly."
        )
    
    # 4. Encode the face (reusing detected face_locations)
    test_encoding = face_service.encode_face(image, face_locations=face_locations)
    if test_encoding is None:
        log_access(db, access_granted=False, details="No face detected in image")
        return VerifyFaceResponse(
            access_granted=False,
            message="No face detected. Please position your face clearly in the camera."
        )
    
    # 5. Get all registered users and compare
    users = get_all_users(db, active_only=True)
    known_encodings = []
    for user in users:
        encoding = face_service.bytes_to_encoding(user.face_encoding)
        known_encodings.append((user.id, user.name, encoding))
    
    match = face_service.find_match(test_encoding, known_encodings)
    
    if match:
        user_id, user_name, confidence = match
        
        # 6. Unlock the door
        esp32 = get_esp32_client()
        try:
            esp32_response = esp32.unlock(source="face_recognition")
            door_action = "Door unlocked"
            logger.info(f"Door unlocked for {user_name} (ESP32: {esp32_response})")
        except (ConnectionError, TimeoutError) as e:
            door_action = f"Face verified but door control failed: {e}"
            logger.error(f"ESP32 communication failed: {e}")
        except RuntimeError as e:
            door_action = f"Face verified but door control error: {e}"
            logger.error(f"ESP32 error: {e}")
        
        # 7. Log successful access
        log_access(
            db,
            access_granted=True,
            user_name=user_name,
            user_id=user_id,
            confidence=confidence,
            details=door_action
        )
        
        # Invalidate session after successful use
        if request.session_token and request.session_token in qr_sessions:
            del qr_sessions[request.session_token]
        
        return VerifyFaceResponse(
            access_granted=True,
            user_name=user_name,
            confidence=round(confidence, 4),
            message=f"Welcome, {user_name}! {door_action}."
        )
    
    else:
        # Unauthorized - notify via ESP32/Blynk
        try:
            esp32 = get_esp32_client()
            esp32.notify_unauthorized()
        except Exception as e:
            logger.error(f"Failed to send unauthorized notification: {e}")
        
        # Log failed access
        log_access(
            db,
            access_granted=False,
            details="Face not recognized"
        )
        
        return VerifyFaceResponse(
            access_granted=False,
            message="Access denied. You are not registered in the system."
        )


@app.get("/api/door-status", response_model=DoorStatusResponse)
async def get_door_status():
    """Get the current door status from the ESP32."""
    try:
        esp32 = get_esp32_client()
        status_data = esp32.get_status()
        return DoorStatusResponse(**status_data)
    except (ConnectionError, TimeoutError) as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Cannot reach door controller: {e}"
        )
    except RuntimeError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Door controller error: {e}"
        )


# ============================================================
# AUTH ENDPOINTS
# ============================================================

@app.post("/api/auth/login", response_model=TokenResponse)
async def admin_login(request: LoginRequest):
    """Authenticate admin and return JWT token."""
    admin = authenticate_admin(request.username, request.password)
    if not admin:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
    
    token = create_access_token(admin.username)
    return TokenResponse(access_token=token)


# ============================================================
# ADMIN ENDPOINTS
# ============================================================

@app.post("/api/register-face", response_model=UserResponse)
async def register_face(
    request: RegisterFaceRequest,
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Register a new authorized user (admin only).
    Captures their face encoding for future verification.
    """
    # Decode and process the image
    image = face_service.decode_image(request.image)
    if image is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image data"
        )
    
    # Encode the face
    encoding = face_service.encode_face(image)
    if encoding is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No face detected in the image. Please try again with a clear face photo."
        )
    
    # Store as bytes
    encoding_bytes = face_service.encoding_to_bytes(encoding)
    
    # Create user in database
    user = create_user(db, name=request.name, face_encoding=encoding_bytes)
    
    logger.info(f"Admin '{admin.username}' registered new user: {request.name}")
    
    return UserResponse(
        id=user.id,
        name=user.name,
        created_at=user.created_at.isoformat(),
        is_active=user.is_active
    )


@app.get("/api/users", response_model=list)
async def list_users(
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """List all registered users (admin only)."""
    users = get_all_users(db, active_only=False)
    return [
        UserResponse(
            id=u.id,
            name=u.name,
            created_at=u.created_at.isoformat(),
            is_active=u.is_active
        )
        for u in users
    ]


@app.delete("/api/users/{user_id}")
async def remove_user(
    user_id: int,
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Remove a registered user (admin only)."""
    user = get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    
    delete_user(db, user_id)
    logger.info(f"Admin '{admin.username}' deleted user: {user.name} (ID: {user_id})")
    
    return {"message": f"User '{user.name}' has been removed", "user_id": user_id}


@app.get("/api/access-logs", response_model=list)
async def list_access_logs(
    limit: int = 50,
    offset: int = 0,
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get access logs (admin only)."""
    logs = get_access_logs(db, limit=limit, offset=offset)
    return [
        AccessLogResponse(
            id=log.id,
            timestamp=log.timestamp.isoformat(),
            user_name=log.user_name,
            access_granted=log.access_granted,
            confidence=log.confidence,
            method=log.method,
            details=log.details
        )
        for log in logs
    ]


@app.get("/api/attendance")
async def get_attendance(
    date: Optional[str] = None,
    tz_offset: int = 0,
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """
    Get daily student attendance summary (admin only).
    - date: YYYY-MM-DD in local time (defaults to today)
    - tz_offset: Browser's getTimezoneOffset() in minutes (UTC - local)
    """
    if date:
        try:
            local_day = datetime.datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date format. Use YYYY-MM-DD."
            )
    else:
        now_local = datetime.datetime.utcnow() - datetime.timedelta(minutes=tz_offset)
        local_day = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        date = local_day.strftime("%Y-%m-%d")

    start_utc = local_day + datetime.timedelta(minutes=tz_offset)
    end_utc = start_utc + datetime.timedelta(days=1)

    records = get_daily_attendance(db, start_utc=start_utc, end_utc=end_utc)
    present_count = sum(1 for r in records if r["status"] == "present")
    total_students = len(records)

    return {
        "date": date,
        "total_students": total_students,
        "present_count": present_count,
        "absent_count": total_students - present_count,
        "records": records,
    }


# ============================================================
# ENTRY POINT
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=config.BACKEND_HOST,
        port=config.BACKEND_PORT,
        reload=True
    )

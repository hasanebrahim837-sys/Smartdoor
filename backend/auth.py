"""
Authentication Module
=====================
Handles admin authentication using JWT tokens.
"""

import datetime
import logging
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from config import SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD, ACCESS_TOKEN_EXPIRE_MINUTES

logger = logging.getLogger(__name__)

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT configuration
ALGORITHM = "HS256"
security = HTTPBearer()


# ============================================================
# SCHEMAS
# ============================================================

class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = ACCESS_TOKEN_EXPIRE_MINUTES * 60


class AdminUser(BaseModel):
    username: str


# ============================================================
# PASSWORD HELPERS
# ============================================================

# Hash the default admin password at startup
_admin_password_hash = pwd_context.hash(ADMIN_PASSWORD)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a hash."""
    return pwd_context.verify(plain_password, hashed_password)


def authenticate_admin(username: str, password: str) -> Optional[AdminUser]:
    """
    Authenticate an admin user.
    Currently supports a single admin configured via environment variables.
    """
    if username == ADMIN_USERNAME and verify_password(password, _admin_password_hash):
        return AdminUser(username=username)
    return None


# ============================================================
# JWT TOKEN HELPERS
# ============================================================

def create_access_token(username: str) -> str:
    """Create a JWT access token for the admin."""
    expire = datetime.datetime.utcnow() + datetime.timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": username,
        "exp": expire,
        "type": "access"
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    logger.info(f"Created access token for {username}")
    return token


def decode_access_token(token: str) -> Optional[str]:
    """
    Decode and validate a JWT token.
    Returns the username if valid, None otherwise.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
        return username
    except JWTError:
        return None


# ============================================================
# FASTAPI DEPENDENCIES
# ============================================================

async def get_current_admin(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> AdminUser:
    """
    FastAPI dependency that extracts and validates the admin JWT token.
    Use this to protect admin-only endpoints.
    
    Usage:
        @app.get("/admin/endpoint")
        async def admin_endpoint(admin: AdminUser = Depends(get_current_admin)):
            ...
    """
    token = credentials.credentials
    username = decode_access_token(token)
    
    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    return AdminUser(username=username)

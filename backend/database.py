"""
Database Module
===============
PostgreSQL database operations using SQLAlchemy.
Manages user registration, face encodings, and access logs.
"""

import datetime
import logging
from typing import List, Optional

from sqlalchemy import (
    create_engine, Column, Integer, String, DateTime,
    Boolean, LargeBinary, Text, Float
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config import DATABASE_URL

logger = logging.getLogger(__name__)

# SQLAlchemy setup
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


# ============================================================
# MODELS
# ============================================================

class RegisteredUser(Base):
    """A user authorized to access the door."""
    __tablename__ = "registered_users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    is_active = Column(Boolean, default=True)
    # Face encoding stored as binary (numpy array bytes)
    face_encoding = Column(LargeBinary, nullable=False)


class AccessLog(Base):
    """Log of all access attempts (successful and failed)."""
    __tablename__ = "access_logs"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    user_name = Column(String(255), nullable=True)  # None if unknown/unauthorized
    user_id = Column(Integer, nullable=True)
    access_granted = Column(Boolean, nullable=False)
    confidence = Column(Float, nullable=True)
    method = Column(String(50), default="face_recognition")
    details = Column(Text, nullable=True)


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

def init_db():
    """Create all tables if they don't exist."""
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables initialized")


def get_db() -> Session:
    """Get a database session. Use as a dependency or context manager."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ============================================================
# USER OPERATIONS
# ============================================================

def create_user(db: Session, name: str, face_encoding: bytes) -> RegisteredUser:
    """Register a new authorized user with their face encoding."""
    user = RegisteredUser(
        name=name,
        face_encoding=face_encoding
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info(f"Registered new user: {name} (ID: {user.id})")
    return user


def get_all_users(db: Session, active_only: bool = True) -> List[RegisteredUser]:
    """Get all registered users."""
    query = db.query(RegisteredUser)
    if active_only:
        query = query.filter(RegisteredUser.is_active == True)
    return query.all()


def get_user_by_id(db: Session, user_id: int) -> Optional[RegisteredUser]:
    """Get a specific user by ID."""
    return db.query(RegisteredUser).filter(RegisteredUser.id == user_id).first()


def deactivate_user(db: Session, user_id: int) -> bool:
    """Deactivate (soft-delete) a user."""
    user = get_user_by_id(db, user_id)
    if user:
        user.is_active = False
        db.commit()
        logger.info(f"Deactivated user: {user.name} (ID: {user_id})")
        return True
    return False


def delete_user(db: Session, user_id: int) -> bool:
    """Permanently delete a user."""
    user = get_user_by_id(db, user_id)
    if user:
        db.delete(user)
        db.commit()
        logger.info(f"Deleted user: {user.name} (ID: {user_id})")
        return True
    return False


# ============================================================
# ACCESS LOG OPERATIONS
# ============================================================

def log_access(
    db: Session,
    access_granted: bool,
    user_name: Optional[str] = None,
    user_id: Optional[int] = None,
    confidence: Optional[float] = None,
    method: str = "face_recognition",
    details: Optional[str] = None
) -> AccessLog:
    """Record an access attempt."""
    log_entry = AccessLog(
        user_name=user_name,
        user_id=user_id,
        access_granted=access_granted,
        confidence=confidence,
        method=method,
        details=details
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    
    status = "GRANTED" if access_granted else "DENIED"
    logger.info(f"Access {status} for {user_name or 'unknown'}")
    return log_entry


def get_access_logs(
    db: Session,
    limit: int = 50,
    offset: int = 0
) -> List[AccessLog]:
    """Get access logs, most recent first."""
    return (
        db.query(AccessLog)
        .order_by(AccessLog.timestamp.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_daily_attendance(
    db: Session,
    start_utc: datetime.datetime,
    end_utc: datetime.datetime
) -> List[dict]:
    """
    Build daily student attendance from active registered users and granted access logs
    within [start_utc, end_utc).
    """
    users = (
        db.query(RegisteredUser)
        .filter(RegisteredUser.is_active == True)
        .order_by(RegisteredUser.name.asc())
        .all()
    )

    logs = (
        db.query(AccessLog)
        .filter(
            AccessLog.access_granted == True,
            AccessLog.user_id.isnot(None),
            AccessLog.timestamp >= start_utc,
            AccessLog.timestamp < end_utc,
        )
        .order_by(AccessLog.timestamp.asc())
        .all()
    )

    by_user = {}
    for log in logs:
        entry = by_user.get(log.user_id)
        if entry is None:
            by_user[log.user_id] = {
                "first": log.timestamp,
                "last": log.timestamp,
                "count": 1,
            }
        else:
            entry["last"] = log.timestamp
            entry["count"] += 1

    records = []
    for user in users:
        info = by_user.get(user.id)
        if info:
            records.append({
                "user_id": user.id,
                "name": user.name,
                "status": "present",
                "first_check_in": info["first"].isoformat() + "Z",
                "last_check_in": info["last"].isoformat() + "Z",
                "scan_count": info["count"],
            })
        else:
            records.append({
                "user_id": user.id,
                "name": user.name,
                "status": "absent",
                "first_check_in": None,
                "last_check_in": None,
                "scan_count": 0,
            })

    return records

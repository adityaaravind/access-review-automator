"""Database tables. SQLite by default, Postgres via DATABASE_URL."""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import declarative_base
from datetime import datetime, timezone

Base = declarative_base()


def _now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(300), nullable=False)
    role = Column(String(20), nullable=False, default="reviewer")  # admin | reviewer
    created_at = Column(DateTime, default=_now)


class Identity(Base):
    __tablename__ = "identities"
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    email = Column(String(200), unique=True, nullable=False)
    primary_system = Column(String(100), default="")
    role = Column(String(200), default="")
    last_login_days_ago = Column(Integer, default=999)
    mfa_enabled = Column(Boolean, default=False)
    is_admin = Column(Boolean, default=False)
    orphaned = Column(Boolean, default=False)
    manager_email = Column(String(200), default="")
    source = Column(String(50), default="demo")  # demo | imported | github | csv
    created_at = Column(DateTime, default=_now)


class Entitlement(Base):
    __tablename__ = "entitlements"
    id = Column(Integer, primary_key=True)
    email = Column(String(200), nullable=False)
    system = Column(String(100), nullable=False)
    role = Column(String(200), default="")
    source = Column(String(50), default="demo")
    __table_args__ = (UniqueConstraint("email", "system", name="uq_entitlement"),)


class Connector(Base):
    __tablename__ = "connectors"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    category = Column(String(50), default="")
    description = Column(Text, default="")
    auth_method = Column(String(100), default="")
    enabled = Column(Boolean, default=False)
    status = Column(String(50), default="available")  # connected | available | error
    last_sync = Column(String(100), default="")
    identity_count = Column(Integer, default=0)


class Device(Base):
    __tablename__ = "devices"
    id = Column(Integer, primary_key=True)
    device_name = Column(String(200), nullable=False)
    owner_email = Column(String(200), default="")
    owner_name = Column(String(200), default="")
    mdm = Column(String(100), default="")
    os = Column(String(100), default="")
    compliance = Column(String(200), default="")
    last_seen = Column(String(100), default="")
    status = Column(String(50), default="Active")
    source = Column(String(50), default="demo")


class Review(Base):
    __tablename__ = "reviews"
    id = Column(Integer, primary_key=True)
    identity_email = Column(String(200), nullable=False)
    decision = Column(String(20), nullable=False)  # Keep | Revoke
    note = Column(Text, default="")
    reviewer = Column(String(100), default="")
    created_at = Column(DateTime, default=_now)
    __table_args__ = (UniqueConstraint("identity_email", name="uq_review_email"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    actor = Column(String(100), default="")
    action = Column(String(100), nullable=False)  # grant | revoke | revoke-all | device-lock | device-wipe | device-retire | sync | import | login
    target_email = Column(String(200), default="")
    system = Column(String(100), default="")
    result = Column(String(50), default="dry-run")  # dry-run | live | blocked | failed | ok
    dry_run = Column(Boolean, default=True)
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

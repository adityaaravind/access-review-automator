"""Seed demo data (fictional) and dev login accounts.

Demo data comes from app/seed_data.json, which was taken from the
static demo dashboard: 28 fictional identities, 36 connectors, 8 devices.
Nothing here is a real person or a real account.
"""
import json
from pathlib import Path
from sqlalchemy.orm import Session
from . import config
from .auth import hash_password
from .models import Connector, Device, Entitlement, Identity, User

SEED_FILE = Path(__file__).parent / "seed_data.json"


def ensure_users(db: Session):
    admin_hash = config.ADMIN_PASSWORD_HASH or ""
    if not db.query(User).filter(User.username == config.ADMIN_USER).first():
        password = config.ADMIN_PASSWORD or "change-me-beta"
        db.add(User(
            username=config.ADMIN_USER,
            password_hash=admin_hash if admin_hash else hash_password(password),
            role="admin",
        ))
    if not db.query(User).filter(User.username == config.REVIEWER_USER).first():
        db.add(User(
            username=config.REVIEWER_USER,
            password_hash=hash_password(config.REVIEWER_PASSWORD or "change-me-beta"),
            role="reviewer",
        ))
    db.commit()


def seed_demo(db: Session):
    """Load demo data only if the identities table is empty."""
    if db.query(Identity).count() > 0:
        return {"seeded": False, "reason": "identities already exist"}
    data = json.loads(SEED_FILE.read_text())
    for u in data["users"]:
        db.add(Identity(
            name=u["n"], email=u["e"], primary_system=u["s"], role=u["r"],
            last_login_days_ago=int(u["d"]), mfa_enabled=bool(u["mfa"]),
            is_admin=bool(u["admin"]), orphaned=bool(u["orphan"]), source="demo",
        ))
        db.add(Entitlement(email=u["e"], system=u["s"], role=u["r"], source="demo"))
    for c in data["connectors"]:
        db.add(Connector(
            name=c["n"], category=c.get("cat", ""), description=c.get("desc", ""),
            auth_method=c.get("auth", ""), enabled=bool(c.get("on", False)),
            status="connected" if c.get("on") else "available",
            last_sync=c.get("sync", ""), identity_count=int(c.get("ids", 0)),
        ))
    for d in data["devices"]:
        db.add(Device(
            device_name=d["d"], owner_name=d["o"], mdm=d["m"], os=d["os"],
            compliance=d["c"], last_seen=d["seen"], status=d["st"], source="demo",
        ))
    db.commit()
    return {"seeded": True, "identities": len(data["users"]),
            "connectors": len(data["connectors"]), "devices": len(data["devices"])}


def clear_demo(db: Session):
    """Remove demo-source rows only. Imported and GitHub rows stay."""
    n1 = db.query(Identity).filter(Identity.source == "demo").delete()
    n2 = db.query(Entitlement).filter(Entitlement.source == "demo").delete()
    n3 = db.query(Device).filter(Device.source == "demo").delete()
    db.commit()
    return {"cleared": {"identities": n1, "entitlements": n2, "devices": n3}}

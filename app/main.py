"""Access Review Automator — beta backend.

FastAPI + SQLite (Postgres via DATABASE_URL). Serves the static
dashboard at / and the API at /api/...

Safety first, on purpose:
- LIVE_MODE is false by default. Grant/revoke are dry-run unless you
  turn it on, confirm in the UI, and the connector actually supports it.
- Only GitHub read sync is live, and it is read-only.
- Every action is written to the audit log, dry-run or not.
"""
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from . import config
from .auth import create_session, get_current_user, hash_password, require_admin, verify_password
from .connectors import LiveNotImplemented, get_adapter
from .db import get_db, init_db
from .models import AuditLog, Connector, Device, Entitlement, Identity, Review, User
from .seed import clear_demo, ensure_users, seed_demo

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"

app = FastAPI(title="Access Review Automator (beta)", version="0.1.0")


@app.on_event("startup")
def startup():
    init_db()
    from .db import SessionLocal
    db = SessionLocal()
    try:
        ensure_users(db)
        if config.SEED_DEMO:
            seed_demo(db)
    finally:
        db.close()


# ---------- helpers ----------

def _identity_out(i: Identity, db: Session):
    ents = db.query(Entitlement).filter(Entitlement.email == i.email).all()
    review = db.query(Review).filter(Review.identity_email == i.email).first()
    return {
        "name": i.name, "email": i.email, "primary_system": i.primary_system,
        "role": i.role, "last_login_days_ago": i.last_login_days_ago,
        "mfa_enabled": i.mfa_enabled, "is_admin": i.is_admin,
        "orphaned": i.orphaned, "manager_email": i.manager_email,
        "source": i.source,
        "entitlements": [{"system": e.system, "role": e.role} for e in ents],
        "review": review.decision if review else None,
    }


def _log(db: Session, actor, action, target_email="", system="", result="dry-run", dry_run=True, detail=""):
    db.add(AuditLog(actor=actor, action=action, target_email=target_email,
                    system=system, result=result, dry_run=dry_run, detail=detail))
    db.commit()


def _bool(v):
    return str(v).strip().lower() in ("true", "1", "yes", "y")


# ---------- public ----------

@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0", "live_mode": config.LIVE_MODE,
            "demo_mode": config.SEED_DEMO, "github_configured": bool(config.GITHUB_TOKEN and config.GITHUB_ORG)}


@app.post("/api/auth/login")
def login(payload: dict, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.get("username", "")).first()
    if not user or not verify_password(payload.get("password", ""), user.password_hash):
        raise HTTPException(status_code=401, detail="Wrong username or password")
    token = create_session(user.username)
    _log(db, user.username, "login", result="ok", dry_run=False, detail="login")
    resp = JSONResponse({"username": user.username, "role": user.role})
    resp.set_cookie("ara_session", token, httponly=True, samesite="lax", max_age=8 * 3600, path="/")
    return resp


@app.post("/api/auth/logout")
def logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("ara_session", path="/")
    return resp


@app.get("/api/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"username": user.username, "role": user.role}


# ---------- identities / reviews ----------

@app.get("/api/identities")
def list_identities(q: str = "", source: str = "", db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    query = db.query(Identity)
    if q:
        query = query.filter(Identity.email.contains(q) | Identity.name.contains(q))
    if source:
        query = query.filter(Identity.source == source)
    return [_identity_out(i, db) for i in query.order_by(Identity.name).all()]


@app.get("/api/identities/{email}")
def get_identity(email: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    i = db.query(Identity).filter(Identity.email == email).first()
    if not i:
        raise HTTPException(status_code=404, detail="Identity not found")
    return _identity_out(i, db)


@app.get("/api/connectors")
def list_connectors(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [{"name": c.name, "category": c.category, "description": c.description,
             "auth_method": c.auth_method, "enabled": c.enabled, "status": c.status,
             "last_sync": c.last_sync, "identity_count": c.identity_count}
            for c in db.query(Connector).order_by(Connector.name).all()]


@app.get("/api/devices")
def list_devices(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [{"id": d.id, "device_name": d.device_name, "owner_email": d.owner_email,
             "owner_name": d.owner_name, "mdm": d.mdm, "os": d.os,
             "compliance": d.compliance, "last_seen": d.last_seen,
             "status": d.status, "source": d.source}
            for d in db.query(Device).order_by(Device.device_name).all()]


@app.get("/api/reviews")
def list_reviews(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [{"identity_email": r.identity_email, "decision": r.decision,
             "note": r.note, "reviewer": r.reviewer,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in db.query(Review).all()]


@app.post("/api/reviews")
def save_review(payload: dict, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    email = payload.get("identity_email", "")
    decision = payload.get("decision", "")
    if decision not in ("Keep", "Revoke"):
        raise HTTPException(status_code=400, detail="decision must be Keep or Revoke")
    if not db.query(Identity).filter(Identity.email == email).first():
        raise HTTPException(status_code=404, detail="Identity not found")
    existing = db.query(Review).filter(Review.identity_email == email).first()
    if existing:
        existing.decision = decision
        existing.note = payload.get("note", "")
        existing.reviewer = user.username
        existing.created_at = datetime.now(timezone.utc)
    else:
        db.add(Review(identity_email=email, decision=decision,
                      note=payload.get("note", ""), reviewer=user.username))
    db.commit()
    _log(db, user.username, "review", target_email=email, result="ok", dry_run=False,
         detail=f"Decision: {decision}")
    return {"ok": True, "identity_email": email, "decision": decision}


@app.get("/api/audit-log")
def audit_log(limit: int = 100, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
    return [{"id": r.id, "actor": r.actor, "action": r.action, "target_email": r.target_email,
             "system": r.system, "result": r.result, "dry_run": r.dry_run,
             "detail": r.detail, "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows]


# ---------- actions: grant / revoke / device ----------

@app.post("/api/actions")
def do_action(payload: dict, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    email = payload.get("email", "")
    system = payload.get("system", "")
    action = payload.get("action", "")  # grant | revoke | revoke-all
    dry_run = payload.get("dry_run", True)
    confirm = payload.get("confirm", False)
    if action not in ("grant", "revoke", "revoke-all"):
        raise HTTPException(status_code=400, detail="action must be grant, revoke or revoke-all")
    if not confirm:
        raise HTTPException(status_code=400, detail="Confirm the action first (confirm=true). Human approval is required.")
    if not db.query(Identity).filter(Identity.email == email).first():
        raise HTTPException(status_code=404, detail="Identity not found")
    # Live mode is opt-in and still refuses stubs.
    if not dry_run:
        if not config.LIVE_MODE:
            _log(db, user.username, action, email, system, "blocked", False,
                 "Live action refused: LIVE_MODE is false")
            raise HTTPException(status_code=400, detail="LIVE_MODE is off. This is a dry-run only. Set LIVE_MODE=true to enable live actions.")
        adapter = get_adapter(system) if system else None
        if adapter is None or not getattr(adapter, "live_write", False):
            _log(db, user.username, action, email, system, "blocked", False,
                 f"Live {action} is not implemented for {system} in beta")
            raise HTTPException(status_code=501, detail=f"Live {action} is not implemented for {system} in beta.")
    # Dry-run: change the local record only, log it clearly, call no live API.
    if action == "grant":
        if not system:
            raise HTTPException(status_code=400, detail="system is required for grant")
        existing = db.query(Entitlement).filter(Entitlement.email == email, Entitlement.system == system).first()
        if not existing:
            db.add(Entitlement(email=email, system=system, role=payload.get("role", "User"), source="demo" if dry_run else "live"))
            db.commit()
    elif action == "revoke":
        db.query(Entitlement).filter(Entitlement.email == email, Entitlement.system == system).delete()
        db.commit()
    elif action == "revoke-all":
        db.query(Entitlement).filter(Entitlement.email == email).delete()
        db.commit()
    _log(db, user.username, action, email, system or "all systems",
         "dry-run" if dry_run else "live", dry_run,
         f"{action} {'(dry-run, no live API called)' if dry_run else '(live)'}")
    return {"ok": True, "action": action, "email": email, "system": system, "dry_run": dry_run}


@app.post("/api/devices/{device_id}/action")
def device_action(device_id: int, payload: dict, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    action = payload.get("action", "")  # lock | wipe | retire
    if action not in ("lock", "wipe", "retire"):
        raise HTTPException(status_code=400, detail="action must be lock, wipe or retire")
    if not payload.get("confirm"):
        raise HTTPException(status_code=400, detail="Confirm the action first (confirm=true).")
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    dry_run = payload.get("dry_run", True)
    if not dry_run and not config.LIVE_MODE:
        raise HTTPException(status_code=400, detail="LIVE_MODE is off. Dry-run only.")
    device.status = {"lock": "Locked", "wipe": "Wiped", "retire": "Retired"}[action]
    db.commit()
    _log(db, user.username, f"device-{action}", device.owner_email, device.mdm,
         "dry-run" if dry_run else "live", dry_run,
         f"{action} {device.device_name} (dry-run, no live MDM API called)" if dry_run else f"{action} {device.device_name}")
    return {"ok": True, "device": device.device_name, "status": device.status, "dry_run": dry_run}


# ---------- import / sync / demo ----------

@app.post("/api/import/csv")
async def import_csv(kind: str = "identities", file: UploadFile = File(...),
                     db: Session = Depends(get_db), user: User = Depends(require_admin)):
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="Empty CSV")
    # Accept common header names.
    def pick(row, *names):
        for n in names:
            if n in row and row[n]:
                return row[n]
        return ""
    imported = 0
    errors = []
    for idx, row in enumerate(reader, start=2):
        try:
            if kind == "identities":
                email = pick(row, "email", "Email", "user_email")
                if not email:
                    errors.append(f"row {idx}: no email"); continue
                existing = db.query(Identity).filter(Identity.email == email).first()
                vals = dict(name=pick(row, "name", "Name", "full_name") or email,
                            primary_system=pick(row, "primary_system", "system", "primary_system_name"),
                            role=pick(row, "role", "Role"),
                            last_login_days_ago=int(pick(row, "last_login_days_ago", "days_since_login") or 999),
                            mfa_enabled=_bool(pick(row, "mfa_enabled", "mfa")),
                            is_admin=_bool(pick(row, "is_admin", "admin")),
                            orphaned=_bool(pick(row, "orphaned", "orphan")),
                            manager_email=pick(row, "manager_email", "manager"),
                            source="imported")
                if existing:
                    for k, v in vals.items():
                        setattr(existing, k, v)
                else:
                    db.add(Identity(email=email, **vals))
                imported += 1
            elif kind == "entitlements":
                email = pick(row, "email", "user_email")
                system = pick(row, "system", "System")
                if not email or not system:
                    errors.append(f"row {idx}: email and system required"); continue
                if not db.query(Entitlement).filter(Entitlement.email == email, Entitlement.system == system).first():
                    db.add(Entitlement(email=email, system=system, role=pick(row, "role", "Role"), source="imported"))
                imported += 1
            elif kind == "devices":
                name = pick(row, "device_name", "device", "name")
                if not name:
                    errors.append(f"row {idx}: no device_name"); continue
                db.add(Device(device_name=name, owner_email=pick(row, "owner_email", "email"),
                              owner_name=pick(row, "owner_name", "owner"), mdm=pick(row, "mdm", "MDM"),
                              os=pick(row, "os", "OS"), compliance=pick(row, "compliance", ""),
                              last_seen=pick(row, "last_seen", ""), status=pick(row, "status", "Active"),
                              source="imported"))
                imported += 1
            else:
                raise HTTPException(status_code=400, detail="kind must be identities, entitlements or devices")
        except Exception as e:
            errors.append(f"row {idx}: {e}")
    db.commit()
    _log(db, user.username, "import", result="ok", dry_run=False, detail=f"Imported {imported} {kind} rows from {file.filename}")
    return {"ok": True, "kind": kind, "imported": imported, "errors": errors[:20]}


@app.post("/api/sync/github")
def sync_github(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    adapter = get_adapter("GitHub")
    try:
        members = adapter.sync_read()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        _log(db, user.username, "sync", "", "GitHub", "failed", False, str(e))
        raise HTTPException(status_code=502, detail=f"GitHub sync failed: {e}")
    count = 0
    for m in members:
        email = m["email"]
        existing = db.query(Identity).filter(Identity.email == email).first()
        if existing:
            existing.source = "github"
        else:
            db.add(Identity(name=m["name"], email=email, primary_system="GitHub",
                            role=m["role"], last_login_days_ago=999, mfa_enabled=False,
                            is_admin=False, orphaned=False, source="github"))
            count += 1
    conn = db.query(Connector).filter(Connector.name == "GitHub").first()
    if conn:
        conn.status = "connected"
        conn.last_sync = "just now"
        conn.identity_count = len(members)
    db.commit()
    _log(db, user.username, "sync", "", "GitHub", "ok", False, f"Read-only sync: {len(members)} members")
    return {"ok": True, "members": len(members), "new": count}


@app.post("/api/demo/seed")
def demo_seed(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return seed_demo(db)


@app.post("/api/demo/clear")
def demo_clear(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    return clear_demo(db)


# ---------- exports ----------

CONTROL_MAP = {
    "SOC 2": ["CC6.1", "CC6.6"],
    "ISO 27001": ["A.5.15", "A.8.2"],
    "HIPAA": ["164.312"],
}


@app.get("/api/export/csv")
def export_csv(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Identity).order_by(Identity.name).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "email", "primary_system", "role", "last_login_days_ago",
                "mfa_enabled", "is_admin", "orphaned", "source", "decision"])
    for i in rows:
        review = db.query(Review).filter(Review.identity_email == i.email).first()
        w.writerow([i.name, i.email, i.primary_system, i.role, i.last_login_days_ago,
                    i.mfa_enabled, i.is_admin, i.orphaned, i.source,
                    review.decision if review else ""])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=access-review-register.csv"})


@app.get("/api/export/json")
def export_json(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Identity).order_by(Identity.name).all()
    return {
        "title": "Access Review — evidence pack (beta)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "controls": CONTROL_MAP,
        "identities": [_identity_out(i, db) for i in rows],
        "audit_log": [{"actor": r.actor, "action": r.action, "target_email": r.target_email,
                       "system": r.system, "result": r.result, "dry_run": r.dry_run,
                       "detail": r.detail} for r in db.query(AuditLog).order_by(AuditLog.id).all()],
    }


# ---------- frontend ----------

@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB_DIR / "index.html").read_text()


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

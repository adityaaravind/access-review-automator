"""Smoke tests for the beta backend.

Uses a fresh SQLite file in /tmp for each run, so it never touches
the real data/app.db. Run: python -m pytest tests/ -q
"""
import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp(suffix=".db")
os.environ["SEED_DEMO"] = "0"
os.environ["ADMIN_PASSWORD"] = "test-admin-pass"
os.environ["REVIEWER_PASSWORD"] = "test-reviewer-pass"
os.environ["SECRET_KEY"] = "test-secret"

from fastapi.testclient import TestClient

from app.db import init_db
from app.main import app
from app.seed import ensure_users

init_db()
from app.db import SessionLocal
db = SessionLocal()
ensure_users(db)
db.close()

client = TestClient(app)


def login(username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.cookies


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["live_mode"] is False


def test_auth_required_for_admin_actions():
    r = client.post("/api/actions", json={"email": "a@b.co", "system": "Slack", "action": "revoke", "dry_run": True, "confirm": True})
    assert r.status_code == 401


def test_csv_import_and_review_persistence():
    cookies = login("admin", "test-admin-pass")
    csv_text = "name,email,primary_system,role,last_login_days_ago,mfa_enabled,is_admin,orphaned,manager_email,source\nTest Person,test.person@acme.co,Slack,User,3,true,false,false,,imported\n"
    r = client.post("/api/import/csv?kind=identities", files={"file": ("identities.csv", csv_text, "text/csv")}, cookies=cookies)
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 1
    r = client.get("/api/identities/test.person@acme.co", cookies=cookies)
    assert r.status_code == 200
    assert r.json()["name"] == "Test Person"
    # Reviewer can record a decision, and it persists.
    rc = login("reviewer", "test-reviewer-pass")
    r = client.post("/api/reviews", json={"identity_email": "test.person@acme.co", "decision": "Keep", "note": "checked"}, cookies=rc)
    assert r.status_code == 200, r.text
    r = client.get("/api/identities/test.person@acme.co", cookies=cookies)
    assert r.json()["review"] == "Keep"


def test_dry_run_revoke_does_not_call_live_apis():
    cookies = login("admin", "test-admin-pass")
    # Grant in dry-run mode, then revoke it in dry-run mode.
    r = client.post("/api/actions", json={"email": "test.person@acme.co", "system": "Slack", "action": "grant", "dry_run": True, "confirm": True}, cookies=cookies)
    assert r.status_code == 200, r.text
    assert r.json()["dry_run"] is True
    r = client.post("/api/actions", json={"email": "test.person@acme.co", "system": "Slack", "action": "revoke", "dry_run": True, "confirm": True}, cookies=cookies)
    assert r.status_code == 200
    # Live revoke without LIVE_MODE must be refused, not executed.
    r = client.post("/api/actions", json={"email": "test.person@acme.co", "system": "Slack", "action": "revoke", "dry_run": False, "confirm": True}, cookies=cookies)
    assert r.status_code == 400
    # Audit log must record the dry-run actions.
    r = client.get("/api/audit-log?limit=20", cookies=cookies)
    assert r.status_code == 200
    actions = [(a["action"], a["dry_run"]) for a in r.json()]
    assert ("revoke", True) in actions
    assert ("grant", True) in actions


def test_reviewer_cannot_do_admin_actions():
    rc = login("reviewer", "test-reviewer-pass")
    r = client.post("/api/actions", json={"email": "test.person@acme.co", "system": "Slack", "action": "revoke", "dry_run": True, "confirm": True}, cookies=rc)
    assert r.status_code == 403


def test_frontend_loads():
    r = client.get("/")
    assert r.status_code == 200
    assert "Access Review Automator" in r.text
    assert "backend.js" in r.text

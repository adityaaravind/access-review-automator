# Access Review Automator

Quarterly access reviews are slow because every system keeps its own list. This puts them in one place: who has access to what, what looks wrong, and what to do about it — then exports the evidence an auditor asks for.

This is the beta version. It has a real backend now: a database that saves reviews, a login, an audit log, CSV import, and a read-only GitHub sync. Grant and revoke are dry-run by default.

## Demo

![Access Review Automator demo](docs/demo.gif)

See [docs/how-it-works.md](docs/how-it-works.md) for a short walkthrough: review queue, employee access, connections, devices, and exports.

## What it does

- One review queue: 28 identities across GitHub, AWS IAM and Google Workspace in the demo set
- Flags dormant accounts over 90 days (10), MFA off (8), excess admins (11) and orphaned access (5)
- Search and filter by risk, open a per-user sheet, and record Keep / Revoke decisions
- Employee access view: pick any of the 28 people, see everything they can reach, grant a system or revoke one app in one click, or use Revoke everything for offboarding
- Connections hub: 36 connectors — Okta, Microsoft Entra ID, Google Workspace, JumpCloud, Jamf Pro, Kandji, Intune, GitHub, AWS, Slack and more — plus a custom source through CSV, REST API, SCIM or LDAP
- A single device console for all the MDMs: 8 demo devices from 7 MDMs, with Lock / Wipe / Retire
- Exports a CSV register and a JSON evidence pack, mapped to SOC 2 CC6.1 / CC6.6, ISO 27001 A.5.15 / A.8.2 and HIPAA 164.312

## What it is not

Beta, not a production MDM. Do not run it on production accounts without a dry-run first, a backup, and someone who owns the outcome.

- The connect flow for most systems is a stub. It will tell you it is a stub and refuse a live write, instead of pretending it worked.
- Only GitHub read sync is live, and it is read-only. It never writes to GitHub.
- Grant / revoke / Lock / Wipe / Retire change the local database in dry-run mode. They do not call Okta, Google, JumpCloud or Jamf unless you turn live mode on and that connector actually supports it — most do not yet in this beta.
- The login is a simple local admin / reviewer login with a session cookie. It is not SSO, and it is not a replacement for your company's identity provider.
- The demo data is 28 fictional people at a made-up company. It is labelled as such on the page.

## How to run locally

You need Python 3.11 or newer.

```
cp .env.example .env
# Change the passwords and SECRET_KEY in .env first.
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open http://127.0.0.1:8000 in your browser.

Default dev logins (only if you leave ADMIN_PASSWORD in .env):

- admin / change-me-beta — can grant, revoke, import, sync and clear demo data
- reviewer / change-me-beta — can record Keep / Revoke decisions, cannot do live actions

Change both passwords before you show this to anyone else. To set a proper admin password:

```
python3 tools/hash_password.py
```

Paste the output into .env as ADMIN_PASSWORD_HASH, and remove ADMIN_PASSWORD.

## How to run with Docker

```
cp .env.example .env
# Change the passwords and SECRET_KEY in .env first.
docker compose up --build
```

Then open http://127.0.0.1:8000. The database lives in ./data/app.db on your machine, through a volume.

## How to try demo data

The first run loads the 28 fictional identities, 36 connectors and 8 devices. Log in as admin and work through the queue.

To start empty instead, set SEED_DEMO=0 in .env before the first run, or log in as admin and use the "Demo data: on" button in the top bar to clear it. You can re-seed it with:

```
curl -X POST http://127.0.0.1:8000/api/demo/seed -b cookies.txt
```

## How to import real data

Use the sample files in data/samples/ to see the format, then bring your own CSV with the same columns.

Identities: name, email, primary_system, role, last_login_days_ago, mfa_enabled, is_admin, orphaned, manager_email, source

Entitlements: email, system, role

Devices: device_name, owner_email, owner_name, mdm, os, compliance, last_seen, status

Import as admin:

```
curl -X POST "http://127.0.0.1:8000/api/import/csv?kind=identities" \
  -b cookies.txt -F "file=@your-identities.csv"
```

Use kind=entitlements or kind=devices for the other two files. The import writes who did it to the audit log.

## How to connect GitHub read-only

1. Make a GitHub personal access token with read-only org member access. Do not give it write access.
2. Put it in .env:

```
GITHUB_TOKEN=your-token-here
GITHUB_ORG=your-org-name
```

3. Restart, log in as admin, and run:

```
curl -X POST http://127.0.0.1:8000/api/sync/github -b cookies.txt
```

It lists org members, teams and repos, and adds any new members to the queue with source "github". It does not change anything in GitHub.

## How to enable live mode safely

Do not do this on production first.

1. Read the connector code in app/connectors.py for the system you want. If it is a stub, live mode will still refuse it.
2. Set LIVE_MODE=true in .env, and set that connector's credentials in .env.
3. Restart, log in as admin, and try one grant or revoke with confirm=true on a test account.
4. Check /api/audit-log. Every action is logged with who did it, what, when, and whether it was dry-run or live.

Live mode is off by default for a reason. Dry-run is the safe default.

## API

All of these need a login, except /api/health. Admin-only is marked.

- GET /api/health — status, live mode, GitHub configured
- POST /api/auth/login — {username, password}, sets a session cookie
- GET /api/auth/me — who you are
- GET /api/identities — list, with ?q= and ?source=
- GET /api/identities/{email} — one person and their entitlements
- GET /api/connectors — the 36 connectors and their status
- GET /api/devices — the device console
- GET /api/reviews — decisions so far
- POST /api/reviews — {identity_email, decision: Keep|Revoke, note} (reviewer or admin)
- POST /api/actions — {email, system, action: grant|revoke|revoke-all, dry_run: true, confirm: true} (admin only)
- POST /api/devices/{id}/action — {action: lock|wipe|retire, dry_run: true, confirm: true} (admin only)
- POST /api/import/csv?kind=identities|entitlements|devices — file upload (admin only)
- POST /api/sync/github — read-only GitHub sync (admin only)
- GET /api/audit-log — who did what, when
- GET /api/export/csv — the review register
- GET /api/export/json — the evidence pack with control mapping
- POST /api/demo/seed and POST /api/demo/clear (admin only)

## Architecture

- web/index.html — the dashboard page, copied from the static demo, plus web/backend.js which talks to the API
- app/main.py — FastAPI app, routes, exports, static serving
- app/models.py — tables: users, identities, entitlements, connectors, devices, reviews, audit log
- app/db.py — SQLite by default (data/app.db), Postgres if you set DATABASE_URL
- app/auth.py — local login, PBKDF2 password hashing, session cookies
- app/connectors.py — one interface per connector: sync_read, grant, revoke. GitHub is real and read-only. The rest are stubs.
- app/seed.py — loads the fictional demo data and the dev logins
- data/samples/ — fictional CSVs in the import format

## Connector list

Identity and SSO: Okta, Microsoft Entra ID, Google Workspace, Auth0, Ping Identity, OneLogin. Cloud: AWS IAM, Microsoft Azure, Google Cloud, Cloudflare, Datadog. Code: GitHub, GitLab, Bitbucket. MDM: JumpCloud, Jamf Pro, Kandji, Microsoft Intune, Mosyle, Workspace ONE, Hexnode. SaaS: Slack, Salesforce, Atlassian, Zoom, Notion, Dropbox / Box, HubSpot, Zendesk, ServiceNow. HR and finance: Workday, BambooHR, Rippling, Stripe, NetSuite. Security: Duo Security, 1Password / Bitwarden, CrowdStrike, SentinelOne. Plus a custom source through CSV, REST API, SCIM or LDAP.

## Limitations

- Most connectors are stubs in this beta. They sync nothing live yet.
- No SSO, no multi-tenancy, no email notifications, no scheduled sync.
- The session is stored in memory, so a restart logs everyone out.
- SQLite is fine for a small beta test. Use Postgres (DATABASE_URL) if more than a few people use it at once.
- This is not legal or audit advice. Check with your auditor before you rely on an export.

## Tests

```
.venv/bin/python -m pytest tests/ -q
```

The tests cover CSV import, review decision saving, dry-run revoke not calling live APIs, audit log writes, and admin actions needing a login.

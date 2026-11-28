# How it works

Access Review Automator puts every system's access list in one place, so a
security person can review it, fix it, and prove it to an auditor — without
opening ten different admin consoles.

Watch it run: [docs/demo.gif](demo.gif)

## What it does, in 30 seconds

1. **Review queue.** One list of everyone with access: 28 fictional people in
   the demo set. Each person is flagged if they are dormant over 90 days, have
   MFA off, hold admin rights, or have orphaned access.
2. **Decide.** Open a person, read what they can reach, and record Keep or
   Revoke. Every decision is saved and shows up in the review progress.
3. **Employee access.** Pick any employee and see everything they hold across
   all 36 connectors — GitHub, Google Workspace, Okta, JumpCloud, Jamf, AWS,
   Slack and more. Grant a system, revoke one app, or use Revoke everything
   for offboarding, in one click.
4. **Connections.** One hub for all the systems: Identity and SSO, Cloud,
   Code, MDM and devices, SaaS, HR and finance, Security. Connect a system
   with OAuth, an API token, or SCIM / CSV. Anything else can be added as a
   custom source through CSV, REST API, SCIM or LDAP.
5. **Devices.** One console for all the MDMs: 8 demo devices from 7 MDMs,
   with Lock, Wipe and Retire.
6. **Evidence.** Export a CSV register and a JSON evidence pack, mapped to
   SOC 2 CC6.1 / CC6.6, ISO 27001 A.5.15 / A.8.2 and HIPAA 164.312. Every
   action is written to the audit log with who did it, when, and whether it
   was a dry-run or live.

## Run it with Docker

```
cp .env.example .env
# Change the passwords and SECRET_KEY in .env first.
docker compose up --build
```

Then open http://127.0.0.1:8000. The database lives in ./data/app.db on your
machine, through a volume. Stop it with `docker compose down`.

Without Docker:

```
cp .env.example .env
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Try the demo data

The first run loads 28 fictional identities, 36 connectors and 8 devices.
Log in as admin / change-me-beta (dev defaults only — change them first)
and work through the queue. To start empty instead, set SEED_DEMO=0 in
.env before the first run.

## Import a CSV

Use the files in data/samples/ to see the format. Identities need: name,
email, primary_system, role, last_login_days_ago, mfa_enabled, is_admin,
orphaned, manager_email, source. Entitlements need: email, system, role.
Devices need: device_name, owner_email, owner_name, mdm, os, compliance,
last_seen, status. Import as admin from /api/import/csv, or follow the
examples in the README. The import is written to the audit log.

## Connect GitHub read-only

1. Make a GitHub personal access token with read-only org member access.
   Do not give it write access.
2. Put it in .env as GITHUB_TOKEN and GITHUB_ORG, then restart.
3. Log in as admin and run POST /api/sync/github.

It lists org members, teams and repos, and adds new members to the queue.
It never writes to GitHub.

## Beta limits — read this before a company test

- This is a beta, not a production MDM. Do not run it on production
  accounts without a dry-run first, a backup, and someone who owns the
  outcome.
- Grant, revoke, Lock, Wipe and Retire are dry-run by default
  (LIVE_MODE=false). They change the local database and the audit log, but
  they do not call Okta, Google, JumpCloud or Jamf.
- Only GitHub sync is live, and it is read-only. The other 35 connectors
  are pluggable stubs. A stub refuses a live write with a 501 instead of
  pretending it worked.
- The login is a simple local admin / reviewer login with a session cookie.
  It is not SSO. Sessions live in memory, so a restart logs everyone out.
- SQLite is fine for a small beta test. Use Postgres (DATABASE_URL) if more
  than a few people use it at once.
- The demo data is 28 fictional people at a made-up company.

"""Pluggable connectors. One interface, dry-run by default.

Every connector must implement sync_read(). Grant/revoke are dry-run
unless LIVE_MODE is on AND the connector has real credentials AND it
actually implements a live write. Most connectors here are stubs on
purpose: they say so, and they refuse live writes instead of pretending.

Only GitHub read sync is live by default, and it is read-only.
"""
import json
import os
import urllib.request
from . import config


class LiveNotImplemented(Exception):
    pass


class BaseAdapter:
    name = "base"
    live_write = False

    def sync_read(self):
        raise LiveNotImplemented(f"{self.name}: read sync is not implemented yet. Import a CSV instead.")

    def grant(self, email, role="User"):
        raise LiveNotImplemented(f"{self.name}: live grant is not implemented.")

    def revoke(self, email):
        raise LiveNotImplemented(f"{self.name}: live revoke is not implemented.")


class StubAdapter(BaseAdapter):
    """For Okta, Entra, Google Workspace, JumpCloud, Jamf, AWS, Slack, GitLab, etc."""

    def __init__(self, name):
        self.name = name


class GitHubAdapter(BaseAdapter):
    name = "GitHub"
    live_write = False  # read-only, even in live mode

    def sync_read(self):
        token = config.GITHUB_TOKEN or os.environ.get("GITHUB_TOKEN", "")
        org = config.GITHUB_ORG or os.environ.get("GITHUB_ORG", "")
        if not token or not org:
            raise ValueError("Set GITHUB_TOKEN and GITHUB_ORG in .env to sync GitHub.")
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "access-review-automator-beta",
        }
        out = []

        def get(path):
            req = urllib.request.Request(f"https://api.github.com{path}", headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode())

        members = get(f"/orgs/{org}/members?per_page=100")
        for m in members:
            out.append({
                "name": m.get("login", ""),
                "email": f"{m.get('login','')}@github.local",
                "primary_system": "GitHub",
                "role": m.get("type", "User"),
                "last_login_days_ago": 999,
                "mfa_enabled": False,
                "is_admin": False,
                "orphaned": False,
                "source": "github",
            })
        return out

    def grant(self, email, role="User"):
        raise LiveNotImplemented("GitHub grant is not implemented in beta. Use GitHub itself to add a member.")

    def revoke(self, email):
        raise LiveNotImplemented("GitHub revoke is not implemented in beta. Use GitHub itself to remove a member.")


# Registry: name -> adapter. Stubs are honest about being stubs.
STUB_NAMES = [
    "Okta", "Microsoft Entra ID", "Google Workspace", "Auth0", "Ping Identity",
    "OneLogin", "AWS IAM", "Microsoft Azure", "Google Cloud (GCP)", "Cloudflare",
    "Datadog", "GitLab", "Bitbucket", "JumpCloud", "Jamf Pro", "Kandji",
    "Microsoft Intune", "Mosyle", "Workspace ONE", "Hexnode", "Slack",
    "Salesforce", "Atlassian", "Zoom", "Notion", "Dropbox / Box", "HubSpot",
    "Zendesk", "ServiceNow", "Workday", "BambooHR", "Rippling", "Stripe",
    "NetSuite", "Duo Security", "1Password / Bitwarden", "CrowdStrike", "SentinelOne",
]


def get_adapter(name: str):
    if name == "GitHub":
        return GitHubAdapter()
    return StubAdapter(name)


def adapter_names():
    return ["GitHub"] + STUB_NAMES

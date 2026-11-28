"""Make an ADMIN_PASSWORD_HASH for .env. Run: python3 tools/hash_password.py
Prints a pbkdf2 hash. Paste it into .env as ADMIN_PASSWORD_HASH=...
Never commit the output, and never share it.
"""
import getpass
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from app.auth import hash_password

if __name__ == "__main__":
    pw = getpass.getpass("New admin password: ")
    pw2 = getpass.getpass("Repeat: ")
    if pw != pw2:
        print("Passwords do not match.")
        raise SystemExit(1)
    print("ADMIN_PASSWORD_HASH=" + hash_password(pw))

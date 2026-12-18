"""Create the first admin account on the live (or any PostgreSQL) database.

Production never creates a default admin, so run this once before you sign in:

    .venv\\Scripts\\python.exe scripts\\create_admin.py

It reads DATABASE_URL from .env (or from --env-file), asks for the username,
email, full name and password, and never prints the password or the
connection string. The password is hashed inside PostgreSQL with pgcrypto,
the same way the Cloudflare site checks it.
"""
import argparse
import getpass
import re
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an admin account.")
    parser.add_argument("--env-file", default=".env", help="env file holding DATABASE_URL (default: .env)")
    args = parser.parse_args()

    url = (dotenv_values(ROOT / args.env_file).get("DATABASE_URL") or "").strip()
    if not url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        print(f"No PostgreSQL DATABASE_URL found in {args.env_file}.")
        return 1
    url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)

    username = input("Admin username: ").strip()
    email = input("Admin email: ").strip()
    full_name = input("Full name: ").strip() or username
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", username):
        print("Username must be 3-100 letters, numbers, dots, dashes or underscores.")
        return 1
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        print("That email address does not look right.")
        return 1
    for _ in range(3):
        password = getpass.getpass("Password (at least 12 characters; typing is hidden): ")
        if len(password) < 12:
            print(f"That was {len(password)} characters. Use at least 12, e.g. a short phrase like Idli-Sambar-2026!")
            continue
        if password.lower() in {"admin123", "password1234", "adminadmin12"} or password.lower() == username.lower():
            print("That password is too easy to guess. Try another.")
            continue
        if getpass.getpass("Repeat password: ") != password:
            print("Passwords do not match. Try again.")
            continue
        break
    else:
        print("No account created. Run the script again when ready.")
        return 1

    engine = create_engine(url)
    with engine.begin() as conn:
        taken = conn.execute(
            text("SELECT 1 FROM users WHERE lower(username) = lower(:u) OR lower(email) = lower(:e)"),
            {"u": username, "e": email},
        ).first()
        if taken:
            print("A user with that username or email already exists. Nothing changed.")
            return 1
        role_id = conn.execute(text("SELECT id FROM roles WHERE name = 'admin'")).scalar()
        if role_id is None:
            role_id = conn.execute(
                text("INSERT INTO roles (name, description) VALUES ('admin', 'Platform administrator') RETURNING id")
            ).scalar_one()
        conn.execute(
            text(
                """
                INSERT INTO users (
                    username, email, mobile_number, password_hash, full_name, role_id,
                    token_version, is_active, otp_verified, otp_attempts,
                    mfa_enabled, mfa_recovery_codes, created_at
                ) VALUES (
                    :u, :e, NULL, crypt(:p, gen_salt('bf', 12)), :n, :r,
                    0, TRUE, TRUE, 0,
                    FALSE, '[]', now()
                )
                """
            ),
            {"u": username, "e": email, "p": password, "n": full_name, "r": role_id},
        )
    print(f"Admin '{username}' created. Sign in, then turn on two-step login under Profile.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

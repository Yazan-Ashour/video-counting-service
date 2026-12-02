"""Print a password hash and a random JWT secret for the .env file."""

import getpass
import secrets

from app.core.security import hash_password


def main():
    """Ask for a password and print the values to paste into .env."""
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise SystemExit("Passwords do not match")
    print(f"AUTH_PASSWORD_HASH='{hash_password(password)}'")
    print(f"JWT_SECRET={secrets.token_hex(32)}")


if __name__ == "__main__":
    main()
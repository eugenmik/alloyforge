"""CLI tool for managing user accounts.

Since AlloyForge has no self-service registration, the admin (you) must
create user accounts manually via this script.

Examples:
    # Create first admin
    docker exec alloyforge_backend python -m scripts.create_user \
        --email admin@example.com --password 'SecurePass123' \
        --role admin --full-name 'Admin'

    # Create regular user
    docker exec alloyforge_backend python -m scripts.create_user \
        --email user@example.com --password 'NewPass456'

    # Reset password
    docker exec alloyforge_backend python -m scripts.create_user \
        --email user@example.com --password 'NewPassword' --reset

    # List all users
    docker exec alloyforge_backend python -m scripts.create_user --list

    # Deactivate user
    docker exec alloyforge_backend python -m scripts.create_user \
        --email user@example.com --deactivate
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.auth.core import hash_password
from app.db.models import User
from app.db.session import AsyncSessionLocal


async def cmd_create(email: str, password: str, role: str, full_name: str = None):
    async with AsyncSessionLocal() as session:
        # Check if user exists
        existing = (await session.execute(
            select(User).where(User.email == email)
        )).scalar_one_or_none()

        if existing:
            print(f"User {email} already exists (id={existing.id}). "
                  "Use --reset to update password.")
            sys.exit(1)

        try:
            password_hash = hash_password(password)
        except ValueError as e:
            print(f"Password rejected: {e}")
            sys.exit(1)

        user = User(
            email=email.lower().strip(),
            password_hash=password_hash,
            full_name=full_name,
            role=role,
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        print(f"Created user id={user.id} email={user.email} role={user.role}")


async def cmd_reset(email: str, password: str):
    async with AsyncSessionLocal() as session:
        user = (await session.execute(
            select(User).where(User.email == email.lower().strip())
        )).scalar_one_or_none()

        if not user:
            print(f"User {email} not found")
            sys.exit(1)

        try:
            user.password_hash = hash_password(password)
        except ValueError as e:
            print(f"Password rejected: {e}")
            sys.exit(1)

        await session.commit()
        print(f"Password reset for user id={user.id} email={user.email}")


async def cmd_list():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(User).order_by(User.id))
        users = list(result.scalars().all())
        if not users:
            print("No users in database. Create one with --email and --password.")
            return
        print(f"{'ID':<5} {'EMAIL':<35} {'ROLE':<8} {'ACTIVE':<7} {'FULL NAME':<20}")
        print("-" * 80)
        for u in users:
            print(f"{u.id:<5} {u.email:<35} {u.role:<8} "
                  f"{'yes' if u.is_active else 'no':<7} {u.full_name or '':<20}")


async def cmd_deactivate(email: str):
    async with AsyncSessionLocal() as session:
        user = (await session.execute(
            select(User).where(User.email == email.lower().strip())
        )).scalar_one_or_none()
        if not user:
            print(f"User {email} not found")
            sys.exit(1)
        user.is_active = False
        await session.commit()
        print(f"User {email} deactivated")


async def cmd_activate(email: str):
    async with AsyncSessionLocal() as session:
        user = (await session.execute(
            select(User).where(User.email == email.lower().strip())
        )).scalar_one_or_none()
        if not user:
            print(f"User {email} not found")
            sys.exit(1)
        user.is_active = True
        await session.commit()
        print(f"User {email} activated")


def main():
    p = argparse.ArgumentParser(description="Manage AlloyForge user accounts")
    p.add_argument("--email", help="User email")
    p.add_argument("--password", help="Password (min 8 chars)")
    p.add_argument("--full-name", default=None, help="Optional full name")
    p.add_argument("--role", choices=["user", "admin"], default="user")
    p.add_argument("--list", action="store_true", help="List all users")
    p.add_argument("--reset", action="store_true", help="Reset password for existing user")
    p.add_argument("--deactivate", action="store_true", help="Deactivate user")
    p.add_argument("--activate", action="store_true", help="Reactivate user")
    args = p.parse_args()

    if args.list:
        asyncio.run(cmd_list())
        return

    if not args.email:
        p.error("--email is required (unless using --list)")

    if args.deactivate:
        asyncio.run(cmd_deactivate(args.email))
        return

    if args.activate:
        asyncio.run(cmd_activate(args.email))
        return

    if not args.password:
        p.error("--password is required for create/reset")

    if args.reset:
        asyncio.run(cmd_reset(args.email, args.password))
    else:
        asyncio.run(cmd_create(args.email, args.password, args.role, args.full_name))


if __name__ == "__main__":
    main()

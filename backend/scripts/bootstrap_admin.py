import argparse
import getpass
import re
import sys

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.evaluations import ensure_starter_rubric
from app.models import AuditLog, Membership, RoleName, Tenant, User
from app.schemas import UserCreate
from app.security import hash_password


def validate_admin_password(password: str, *, username: str, email: str) -> None:
    if len(password) < 16:
        raise ValueError("Admin password must be at least 16 characters")
    if password.casefold() in {username.casefold(), email.casefold()}:
        raise ValueError("Admin password must be different from the username and email")


def provision_admin_account(
    db: Session,
    *,
    username: str,
    email: str,
    password: str,
    tenant_name: str,
    tenant_slug: str,
) -> tuple[User, Tenant]:
    normalized_username = username.strip().lower()
    normalized_email = email.strip().lower()
    tenant_name = tenant_name.strip()
    validate_admin_password(password, username=normalized_username, email=normalized_email)
    validated_user = UserCreate(
        username=normalized_username,
        email=normalized_email,
        password=password,
    )

    if not tenant_name or len(tenant_name) > 120:
        raise ValueError("Tenant name must be between 1 and 120 characters")
    if db.query(User.id).filter(
        (User.email == normalized_email) | (User.username == normalized_username)
    ).first():
        raise ValueError("A user with that email or username already exists")
    if db.query(Tenant.id).filter(
        (Tenant.name == tenant_name) | (Tenant.slug == tenant_slug)
    ).first():
        raise ValueError("The requested tenant name or slug already exists")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,78}[a-z0-9]", tenant_slug):
        raise ValueError("Tenant slug must be 2-80 lowercase letters, numbers, or hyphens")

    tenant = Tenant(name=tenant_name, slug=tenant_slug)
    db.add(tenant)
    db.flush()

    user = User(
        email=validated_user.email.lower(),
        username=validated_user.username.lower(),
        password_hash=hash_password(validated_user.password),
        tenant_id=tenant.id,
    )
    db.add(user)
    db.flush()
    db.add(Membership(
        user_id=user.id,
        tenant_id=tenant.id,
        role=RoleName.ADMIN.value,
    ))
    db.add(AuditLog(
        tenant_id=tenant.id,
        actor_user_id=None,
        actor_role="system",
        action="admin_account_bootstrapped",
        resource_type="user",
        resource_id=str(user.id),
        outcome="success",
        details_json={"provisioning_method": "local_cli"},
    ))

    ensure_starter_rubric(db, tenant.id)
    ensure_starter_rubric(db, tenant.id, "image")
    db.refresh(user)
    return user, tenant


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create an Admin account and a new isolated tenant in the configured Kalai database."
    )
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--tenant-name", required=True)
    parser.add_argument("--tenant-slug", required=True)
    args = parser.parse_args()

    password = getpass.getpass("Admin password (minimum 16 characters): ")
    confirmation = getpass.getpass("Confirm admin password: ")
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    try:
        validate_admin_password(password, username=args.username, email=args.email)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    confirmation_phrase = input(
        f"Create Admin account {args.username} in new tenant {args.tenant_name}? Type CREATE ADMIN: "
    )
    if confirmation_phrase != "CREATE ADMIN":
        print("Admin account creation cancelled.")
        return 1

    with SessionLocal() as db:
        try:
            user, tenant = provision_admin_account(
                db,
                username=args.username,
                email=args.email,
                password=password,
                tenant_name=args.tenant_name,
                tenant_slug=args.tenant_slug,
            )
        except ValueError as exc:
            db.rollback()
            print(str(exc), file=sys.stderr)
            return 1

    print(f"Admin account created. user_id={user.id}, tenant_id={tenant.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

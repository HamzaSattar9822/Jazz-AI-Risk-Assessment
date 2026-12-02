from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User
from app.security import hash_password

DEMO_PASSWORD = "JazzDemo-2026"
ADMIN_PASSWORD = "RAI-jazz"
ADMIN_ONLY_EMAIL = "admin@jazz.example"
ADMIN_USERNAME = "Admin"

# Local/demo accounts. Admin signs in with username "Admin" / password "RAI-jazz".
DEMO_USERS = [
    {
        "email": ADMIN_ONLY_EMAIL,
        "name": ADMIN_USERNAME,
        "business_unit": "Technology",
        "role": "admin",
        "password": ADMIN_PASSWORD,
    },
    {
        "email": "ayesha.khan@jazz.example",
        "name": "Ayesha Khan",
        "business_unit": "Technology",
        "role": "requester",
        "password": DEMO_PASSWORD,
    },
    {
        "email": "fatima.ali@jazz.example",
        "name": "Fatima Ali",
        "business_unit": "Technology",
        "role": "requester",
        "password": DEMO_PASSWORD,
    },
    {
        "email": "rahim.qureshi@jazz.example",
        "name": "Rahim Qureshi",
        "business_unit": "Compliance",
        "role": "reviewer",
        "password": DEMO_PASSWORD,
    },
    {
        "email": "sana.malik@jazz.example",
        "name": "Sana Malik",
        "business_unit": "Legal",
        "role": "governance",
        "password": DEMO_PASSWORD,
    },
]


def seed_users(db: Session) -> None:
    existing = db.scalar(select(User.id).limit(1))
    if existing is None:
        for row in DEMO_USERS:
            payload = {k: v for k, v in row.items() if k != "password"}
            role = payload["role"]
            db.add(
                User(
                    password_hash=hash_password(row["password"]),
                    roles=[role],
                    **payload,
                )
            )
        db.commit()
        return

    # Keep demo accounts aligned even on existing databases.
    for row in DEMO_USERS:
        payload = {k: v for k, v in row.items() if k != "password"}
        user = db.scalar(select(User).where(User.email == payload["email"]))
        role = payload["role"]
        password_hash = hash_password(row["password"])
        if user is None:
            db.add(User(password_hash=password_hash, roles=[role], **payload))
            continue
        user.name = payload["name"]
        user.business_unit = payload["business_unit"]
        user.role = role
        user.roles = [role]
        user.password_hash = password_hash

    # Ensure no leftover exclusive-admin role on other demo emails.
    others = db.scalars(
        select(User).where(
            User.email != ADMIN_ONLY_EMAIL,
            func.lower(User.role) == "admin",
        )
    ).all()
    for user in others:
        if user.email.endswith("@jazz.example"):
            user.role = "requester"
            user.roles = ["requester"]
    db.commit()

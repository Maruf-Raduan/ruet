"""Creates the first admin and officers at startup."""

from sqlalchemy import select

from app.db import Sessions
from app.portal.config import PortalSettings
from app.portal.models import Bank, BankStatus, Role, User
from app.portal.passwords import hash_password, password_matches


async def seed_portal(sessions: Sessions, settings: PortalSettings | None = None) -> None:
    """Repeatable. A changed password is taken over. A bank's status is never reset."""
    first = settings or PortalSettings()
    accounts = [
        (None, first.admin_email, first.admin_password),
        ("BCB", first.bcb_officer_email, first.bcb_officer_password),
        ("NEON", first.neon_officer_email, first.neon_officer_password),
    ]
    for bank_code, email, password in accounts:
        if email and password.get_secret_value():
            await _seed_account(sessions, bank_code, email, password.get_secret_value())


async def _seed_account(
    sessions: Sessions, bank_code: str | None, email: str, password: str
) -> None:
    email = email.strip().lower()
    async with sessions.begin() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if user:
            if not await password_matches(password, user.password_hash):
                user.password_hash = await hash_password(password)
            return
        bank = None
        if bank_code:
            bank = await session.scalar(select(Bank).where(Bank.code == bank_code))
            if bank is None:
                bank = Bank(code=bank_code, status=BankStatus.APPROVED)
        session.add(
            User(
                email=email,
                name=f"{bank_code} officer" if bank_code else "Admin",
                password_hash=await hash_password(password),
                role=Role.OFFICER if bank_code else Role.ADMIN,
                bank=bank,
            )
        )

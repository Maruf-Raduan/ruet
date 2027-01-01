"""Sign up, sign in and the checks that other routes depend on."""

import hashlib
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.db import Sessions
from app.portal.access import Viewer
from app.portal.config import PortalSettings
from app.portal.models import Bank, BankStatus, LoginSession, Role, User
from app.portal.passwords import hash_password, password_matches
from app.redis_store import RedisStore, store
from app.rules.select import BANKS

COOKIE = "golden_hour_session"
SESSION_LENGTH = timedelta(hours=12)
MAX_FAILURES = 8
FAILURE_WINDOW_SECONDS = 300

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _known_bank(code: str) -> str:
    if code not in BANKS:
        raise ValueError(f"Choose one of {', '.join(sorted(BANKS))}")
    return code


Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$"
    ),
]


class SignUp(BaseModel):
    bank: Annotated[str, AfterValidator(_known_bank)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    email: Email
    password: str = Field(min_length=10, max_length=200)


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class Me(BaseModel):
    email: str
    name: str
    role: Literal["ADMIN", "OFFICER"]
    bank: str | None
    bank_status: str | None


def sessions_of(request: Request) -> Sessions:
    return request.app.state.sessions


Db = Annotated[Sessions, Depends(sessions_of)]


# Checks


async def current_viewer(
    sessions: Db, token: Annotated[str | None, Cookie(alias=COOKIE)] = None
) -> Viewer:
    """Read fresh for every request, so a suspension works at once."""
    if token:
        async with sessions() as session:
            user = await session.scalar(
                select(User)
                .join(LoginSession, LoginSession.user_id == User.id)
                .where(
                    LoginSession.token_hash == _digest(token),
                    LoginSession.expires_at > datetime.now(UTC),
                )
            )
        if user:
            return _viewer(user)
    raise HTTPException(401, "Sign in first")


SignedIn = Annotated[Viewer, Depends(current_viewer)]


async def data_viewer(viewer: SignedIn) -> Viewer:
    """Admins, and officers of an approved bank. Every data route starts here."""
    if not viewer.is_admin and viewer.bank_status != BankStatus.APPROVED:
        raise HTTPException(403, "Your bank's access is not approved")
    return viewer


DataViewer = Annotated[Viewer, Depends(data_viewer)]


async def admin_viewer(viewer: DataViewer) -> Viewer:
    if not viewer.is_admin:
        raise HTTPException(403, "Only an admin can do this")
    return viewer


async def officer_viewer(viewer: DataViewer) -> Viewer:
    if viewer.is_admin or viewer.bank_id is None:
        raise HTTPException(403, "Only a bank officer can do this")
    return viewer


Admin = Annotated[Viewer, Depends(admin_viewer)]
Officer = Annotated[Viewer, Depends(officer_viewer)]


# Routes


@router.post("/signup", status_code=201)
async def sign_up(form: SignUp, request: Request, response: Response, sessions: Db) -> Me:
    """Registers a bank. A bank that is already registered can't be joined from outside,
    because its approval would let the newcomer in without anyone checking them."""
    password_hash = await hash_password(form.password)
    try:
        async with sessions.begin() as session:
            bank = Bank(code=form.bank, status=BankStatus.PENDING)
            user = User(
                email=form.email,
                name=form.name,
                password_hash=password_hash,
                role=Role.OFFICER,
                bank=bank,
            )
            session.add(user)
    except IntegrityError:
        async with sessions() as session:
            taken = await session.scalar(select(Bank.id).where(Bank.code == form.bank))
        reason = f"{form.bank} is already registered" if taken else "This email is already in use"
        raise HTTPException(409, reason) from None
    await _start_session(sessions, request, response, user.id)
    return _me(_viewer(user))


@router.post("/login")
async def log_in(form: Login, request: Request, response: Response, sessions: Db) -> Me:
    address = request.client.host if request.client else ""
    key = (form.email, address)
    if await _failures.blocked(key):
        raise HTTPException(429, "Too many wrong passwords. Try again in five minutes")
    async with sessions() as session:
        user = await session.scalar(select(User).where(User.email == form.email))
    if not await password_matches(form.password, user.password_hash if user else None):
        await _failures.add(key)
        raise HTTPException(401, "Wrong email or password")
    assert user is not None
    await _failures.clear(key)
    await _start_session(sessions, request, response, user.id)
    return _me(_viewer(user))


class DemoLogin(BaseModel):
    bank: Literal["BCB", "NEON"]


def _demo_officers() -> dict[str, str]:
    """Bank code to the email of its demo officer. Empty unless DEMO_LOGIN is on."""
    settings = PortalSettings()
    if not settings.demo_login:
        return {}
    emails = {"BCB": settings.bcb_officer_email, "NEON": settings.neon_officer_email}
    return {bank: email.strip().lower() for bank, email in emails.items() if email.strip()}


@router.get("/demo")
async def demo_banks() -> list[str]:
    return list(_demo_officers())


@router.post("/demo")
async def demo_log_in(form: DemoLogin, request: Request, response: Response, sessions: Db) -> Me:
    email = _demo_officers().get(form.bank)
    user = None
    if email:
        async with sessions() as session:
            user = await session.scalar(
                select(User).where(User.email == email, User.role == Role.OFFICER)
            )
    if user is None:
        raise HTTPException(404, "There is no demo sign in")
    await _start_session(sessions, request, response, user.id)
    return _me(_viewer(user))


@router.post("/logout", status_code=204)
async def log_out(
    response: Response, sessions: Db, token: Annotated[str | None, Cookie(alias=COOKIE)] = None
) -> None:
    if token:
        async with sessions.begin() as session:
            await session.execute(
                delete(LoginSession).where(LoginSession.token_hash == _digest(token))
            )
    response.delete_cookie(COOKIE)


@router.get("/me")
async def me(viewer: SignedIn) -> Me:
    return _me(viewer)


# Helpers


class FailureCounter:
    """Recent wrong passwords per email and address. In memory, and in Redis if there is one,
    so that a restart doesn't give a guesser a fresh start."""

    def __init__(self, shared: RedisStore = store) -> None:
        self._times: dict[tuple[str, str], list[float]] = {}
        self._shared = shared

    async def blocked(self, key: tuple[str, str]) -> bool:
        if len(self._recent(key)) >= MAX_FAILURES:
            return True
        count = await self._shared.run(lambda redis: redis.get(_failure_key(key)))
        return int(count or 0) >= MAX_FAILURES

    async def add(self, key: tuple[str, str]) -> None:
        for old in [old for old in self._times if not self._recent(old)]:
            del self._times[old]
        self._times[key] = [*self._recent(key), time.monotonic()]

        async def count(redis):
            async with redis.pipeline(transaction=True) as pipe:
                pipe.incr(_failure_key(key))
                pipe.expire(_failure_key(key), FAILURE_WINDOW_SECONDS)
                await pipe.execute()

        await self._shared.run(count)

    async def clear(self, key: tuple[str, str]) -> None:
        self._times.pop(key, None)
        await self._shared.run(lambda redis: redis.delete(_failure_key(key)))

    def _recent(self, key: tuple[str, str]) -> list[float]:
        since = time.monotonic() - FAILURE_WINDOW_SECONDS
        return [at for at in self._times.get(key, []) if at > since]


def _failure_key(key: tuple[str, str]) -> str:
    """Hashed, so that Redis holds no email address."""
    return f"login-failures:{_digest('|'.join(key))}"


_failures = FailureCounter()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _viewer(user: User) -> Viewer:
    bank = user.bank
    return Viewer(
        user_id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        bank_id=bank.id if bank else None,
        bank=bank.code if bank else None,
        bank_status=bank.status if bank else None,
    )


def _me(viewer: Viewer) -> Me:
    return Me.model_validate(vars(viewer))


async def _start_session(
    sessions: Sessions, request: Request, response: Response, user_id: int
) -> None:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        await session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
        session.add(
            LoginSession(
                token_hash=_digest(token), user_id=user_id, expires_at=now + SESSION_LENGTH
            )
        )
    forwarded = request.headers.get("x-forwarded-proto", request.url.scheme)
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LENGTH.total_seconds()),
        httponly=True,
        samesite="strict",
        secure=forwarded == "https",
    )

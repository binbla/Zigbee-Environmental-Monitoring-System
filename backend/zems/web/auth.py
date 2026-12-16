import argparse
import getpass
import os
import re
import secrets
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import monotonic

import sqlalchemy as sa
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..config import Settings
from ..db import make_engine
from ..models import users, web_sessions


COOKIE = "zems_session"
SESSION_LIFETIME = timedelta(hours=12)
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{1,63}", re.ASCII)
TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}", re.ASCII)
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
router = APIRouter(prefix="/api/v1/auth")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class SignInLimit:
    def __init__(self):
        self.by_address = OrderedDict()
        self.lock = Lock()

    def charge(self, host, username):
        now = monotonic()
        with self.lock:
            for key, limit in ((("address", host), 20), (("user", username), 8)):
                attempts = self.by_address.setdefault(key, deque())
                while attempts and attempts[0] <= now - 60:
                    attempts.popleft()
                if len(attempts) >= limit:
                    raise HTTPException(429, "登录尝试过多，请稍后再试")
                attempts.append(now)
                self.by_address.move_to_end(key)
            while len(self.by_address) > 1024:
                self.by_address.popitem(last=False)


def token_digest(token):
    if token and TOKEN.fullmatch(token):
        return sha256(token.encode("ascii")).digest()
    return None


def lookup_user(connection, token):
    digest = token_digest(token)
    if digest is None:
        return None
    row = connection.execute(
        sa.select(users.c.id, users.c.username, users.c.role)
        .join(web_sessions, users.c.id == web_sessions.c.user_id)
        .where(web_sessions.c.token_digest == digest, web_sessions.c.expires_at > sa.func.now(), users.c.enabled)
    ).mappings().one_or_none()
    return dict(row) if row else None


def require_user(request: Request):
    with request.app.state.engine.connect() as connection:
        user = lookup_user(connection, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def valid_origin(request):
    scheme = "https" if request.url.scheme in ("https", "wss") else "http"
    expected = request.app.state.settings.web_origin or f"{scheme}://{request.headers.get('host', '')}"
    return request.headers.get("origin") == expected.rstrip("/")


def require_origin(request):
    if not valid_origin(request):
        raise HTTPException(403, "请求来源不匹配")


@router.post("/login")
def login(request: Request, response: Response, body: Login):
    require_origin(request)
    username = body.username.strip().lower()
    host = request.client.host if request.client else "unknown"
    request.app.state.signin_limit.charge(host, username)
    engine = request.app.state.engine
    with engine.connect() as connection:
        row = connection.execute(sa.select(users).where(users.c.username == username)).one_or_none()
    try:
        hasher.verify(row.password_hash if row else dummy_hash, body.password)
    except VerificationError:
        raise HTTPException(401, "用户名或密码错误") from None
    if row is None or not row.enabled:
        raise HTTPException(401, "用户名或密码错误")
    token = secrets.token_urlsafe(32)
    previous = token_digest(request.cookies.get(COOKIE))
    with engine.begin() as connection:
        connection.execute(web_sessions.delete().where(web_sessions.c.expires_at <= sa.func.now()))
        if previous is not None:
            connection.execute(web_sessions.delete().where(web_sessions.c.token_digest == previous))
        connection.execute(web_sessions.insert().values(
            token_digest=token_digest(token), user_id=row.id,
            expires_at=datetime.now(timezone.utc) + SESSION_LIFETIME,
        ))
    response.set_cookie(
        COOKIE, token, max_age=int(SESSION_LIFETIME.total_seconds()), httponly=True,
        secure=request.app.state.settings.secure_cookie, samesite="strict",
    )
    return {"username": row.username, "role": row.role}


@router.get("/me")
def me(request: Request):
    user = require_user(request)
    return {"username": user["username"], "role": user["role"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    require_origin(request)
    digest = token_digest(request.cookies.get(COOKIE))
    if digest is not None:
        with request.app.state.engine.begin() as connection:
            connection.execute(web_sessions.delete().where(web_sessions.c.token_digest == digest))
    response.delete_cookie(COOKIE, secure=request.app.state.settings.secure_cookie, httponly=True, samesite="strict")
    return {"ok": True}


def main():
    parser = argparse.ArgumentParser(description="Create a ZEMS web user")
    parser.add_argument("username")
    parser.add_argument("--role", choices=["admin", "viewer"], default="admin")
    parser.add_argument("--generate-file", type=Path, help="write a generated password to a new mode-0600 file")
    args = parser.parse_args()
    username = args.username.strip().lower()
    if not USERNAME.fullmatch(username):
        parser.error("use 2–64 lowercase letters, digits, dots, underscores or hyphens")
    path = args.generate_file
    password = secrets.token_urlsafe(24) if path else getpass.getpass("Password: ")
    if len(password) < 6 or len(password) > 256:
        parser.error("password must be 6–256 characters")
    if not path and password != getpass.getpass("Confirm password: "):
        parser.error("passwords differ")
    engine = make_engine(Settings())
    with engine.begin() as connection:
        if connection.scalar(sa.select(users.c.id).where(users.c.username == username)) is not None:
            parser.error("user already exists")
        connection.execute(users.insert().values(username=username, password_hash=hasher.hash(password), role=args.role))
        if path:
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as output:
                output.write(password + "\n")
    print(f"Created {args.role} user {username}")

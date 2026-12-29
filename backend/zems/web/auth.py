import argparse
import getpass
import os
import re
import secrets
import sys
import warnings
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
from sqlalchemy.dialects.postgresql import insert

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
        current = connection.execute(
            sa.select(users).where(users.c.id == row.id).with_for_update()
        ).one_or_none()
        if current is None or not current.enabled or current.password_hash != row.password_hash:
            raise HTTPException(401, "用户名或密码错误")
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
    return {"username": current.username, "role": current.role}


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


def read_password(path, parser):
    if path:
        return secrets.token_urlsafe(24)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("新密码: ")
            if not 6 <= len(password) <= 256:
                parser.error("密码长度必须为 6–256 个字符")
            if password != getpass.getpass("确认新密码: "):
                parser.error("两次输入不一致")
    except (EOFError, getpass.GetPassWarning):
        parser.error("无法安全读取密码，请从终端运行或使用 --generate-file")
    return password


def main():
    parser = argparse.ArgumentParser(description="管理 ZEMS Web 账号")
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("add", help="新增用户")
    add.add_argument("--role", choices=["admin", "viewer"], default="admin")
    passwd = commands.add_parser("passwd", help="修改密码并撤销现有会话")
    delete = commands.add_parser("delete", help="删除用户并撤销现有会话")
    for command in (add, passwd, delete):
        command.add_argument("username")
    for command in (add, passwd):
        command.add_argument("--generate-file", type=Path,
                             help="生成随机密码并保存到新的 0600 文件")

    arguments = sys.argv[1:]
    # Keep the original creation form used by releases and deployment scripts.
    if arguments and arguments[0] not in ("add", "passwd", "delete", "-h", "--help"):
        arguments = ["add", *arguments]
    args = parser.parse_args(arguments)
    username = args.username.strip().lower()
    if not USERNAME.fullmatch(username):
        parser.error("用户名必须是 2–64 个小写字母、数字、点、下划线或连字符，并以字母或数字开头")

    engine = make_engine(Settings())
    if args.action == "delete":
        try:
            confirmation = input(f"删除用户 {username} 并撤销其会话。请输入用户名确认: ")
        except EOFError:
            parser.error("未确认删除")
        if confirmation.strip() != username:
            parser.error("用户名不匹配，未删除")
        with engine.begin() as connection:
            deleted_id = connection.scalar(
                users.delete().where(users.c.username == username).returning(users.c.id)
            )
            if deleted_id is None:
                parser.error("用户不存在")
        print(f"已删除用户 {username}")
        return

    path = args.generate_file
    password = read_password(path, parser)
    password_hash = hasher.hash(password)
    created_file = False
    try:
        with engine.begin() as connection:
            if args.action == "add":
                statement = insert(users).values(
                    username=username, password_hash=password_hash, role=args.role,
                ).on_conflict_do_nothing(index_elements=[users.c.username]).returning(users.c.id)
                if connection.scalar(statement) is None:
                    parser.error("用户已存在")
            else:
                user_id = connection.scalar(
                    users.update().where(users.c.username == username)
                    .values(password_hash=password_hash).returning(users.c.id)
                )
                if user_id is None:
                    parser.error("用户不存在")
                connection.execute(web_sessions.delete().where(web_sessions.c.user_id == user_id))

            if path:
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                created_file = True
                with os.fdopen(descriptor, "w") as output:
                    output.write(password + "\n")
    except OSError:
        if created_file:
            path.unlink(missing_ok=True)
        parser.error("无法创建密码文件，请使用可写目录中的新文件")
    except Exception:
        if created_file:
            path.unlink(missing_ok=True)
        raise

    if args.action == "add":
        print(f"已创建 {args.role} 用户 {username}")
    else:
        print(f"已修改用户 {username} 的密码并撤销旧会话")

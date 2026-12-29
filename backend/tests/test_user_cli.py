import stat
import sys
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from argon2.exceptions import VerifyMismatchError

from zems.models import users, web_sessions
from zems.web import auth


@pytest.fixture
def cli(database, monkeypatch):
    monkeypatch.setattr(auth, "make_engine", lambda *args, **kwargs: database)
    monkeypatch.setattr(auth, "Settings", lambda: object())

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["user", *map(str, args)])
        return auth.main()

    return run


def seed_user(database, username="alice"):
    with database.begin() as connection:
        user_id = connection.execute(users.insert().values(
            username=username, role="viewer", password_hash=auth.hasher.hash("old-password")
        ).returning(users.c.id)).scalar_one()
        connection.execute(web_sessions.insert().values(
            token_digest=b"session-" + username.encode(), user_id=user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        ))
    return user_id


def get_user(database, username="alice"):
    with database.connect() as connection:
        return connection.execute(sa.select(users).where(users.c.username == username)).one_or_none()


def session_count(database, user_id):
    with database.connect() as connection:
        return connection.scalar(sa.select(sa.func.count()).select_from(web_sessions).where(web_sessions.c.user_id == user_id))


@pytest.mark.parametrize("arguments,role", [(("add", "alice", "--role", "viewer"), "viewer"), (("alice",), "admin")])
def test_create_user_with_generated_password(cli, database, tmp_path, arguments, role):
    path = tmp_path / "password"
    cli(*arguments, "--generate-file", path)
    user = get_user(database)
    assert user is not None and user.role == role
    assert auth.hasher.verify(user.password_hash, path.read_text().strip())
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_password_change_revokes_sessions(cli, database, tmp_path):
    user_id = seed_user(database)
    path = tmp_path / "password"
    cli("passwd", "alice", "--generate-file", path)
    user = get_user(database)
    assert auth.hasher.verify(user.password_hash, path.read_text().strip())
    with pytest.raises(VerifyMismatchError):
        auth.hasher.verify(user.password_hash, "old-password")
    assert session_count(database, user_id) == 0
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("confirmation,deleted", [("no", False), ("ALICE", False), ("alice", True)])
def test_delete_requires_exact_confirmation_and_cascades(cli, database, monkeypatch, confirmation, deleted):
    user_id = seed_user(database)
    other_id = seed_user(database, "other")
    monkeypatch.setattr("builtins.input", lambda prompt: confirmation)
    try:
        cli("delete", "alice")
    except SystemExit as exc:
        if deleted:
            raise
        assert exc.code != 0
    assert (get_user(database) is None) is deleted
    assert session_count(database, user_id) == (0 if deleted else 1)
    assert get_user(database, "other") is not None
    assert session_count(database, other_id) == 1


@pytest.mark.parametrize("operation", ["add", "passwd"])
def test_generated_password_does_not_overwrite_existing_file(cli, database, tmp_path, operation):
    if operation == "passwd":
        user_id = seed_user(database)
        old_hash = get_user(database).password_hash
    path = tmp_path / "password"
    path.write_text("keep this\n")
    with pytest.raises((FileExistsError, SystemExit)):
        cli(operation, "alice", "--generate-file", path)
    assert path.read_text() == "keep this\n"
    if operation == "add":
        assert get_user(database) is None
    else:
        assert get_user(database).password_hash == old_hash
        assert session_count(database, user_id) == 1

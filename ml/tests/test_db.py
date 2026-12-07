import sys
import types

import pytest

from ml import db


def _admin_env(monkeypatch):
    monkeypatch.setenv("PG_HOST", "example.invalid")
    monkeypatch.setenv("PG_USER", "flowcastadmin")
    monkeypatch.setenv("PG_PASSWORD", "x")


def test_connect_refuses_the_admin_user(monkeypatch):
    _admin_env(monkeypatch)
    monkeypatch.delenv("ML_ALLOW_ADMIN", raising=False)
    with pytest.raises(SystemExit, match="admin"):
        db.connect()


def test_admin_needs_an_explicit_opt_in_and_warns(monkeypatch, capsys):
    _admin_env(monkeypatch)
    monkeypatch.setenv("ML_ALLOW_ADMIN", "1")
    fake = types.SimpleNamespace(connect=lambda **kwargs: kwargs)
    monkeypatch.setitem(sys.modules, "psycopg", fake)
    assert db.connect()["user"] == "flowcastadmin"
    assert "admin" in capsys.readouterr().err


def test_connect_needs_the_pg_variables(monkeypatch):
    for name in ("PG_HOST", "PG_USER", "PG_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit, match="PG_HOST"):
        db.connect()

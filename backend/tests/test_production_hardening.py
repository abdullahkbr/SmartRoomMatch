"""Production-hardening checks: admin login throttling, log privacy, and no
credentials in source defaults. No database, network or model calls."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import admin as admin_api
from app.config import Settings
from app.security import admin_auth
from app.services.mailer import _masked


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(admin_api, "admin_enabled", lambda: True)
    monkeypatch.setattr(admin_api, "verify_password", lambda p: p == "right-password")
    admin_auth._login_failures.clear()
    app = FastAPI()
    app.include_router(admin_api.router)
    yield TestClient(app)
    admin_auth._login_failures.clear()


def _login(client, password):
    return client.post("/api/admin/login", json={"password": password})


def test_wrong_password_is_refused(client):
    assert _login(client, "nope").status_code == 401


def test_repeated_failures_are_throttled(client):
    for _ in range(admin_auth.MAX_LOGIN_FAILURES):
        assert _login(client, "nope").status_code == 401
    # Even the right password waits until the window passes.
    assert _login(client, "right-password").status_code == 429


def test_success_clears_earlier_failures(client, monkeypatch):
    monkeypatch.setattr(admin_api, "issue_token", lambda: ("token", 123))
    for _ in range(admin_auth.MAX_LOGIN_FAILURES - 1):
        _login(client, "nope")
    assert _login(client, "right-password").status_code == 200
    assert admin_auth._login_failures == {}


def test_failures_expire_after_the_window(monkeypatch):
    admin_auth._login_failures.clear()
    now = 1_000_000.0
    monkeypatch.setattr(admin_auth.time, "time", lambda: now)
    for _ in range(admin_auth.MAX_LOGIN_FAILURES):
        admin_auth.record_login_failure("1.2.3.4")
    assert admin_auth.login_blocked("1.2.3.4")
    monkeypatch.setattr(admin_auth.time, "time", lambda: now + admin_auth.LOGIN_WINDOW_S + 1)
    assert not admin_auth.login_blocked("1.2.3.4")
    assert "1.2.3.4" not in admin_auth._login_failures


def test_email_addresses_are_masked_in_logs():
    assert _masked("ayesha@example.com") == "a***@example.com"
    assert _masked("") == "***"
    assert _masked(None) == "***"
    assert "ayesha" not in _masked("ayesha@example.com")


def test_default_database_url_carries_no_credentials():
    default = Settings.model_fields["DATABASE_URL"].default
    assert "@" not in default

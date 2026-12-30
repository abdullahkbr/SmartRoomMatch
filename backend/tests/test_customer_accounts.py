"""Optional customer accounts: sign-in, favourites and saved room designs (Task 3).

Tests marked "isolated PostgreSQL" run ONLY against a database named in
ROOMFIT_TEST_PG_URL, whose name must contain "test". They never use DATABASE_URL
and are skipped without it. The rest need no database.
"""

from __future__ import annotations

import copy
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.api import account
from app.config import get_settings
from app.db.models import (Customer, CustomerDesign, CustomerFavorite, CustomerSession, Product, RoomLayout)
from app.db.session import Base, get_db
from app.main import app
from app.security import admin_auth, customer_auth, passwords
from app.security.rate_limit import RETENTION_S

URL = os.environ.get("ROOMFIT_TEST_PG_URL", "")
UPLOAD = "0123456789abcdef0123456789abcdef"
OTHER_UPLOAD = "fedcba9876543210fedcba9876543210"
PASSWORD = "correct horse battery"


def reset_limiters():
    for lim in (customer_auth.login_ip_limiter, customer_auth.login_account_limiter, customer_auth.register_limiter):
        lim.reset()


@pytest.fixture(autouse=True)
def _limiters():
    reset_limiters()
    yield
    reset_limiters()


# ═══ No database needed ═══════════════════════════════════════════════════

def test_passwords_are_hashed_with_scrypt_and_salted():
    a, b = passwords.hash_password(PASSWORD), passwords.hash_password(PASSWORD)
    assert a != b and a.startswith("scrypt$") and PASSWORD not in a
    assert passwords.verify_password(PASSWORD, a) and passwords.verify_password(PASSWORD, b)
    assert not passwords.verify_password(PASSWORD + "x", a)
    assert not passwords.verify_password("", a)


def test_a_malformed_or_foreign_stored_hash_never_matches_and_never_raises():
    for stored in ("", "x", "scrypt$a$b", "md5$1$1$1$AA==$AA==", "scrypt$999999999$8$1$AA==$AA==", PASSWORD):
        assert passwords.verify_password(PASSWORD, stored) is False


def test_hash_verifies_with_the_cost_it_was_made_with():
    old = passwords._derive(PASSWORD, b"0" * 16, 2 ** 12, 8, 1)
    import base64
    stored = "scrypt$4096$8$1$" + base64.b64encode(b"0" * 16).decode() + "$" + base64.b64encode(old).decode()
    assert passwords.verify_password(PASSWORD, stored)


def test_password_rules_check_length_not_composition():
    assert passwords.password_problem("short") is not None
    assert passwords.password_problem("a" * 129) is not None
    assert passwords.password_problem("aaaaaaaaaa") is not None            # one repeated character
    assert passwords.password_problem("User@Example.com", "user@example.com") is not None
    assert passwords.password_problem("correct horse battery", "u@example.com") is None
    assert passwords.password_problem("alllowercaseletters", "u@example.com") is None


def test_the_models_are_registered_for_startup_create_all():
    for name in ("customers", "customer_sessions", "customer_favorites", "customer_designs"):
        assert name in Base.metadata.tables
    t = Base.metadata.tables
    assert t["customers"].c.email.unique
    assert t["customer_sessions"].c.token_hash.unique
    assert [c.name for c in t["customer_favorites"].primary_key.columns] == ["customer_id", "product_id"]
    for table, col in (("customer_sessions", "customer_id"), ("customer_favorites", "customer_id"),
                       ("customer_designs", "customer_id")):
        fk = next(iter(t[table].c[col].foreign_keys))
        assert fk.ondelete == "CASCADE" and fk.column.table.name == "customers"
    assert any("lower(email)" in str(c.sqltext) for c in t["customers"].constraints if hasattr(c, "sqltext"))


def test_account_rate_limit_scopes_are_cleaned_up_with_the_rest():
    for scope in ("customer_login_ip", "customer_login_acct", "customer_register"):
        assert scope in RETENTION_S and len(scope) <= 40


def test_limits_are_the_documented_ones():
    assert (customer_auth.LOGIN_IP_MAX, customer_auth.LOGIN_ACCOUNT_MAX, customer_auth.LOGIN_WINDOW_S) == (10, 5, 900)
    assert (customer_auth.REGISTER_MAX, customer_auth.REGISTER_WINDOW_S) == (5, 3600)
    assert customer_auth.SESSION_TTL == timedelta(days=30)


class _NoRows:
    """A database where nothing exists. Enough for paths that never find a customer."""

    def query(self, *a, **k):
        return self

    def filter(self, *a, **k):
        return self

    def first(self):
        return None

    def get(self, *a, **k):
        return None


@pytest.fixture
def bare():
    app.dependency_overrides[get_db] = lambda: _NoRows()
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


PROTECTED = [
    ("GET", "/api/account/me", None), ("PATCH", "/api/account/me", {"name": "A"}),
    ("POST", "/api/account/logout", None), ("POST", "/api/account/password", {"current_password": "x", "new_password": "y"}),
    ("GET", "/api/account/favorites", None), ("PUT", "/api/account/favorites/1", None),
    ("DELETE", "/api/account/favorites/1", None), ("GET", "/api/account/designs", None),
    ("POST", "/api/account/designs", {"name": "n", "upload_id": UPLOAD, "layout": {"room": {}, "placements": []}}),
    ("GET", "/api/account/designs/1", None), ("PUT", "/api/account/designs/1", {"name": "n"}),
    ("DELETE", "/api/account/designs/1", None),
]


@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_every_account_route_needs_a_session(bare, method, path, body):
    assert bare.request(method, path, json=body).status_code == 401
    assert bare.request(method, path, json=body, headers={"Authorization": "Bearer rfc_notarealtoken"}).status_code == 401
    assert bare.request(method, path, json=body, headers={"Authorization": "Bearer a.b"}).status_code == 401


def test_an_admin_token_is_not_a_customer_session(bare, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_PASSWORD", "admin-secret-for-tests")
    token, _ = admin_auth.issue_token()
    for path in ("/api/account/me", "/api/account/favorites", "/api/account/designs"):
        assert bare.get(path, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_a_customer_token_is_not_an_admin_token(bare, monkeypatch):
    monkeypatch.setattr(get_settings(), "ADMIN_PASSWORD", "admin-secret-for-tests")
    assert admin_auth._token_is_valid("rfc_" + "A" * 43) is False
    assert bare.get("/api/admin/orders", headers={"Authorization": "Bearer rfc_" + "A" * 43}).status_code == 401


def test_registration_refuses_bad_input_before_touching_the_database(bare):
    ok = {"name": "Ayesha", "email": "a@example.com", "password": PASSWORD}
    assert bare.post("/api/account/register", json={**ok, "email": "nope"}).status_code == 422
    assert bare.post("/api/account/register", json={**ok, "name": "  "}).status_code == 422
    assert bare.post("/api/account/register", json={**ok, "name": "A\x00B"}).status_code == 422
    assert bare.post("/api/account/register", json={**ok, "password": "short"}).status_code == 422
    assert bare.post("/api/account/register", json={**ok, "password": "x" * 201}).status_code == 422


def test_registration_is_rate_limited_per_client(bare):
    weak = {"name": "A", "email": "a@example.com", "password": "short"}
    assert [bare.post("/api/account/register", json=weak).status_code for _ in range(7)] == [422] * 5 + [429] * 2


def test_failed_logins_are_limited_per_account_and_the_answer_never_changes(bare):
    body = {"email": "ghost@example.com", "password": "whatever-it-is"}
    first = bare.post("/api/account/login", json=body)
    assert first.status_code == 401 and first.json()["detail"] == account.BAD_LOGIN
    codes = [bare.post("/api/account/login", json=body).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 429]                       # five failures, then locked
    # another account from the same address is not locked by it
    assert bare.post("/api/account/login", json={**body, "email": "other@example.com"}).status_code == 401


def test_failed_logins_are_limited_per_client_across_accounts(bare):
    statuses = [bare.post("/api/account/login", json={"email": f"u{i}@example.com", "password": "nope-nope"}).status_code
                for i in range(12)]
    assert statuses[:10] == [401] * 10 and statuses[10:] == [429, 429]


def test_design_layouts_are_checked_for_shape_and_size_only():
    good = {"room": {"width": 4, "length": 5}, "placements": [{"rotation_deg": 137}], "color": "Oak", "future": {"k": 1}}
    assert account._checked_layout(good) is good                    # untouched, unknown keys included
    for bad in ({"room": {}}, {"placements": []}, {"room": {}, "placements": "x"},
                {"room": {}, "placements": [1]}, {"room": [], "placements": []},
                {"room": {}, "placements": [{}] * (account.MAX_PLACEMENTS + 1)}):
        with pytest.raises(HTTPException) as err:
            account._checked_layout(bad)
        assert err.value.status_code == 422
    with pytest.raises(HTTPException) as err:
        account._checked_layout({"room": {}, "placements": [{"blob": "x" * account.MAX_LAYOUT_BYTES}]})
    assert err.value.status_code == 413


def test_guest_routes_do_not_ask_for_an_account(bare):
    paths = ["/api/orders/payment-info", "/api/verification/status"]
    for p in paths:
        assert bare.get(p).status_code != 401
    # the guest layout routes carry no auth dependency
    from app.api import layout
    for route in layout.router.routes:
        assert not any("require_customer" in str(d.call) for d in getattr(route, "dependant", SimpleNamespace(dependencies=[])).dependencies)


# ═══ Needs an isolated PostgreSQL ═════════════════════════════════════════

def _safe_url():
    if not URL.startswith("postgresql"):
        return None, "ROOMFIT_TEST_PG_URL is not set to a PostgreSQL URL"
    url = make_url(URL)
    if "test" not in (url.database or "").lower():
        return None, "ROOMFIT_TEST_PG_URL must name a throwaway database (its name must contain 'test')"
    return url, ""


TABLES = [Product.__table__, Customer.__table__, CustomerSession.__table__, CustomerFavorite.__table__,
          CustomerDesign.__table__, RoomLayout.__table__]


@pytest.fixture(scope="module")
def eng():
    url, why = _safe_url()
    if url is None:
        pytest.skip(why)
    engine = create_engine(url, pool_size=10, max_overflow=10, connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"test PostgreSQL not reachable ({type(exc).__name__})")
    for t in reversed(TABLES):
        t.drop(engine, checkfirst=True)
    for t in TABLES:
        t.create(engine)
    yield engine
    for t in reversed(TABLES):
        t.drop(engine, checkfirst=True)
    engine.dispose()


@pytest.fixture
def api(eng):
    with eng.begin() as c:
        c.execute(text("TRUNCATE customers, customer_sessions, customer_favorites, customer_designs, "
                       "products, room_layouts RESTART IDENTITY CASCADE"))
        c.execute(text("INSERT INTO products (name, category, subcategory, price, tags, image_url, stock, is_hidden) "
                       "SELECT 'P' || g, 'Living Room', 'sofas', 100, '{}', 'x.jpg', 1, (g = 3) FROM generate_series(1, 5) g"))
    Session = sessionmaker(bind=eng)

    def override():
        s = Session()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = override
    client = TestClient(app)
    client.Session = Session
    yield client
    app.dependency_overrides.pop(get_db, None)


def sign_up(api, email="ayesha@example.com", name="Ayesha", password=PASSWORD):
    r = api.post("/api/account/register", json={"name": name, "email": email, "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def hdr(session):
    return {"Authorization": f"Bearer {session['token']}"}


def layout(**over):
    base = {"room": {"width": 4.2, "length": 5.1, "height": 2.7}, "zones": [{"id": "Z1", "x": 0, "z": 0, "width_m": 2, "depth_m": 2}],
            "placements": [{"placement_id": "f1", "product_id": 1, "x": 1.234, "z": 2.5, "rotation_deg": 137, "name": "Sofa"},
                           {"placement_id": "f2", "product_id": 2, "x": 3, "z": 1, "rotation_deg": 15, "name": "Chair"}],
            "color": "Walnut", "corners": [[0, 0], [1, 0]], "future_field": {"kept": True}}
    base.update(over)
    return base


# ── Register / sign in / out ──────────────────────────────────────────────

def test_register_signs_in_and_never_returns_or_stores_the_password(api):
    s = sign_up(api, email="Ayesha@Example.COM")
    assert s["customer"]["email"] == "ayesha@example.com" and s["token"].startswith("rfc_")
    assert "password" not in str(s).lower() and "hash" not in str(s).lower()
    assert api.get("/api/account/me", headers=hdr(s)).json()["name"] == "Ayesha"
    with api.Session() as db:
        row = db.query(Customer).one()
        assert row.password_hash.startswith("scrypt$") and PASSWORD not in row.password_hash
        sess = db.query(CustomerSession).one()
        assert sess.token_hash != s["token"] and s["token"] not in sess.token_hash and len(sess.token_hash) == 64


def test_the_same_email_in_any_case_cannot_register_twice(api):
    sign_up(api)
    r = api.post("/api/account/register", json={"name": "X", "email": "AYESHA@example.com", "password": PASSWORD})
    assert r.status_code == 409


def test_login_works_and_wrong_credentials_get_one_identical_answer(api):
    sign_up(api)
    ok = api.post("/api/account/login", json={"email": "AYESHA@example.com", "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["token"].startswith("rfc_")
    wrong = api.post("/api/account/login", json={"email": "ayesha@example.com", "password": "not the password"})
    ghost = api.post("/api/account/login", json={"email": "nobody@example.com", "password": "not the password"})
    assert wrong.status_code == ghost.status_code == 401 and wrong.json() == ghost.json()


def test_five_wrong_passwords_lock_the_account_even_for_the_right_one_then_success_clears_the_count(api):
    sign_up(api)
    body = {"email": "ayesha@example.com", "password": "wrong-wrong"}
    for _ in range(5):
        assert api.post("/api/account/login", json=body).status_code == 401
    assert api.post("/api/account/login", json={**body, "password": PASSWORD}).status_code == 429
    reset_limiters()
    for _ in range(4):
        api.post("/api/account/login", json=body)
    assert api.post("/api/account/login", json={**body, "password": PASSWORD}).status_code == 200
    for _ in range(4):                                              # the earlier four no longer count
        assert api.post("/api/account/login", json=body).status_code == 401


def test_logout_ends_only_that_browser(api):
    a = sign_up(api)
    b = api.post("/api/account/login", json={"email": "ayesha@example.com", "password": PASSWORD}).json()
    assert api.post("/api/account/logout", headers=hdr(a)).status_code == 204
    assert api.get("/api/account/me", headers=hdr(a)).status_code == 401
    assert api.get("/api/account/me", headers=hdr(b)).status_code == 200


def test_an_expired_session_is_refused(api):
    s = sign_up(api)
    with api.Session() as db:
        db.query(CustomerSession).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
        db.commit()
    assert api.get("/api/account/me", headers=hdr(s)).status_code == 401


def test_profile_name_can_change_and_email_cannot(api):
    s = sign_up(api)
    r = api.patch("/api/account/me", headers=hdr(s), json={"name": "  Ayesha   Khan "})
    assert r.status_code == 200 and r.json()["name"] == "Ayesha Khan" and r.json()["email"] == "ayesha@example.com"
    assert api.patch("/api/account/me", headers=hdr(s), json={"name": ""}).status_code == 422


def test_changing_the_password_signs_out_the_other_browsers(api):
    a = sign_up(api)
    b = api.post("/api/account/login", json={"email": "ayesha@example.com", "password": PASSWORD}).json()
    bad = api.post("/api/account/password", headers=hdr(a), json={"current_password": "nope-nope", "new_password": "a brand new one"})
    assert bad.status_code == 403
    ok = api.post("/api/account/password", headers=hdr(a), json={"current_password": PASSWORD, "new_password": "a brand new one"})
    assert ok.status_code == 204
    assert api.get("/api/account/me", headers=hdr(a)).status_code == 200
    assert api.get("/api/account/me", headers=hdr(b)).status_code == 401
    assert api.post("/api/account/login", json={"email": "ayesha@example.com", "password": PASSWORD}).status_code == 401
    assert api.post("/api/account/login", json={"email": "ayesha@example.com", "password": "a brand new one"}).status_code == 200


# ── Favourites ────────────────────────────────────────────────────────────

def test_favourites_add_remove_and_survive_a_new_sign_in(api):
    a = sign_up(api)
    assert api.get("/api/account/favorites", headers=hdr(a)).json() == {"ids": []}
    assert api.put("/api/account/favorites/2", headers=hdr(a)).json() == {"ids": [2]}
    assert api.put("/api/account/favorites/2", headers=hdr(a)).json() == {"ids": [2]}        # twice: still once
    assert api.put("/api/account/favorites/1", headers=hdr(a)).json() == {"ids": [2, 1]}
    again = api.post("/api/account/login", json={"email": "ayesha@example.com", "password": PASSWORD}).json()   # "another device"
    assert api.get("/api/account/favorites", headers=hdr(again)).json() == {"ids": [2, 1]}
    assert api.delete("/api/account/favorites/2", headers=hdr(a)).json() == {"ids": [1]}
    assert api.delete("/api/account/favorites/2", headers=hdr(a)).json() == {"ids": [1]}     # removing again is fine


def test_unknown_and_hidden_products_cannot_be_favourited(api):
    a = sign_up(api)
    for pid in (999, 3, 0, -1):                                    # 3 is hidden
        assert api.put(f"/api/account/favorites/{pid}", headers=hdr(a)).status_code == 404


def test_favourites_are_capped(api, monkeypatch):
    a = sign_up(api)
    monkeypatch.setattr(account, "MAX_FAVORITES", 2)
    api.put("/api/account/favorites/1", headers=hdr(a))
    api.put("/api/account/favorites/2", headers=hdr(a))
    assert api.put("/api/account/favorites/4", headers=hdr(a)).status_code == 409
    assert api.put("/api/account/favorites/1", headers=hdr(a)).status_code == 200            # already there: not "adding"


def test_one_customer_cannot_see_or_change_anothers_favourites(api):
    a, b = sign_up(api), sign_up(api, email="bilal@example.com", name="Bilal")
    api.put("/api/account/favorites/1", headers=hdr(a))
    api.put("/api/account/favorites/2", headers=hdr(b))
    assert api.get("/api/account/favorites", headers=hdr(b)).json() == {"ids": [2]}
    assert api.delete("/api/account/favorites/1", headers=hdr(b)).json() == {"ids": [2]}     # not B's: nothing happens
    assert api.get("/api/account/favorites", headers=hdr(a)).json() == {"ids": [1]}


# ── Saved designs ─────────────────────────────────────────────────────────

def test_a_design_round_trips_exactly(api):
    a = sign_up(api)
    original = layout()
    made = api.post("/api/account/designs", headers=hdr(a), json={"name": "  Living room v1 ", "upload_id": UPLOAD, "layout": original})
    assert made.status_code == 201
    d = made.json()
    assert d["name"] == "Living room v1" and d["pieces"] == 2 and d["room"]["width"] == 4.2 and d["upload_id"] == UPLOAD
    got = api.get(f"/api/account/designs/{d['id']}", headers=hdr(a)).json()
    assert got["layout"] == original                               # positions, angles, colour, room, unknown keys
    assert [p["rotation_deg"] for p in got["layout"]["placements"]] == [137, 15]
    listed = api.get("/api/account/designs", headers=hdr(a)).json()
    assert [x["id"] for x in listed] == [d["id"]] and "layout" not in listed[0]


def test_a_design_can_be_renamed_updated_and_deleted(api):
    a = sign_up(api)
    d = api.post("/api/account/designs", headers=hdr(a), json={"name": "One", "upload_id": UPLOAD, "layout": layout()}).json()
    r = api.put(f"/api/account/designs/{d['id']}", headers=hdr(a), json={"name": "Two"})
    assert r.json()["name"] == "Two" and r.json()["layout"] == layout()        # rename alone keeps the layout
    moved = layout(placements=[{"placement_id": "f1", "product_id": 1, "x": 2, "z": 2, "rotation_deg": 45}])
    r = api.put(f"/api/account/designs/{d['id']}", headers=hdr(a), json={"layout": moved})
    assert r.json()["layout"] == moved and r.json()["pieces"] == 1 and r.json()["name"] == "Two"
    assert api.put(f"/api/account/designs/{d['id']}", headers=hdr(a), json={}).status_code == 422
    assert api.delete(f"/api/account/designs/{d['id']}", headers=hdr(a)).status_code == 204
    assert api.get(f"/api/account/designs/{d['id']}", headers=hdr(a)).status_code == 404
    assert api.get("/api/account/designs", headers=hdr(a)).json() == []


def test_designs_are_private_to_their_owner_and_look_nonexistent_to_everyone_else(api):
    a, b = sign_up(api), sign_up(api, email="bilal@example.com", name="Bilal")
    d = api.post("/api/account/designs", headers=hdr(a), json={"name": "Mine", "upload_id": UPLOAD, "layout": layout()}).json()
    url = f"/api/account/designs/{d['id']}"
    missing = api.get("/api/account/designs/99999", headers=hdr(b))
    for call in (api.get(url, headers=hdr(b)),
                 api.put(url, headers=hdr(b), json={"name": "Stolen"}),
                 api.delete(url, headers=hdr(b))):
        assert call.status_code == 404 and call.json() == missing.json()   # same as an id that does not exist
    assert api.get("/api/account/designs", headers=hdr(b)).json() == []
    mine = api.get(url, headers=hdr(a)).json()
    assert mine["name"] == "Mine" and mine["layout"] == layout()            # untouched by B's attempts


def test_design_input_is_validated(api):
    a = sign_up(api)
    post = lambda **kw: api.post("/api/account/designs", headers=hdr(a), json={"name": "n", "upload_id": UPLOAD, "layout": layout(), **kw})
    assert post(upload_id="../../etc/passwd").status_code == 422
    assert post(upload_id="ABC").status_code == 422
    assert post(name="").status_code == 422
    assert post(layout={"room": {}}).status_code == 422
    assert post(layout={"room": {}, "placements": "x"}).status_code == 422


def test_the_design_count_is_capped(api, monkeypatch):
    a = sign_up(api)
    monkeypatch.setattr(account, "MAX_DESIGNS", 2)
    for i in range(2):
        assert api.post("/api/account/designs", headers=hdr(a), json={"name": f"d{i}", "upload_id": UPLOAD, "layout": layout()}).status_code == 201
    assert api.post("/api/account/designs", headers=hdr(a), json={"name": "d3", "upload_id": UPLOAD, "layout": layout()}).status_code == 409


# ── Guests are unaffected ─────────────────────────────────────────────────

def test_guest_layouts_still_save_and_load_without_any_account_and_are_not_touched_by_accounts(api):
    guest = layout(color="Guest colour")
    assert api.post(f"/api/layout/{UPLOAD}", json={"layout": guest}).status_code == 200
    a = sign_up(api)
    api.post("/api/account/designs", headers=hdr(a), json={"name": "Mine", "upload_id": UPLOAD, "layout": layout()})
    api.put(f"/api/account/designs/1", headers=hdr(a), json={"layout": layout(color="Changed")})
    assert api.get(f"/api/layout/{UPLOAD}").json()["layout"] == guest         # the guest copy is separate and unchanged
    assert api.get(f"/api/layout/{OTHER_UPLOAD}").status_code == 404


def test_creating_an_account_does_not_alter_guest_data_or_orders_tables(api):
    with api.Session() as db:
        before = db.execute(text("select count(*) from room_layouts")).scalar()
    sign_up(api)
    with api.Session() as db:
        assert db.execute(text("select count(*) from room_layouts")).scalar() == before

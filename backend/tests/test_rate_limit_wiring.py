"""The four active limiters, wired to the PostgreSQL store (with the in-memory fallback).

The tests run the application's modules in a child process with RATE_LIMIT_BACKEND=postgres, an explicit
DATABASE_URL and an empty working folder, so they cannot read the real .env or reach the real database:

* no database at all (an address nothing listens on) for the wiring and the fallback;
* a throwaway PostgreSQL for the restart test, only when ROOMFIT_TEST_PG_URL names one (its database name
  must contain "test"; it is never the application's DATABASE_URL). Otherwise that test is skipped.
"""

import ast
import inspect
import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import Settings
from app.db.session import Base
from app.security import admin_auth, order_access
from app.security.rate_limit import FallbackStore, MemoryStore, PostgresStore, limiter_store, memory_counts

BACKEND = str(Path(__file__).resolve().parents[1])
DEAD_DB = "postgresql+psycopg2://nobody:nopass@127.0.0.1:1/none"          # nothing listens on port 1
TEST_PG = os.environ.get("ROOMFIT_TEST_PG_URL", "")

#: scope, max attempts, window seconds, inclusive window: the policies, exactly as before.
EXPECTED = {
    "admin_login": (5, 15 * 60, False),
    "order_lookup": (10, 15 * 60, False),
    "order_access": (10, 15 * 60, False),
    "review_post": (3, 3600, True),
}


def run_child(code: str, database_url: str, backend: str = "postgres") -> dict:
    """Run ``code`` with the application importable and return the JSON it prints."""
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "ROOMFIT_TEST_PG_URL")}
    env.update(DATABASE_URL=database_url, RATE_LIMIT_BACKEND=backend, PYTHONIOENCODING="utf-8")
    prelude = f"import sys, json; sys.path.insert(0, {BACKEND!r})\n"
    with tempfile.TemporaryDirectory() as empty:                              # no .env here
        done = subprocess.run([sys.executable, "-I", "-c", prelude + code], cwd=empty, env=env,
                              capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout.strip().splitlines()[-1])


# ── Needs no database ─────────────────────────────────────────────────────

WIRING = """
from app.security import admin_auth, order_access
from app.api import orders, reviews
from app.db.session import engine
from app.security.rate_limit import FallbackStore, MemoryStore, PostgresStore
named = {"admin_login": admin_auth._limiter, "order_lookup": orders._track_limiter,
         "order_access": order_access._limiter, "review_post": reviews._limiter}
out = {}
for scope, lim in named.items():
    s = lim.store
    out[scope] = dict(
        store=type(s).__name__, primary=type(s.primary).__name__, fallback=type(s.fallback).__name__,
        scope=s.primary.scope, max=lim.max_attempts, window=lim.window_s, inclusive=lim._inclusive,
        shares_the_app_engine=s.primary.engine is engine,
        alias_is_fallback_data=None)
out["_stores_distinct"] = len({id(l.store) for l in named.values()}) == 4
out["_engines"] = len({id(l.store.primary.engine) for l in named.values()})
out["_aliases"] = [admin_auth._login_failures is admin_auth._limiter.store.fallback.data,
                   orders._track_failures is orders._track_limiter.store.fallback.data,
                   order_access._failures is order_access._limiter.store.fallback.data,
                   reviews._recent is reviews._limiter.store.fallback.data]
print(json.dumps(out))
"""


@pytest.fixture(scope="module")
def wiring():
    return run_child(WIRING, DEAD_DB)


def test_the_four_limiters_use_the_database_store_with_a_memory_fallback(wiring):
    out = wiring
    assert set(EXPECTED) <= set(out)
    for scope, (limit, window, inclusive) in EXPECTED.items():
        got = out[scope]
        assert (got["store"], got["primary"], got["fallback"]) == ("FallbackStore", "PostgresStore", "MemoryStore"), scope
        assert got["scope"] == scope
        assert (got["max"], got["window"], got["inclusive"]) == (limit, window, inclusive), scope
        assert got["shares_the_app_engine"], scope


def test_each_limiter_has_its_own_store_but_there_is_only_one_engine(wiring):
    out = wiring
    assert out["_stores_distinct"] is True
    assert out["_engines"] == 1
    assert len({out[s]["scope"] for s in EXPECTED}) == 4


def test_the_old_test_aliases_point_at_the_in_process_counts(wiring):
    assert all(wiring["_aliases"])


FALLBACK = """
from app.security import admin_auth, order_access
from app.api import orders, reviews
out = {}
for _ in range(5):
    admin_auth.record_login_failure("203.0.113.9")
out["admin_blocked"] = admin_auth.login_blocked("203.0.113.9")
out["admin_other_client_blocked"] = admin_auth.login_blocked("203.0.113.10")
admin_auth.clear_login_failures("203.0.113.9")
out["admin_cleared"] = not admin_auth.login_blocked("203.0.113.9")
for _ in range(10):
    order_access._limiter.record("203.0.113.9")
    orders._track_limiter.record("203.0.113.9")
out["access_blocked"] = order_access._limiter.blocked("203.0.113.9")
out["lookup_blocked"] = orders._track_limiter.blocked("203.0.113.9")
out["reviews"] = [not reviews._rate_limited("203.0.113.9") for _ in range(4)]
out["using_fallback"] = [l.store.using_fallback for l in (admin_auth._limiter, order_access._limiter,
                                                           orders._track_limiter, reviews._limiter)]
print(json.dumps(out))
"""


def test_with_no_database_the_guarded_operations_still_work_and_still_limit():
    out = run_child(FALLBACK, DEAD_DB)
    assert out["admin_blocked"] is True and out["admin_other_client_blocked"] is False
    assert out["admin_cleared"] is True                         # a success still clears the slate
    assert out["access_blocked"] is True and out["lookup_blocked"] is True
    assert out["reviews"] == [True, True, True, False]          # three allowed, the fourth refused
    assert out["using_fallback"] == [True, True, True, True]    # it really was the fallback that did this


# ── Choosing the store, in this process (the suite itself runs on memory) ─

def test_the_test_suite_runs_the_limiters_in_memory_never_on_the_database():
    assert os.environ["RATE_LIMIT_BACKEND"] == "memory"
    for limiter in (admin_auth._limiter, order_access._limiter):
        assert isinstance(limiter.store, MemoryStore)


def test_limiter_store_builds_what_the_setting_asks_for():
    assert isinstance(limiter_store("x", "memory"), MemoryStore)
    store = limiter_store("x", "postgres")
    assert isinstance(store, FallbackStore) and isinstance(store.primary, PostgresStore)
    assert isinstance(store.fallback, MemoryStore) and store.primary.scope == "x"
    with pytest.raises(ValueError):
        limiter_store("x", "redis")


def test_stores_made_for_the_database_all_use_the_one_application_engine():
    from app.db.session import engine
    stores = [limiter_store(s, "postgres").primary for s in EXPECTED]
    assert all(s.engine is engine for s in stores)


def test_memory_counts_returns_the_in_process_dict_of_either_store():
    memory = MemoryStore()
    assert memory_counts(memory) is memory.data
    wrapped = FallbackStore(PostgresStore("x"), MemoryStore())
    assert memory_counts(wrapped) is wrapped.fallback.data


def test_the_setting_defaults_to_the_database_and_rejects_unknown_values():
    assert Settings.model_fields["RATE_LIMIT_BACKEND"].default == "postgres"      # the application's default
    assert Settings(_env_file=None, RATE_LIMIT_BACKEND="memory").RATE_LIMIT_BACKEND == "memory"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, RATE_LIMIT_BACKEND="redis")


# ── Startup creates the table before any request can use a limiter ────────

def test_the_table_is_part_of_the_models_startup_creates():
    import app.main  # noqa: F401  (imports the models, as the server does)
    assert "rate_limits" in Base.metadata.tables


def test_startup_creates_the_tables_before_it_starts_serving():
    from app import main
    tree = ast.parse(textwrap.dedent(inspect.getsource(main.create_app)))
    lifespan = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "lifespan")
    create_all = next(n.lineno for n in ast.walk(lifespan)
                      if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "create_all")
    serving = next(n.lineno for n in ast.walk(lifespan) if isinstance(n, ast.Yield))
    assert create_all < serving


# ── Needs a throwaway PostgreSQL ──────────────────────────────────────────

@pytest.fixture
def throwaway_pg():
    if not TEST_PG.startswith("postgresql"):
        pytest.skip("ROOMFIT_TEST_PG_URL is not set to a PostgreSQL URL")
    url = make_url(TEST_PG)
    if "test" not in (url.database or "").lower():
        pytest.skip("ROOMFIT_TEST_PG_URL must name a throwaway database (its name must contain 'test')")
    engine = create_engine(url, connect_args={"connect_timeout": 3})
    try:
        with engine.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE"))
            c.execute(text("CREATE SCHEMA public"))
    except Exception as exc:
        engine.dispose()
        pytest.skip(f"test PostgreSQL not reachable ({type(exc).__name__})")
    yield engine, TEST_PG
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    engine.dispose()


def test_full_startup_creation_on_an_empty_database_makes_the_table_the_limiters_need(throwaway_pg):
    engine, _ = throwaway_pg
    import app.main  # noqa: F401
    Base.metadata.create_all(bind=engine)                        # what the server's startup does
    with engine.connect() as c:
        assert c.execute(text("select to_regclass('public.rate_limits')")).scalar() is not None


RECORD = """
from app.security import admin_auth
for _ in range(5):
    admin_auth.record_login_failure("203.0.113.9")
print(json.dumps({"blocked": admin_auth.login_blocked("203.0.113.9"), "fallback": admin_auth._limiter.store.using_fallback}))
"""
AFTER_RESTART = """
from app.security import admin_auth
print(json.dumps({"blocked": admin_auth.login_blocked("203.0.113.9"),
                  "other_blocked": admin_auth.login_blocked("203.0.113.10"),
                  "fallback": admin_auth._limiter.store.using_fallback}))
"""
CLEAR = """
from app.security import admin_auth
admin_auth.clear_login_failures("203.0.113.9")
print(json.dumps({"blocked": admin_auth.login_blocked("203.0.113.9")}))
"""


def test_admin_login_counts_survive_a_backend_restart_and_a_success_clears_them(throwaway_pg):
    engine, url = throwaway_pg
    import app.main  # noqa: F401
    Base.metadata.create_all(bind=engine)

    first = run_child(RECORD, url)                               # one backend process
    assert first == {"blocked": True, "fallback": False}         # the database did the counting
    again = run_child(AFTER_RESTART, url)                        # a fresh process: "the backend restarted"
    assert again == {"blocked": True, "other_blocked": False, "fallback": False}
    with engine.connect() as c:
        rows = c.execute(text("select scope, key, cardinality(hits) from rate_limits")).all()
    assert [tuple(r) for r in rows] == [("admin_login", "203.0.113.9", 5)]

    assert run_child(CLEAR, url) == {"blocked": False}           # a successful login wipes the failures
    assert run_child(AFTER_RESTART, url)["blocked"] is False

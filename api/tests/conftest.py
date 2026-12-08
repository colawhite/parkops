"""Shared fixtures.

Unit tests fake the model and need nothing running. Tests marked `db` run against a throwaway
database called `<your db>_test` on the same Postgres (created on first use, never your dev data).
Embeddings are faked everywhere: a hashed bag of words, so word overlap means similarity.
"""

import hashlib
import math
import os
import re
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app import db, llm
from app.config import get_settings
from app.main import app

SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"


# ---------- HTTP clients ----------
@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def staff_headers() -> dict:
    return {"Authorization": "Bearer demo:ava.staff"}


@pytest.fixture
def supervisor_headers() -> dict:
    return {"Authorization": "Bearer demo:mira.super"}


# ---------- fake embeddings ----------
def fake_vector(text: str) -> list[float]:
    """768-d hashed bag of words, L2-normalised. Deterministic, no Ollama needed."""
    vec = [0.0] * 768
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        h = int(hashlib.md5(word.encode()).hexdigest(), 16)
        vec[h % 768] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


@pytest.fixture
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(llm, "embed_documents", lambda texts: [fake_vector(t) for t in texts])
    monkeypatch.setattr(llm, "embed_query", fake_vector)


# ---------- fake model ----------
def text_block(text: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=text)


def tool_block(id_: str, name: str, **inp) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=inp)


def scripted(*turns):
    """Build a fake llm.chat that returns the given turns in order.

    A turn is a list of blocks. A turn containing a tool_use block ends with stop_reason
    'tool_use'; any other turn ends with 'end_turn'.
    """
    queue = list(turns)

    def fake_chat(messages, system=None, tools=None, **kw):
        blocks = queue.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn"
        return llm.ChatResult(
            content=blocks,
            stop_reason=stop,
            model="fake-model",
            input_tokens=100,
            output_tokens=20,
            cache_read_tokens=0,
            latency_ms=5,
        )

    return fake_chat


@pytest.fixture
def fake_llm(monkeypatch):
    """Call fake_llm(turn1, turn2, ...) to script the model for one test."""

    def install(*turns):
        monkeypatch.setattr(llm, "chat", scripted(*turns))

    return install


# ---------- throwaway test database ----------
@pytest.fixture(scope="session")
def test_database_url():
    base = os.environ.get("TEST_DATABASE_URL")
    if base is None:
        info = conninfo_to_dict(get_settings().database_url)
        test_name = f"{info.get('dbname', 'parkops')}_test"
        admin = make_conninfo(get_settings().database_url, dbname="postgres")
        try:
            with psycopg.connect(admin, autocommit=True, connect_timeout=2) as conn:
                exists = conn.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s", (test_name,)
                ).fetchone()
                if not exists:
                    conn.execute(f'CREATE DATABASE "{test_name}"')
        except psycopg.OperationalError:
            pytest.skip("Postgres is not running (docker compose up -d)")
        base = make_conninfo(get_settings().database_url, dbname=test_name)
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(SCHEMA.read_text())
    return base


@pytest.fixture
def clean_db(test_database_url, monkeypatch, fake_embeddings):
    """Point the app at the test database and empty every table before the test."""
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    get_settings.cache_clear()
    if db._pool is not None:
        db._pool.close()
        db._pool = None
    with db.connection() as conn:
        conn.execute(
            "TRUNCATE chunks, proposals, traces, audit_log, feedback, bookings RESTART IDENTITY"
        )
    yield
    if db._pool is not None:
        db._pool.close()
        db._pool = None
    get_settings.cache_clear()

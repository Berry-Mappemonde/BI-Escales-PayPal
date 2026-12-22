"""Postgres ledger. Persistence tests skip when no local database is reachable."""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.escales.ledger import MemoryLedger, get_ledger, postgres_enabled, reset_ledger
from app.escales.postgres_ledger import PostgresLedger

DSN = os.environ.get("ESCALES_TEST_DATABASE_URL") or "dbname=postgres"


def _reachable() -> bool:
    try:
        import psycopg
    except ImportError:
        return False
    try:
        with psycopg.connect(DSN, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def test_postgres_ledger_matches_memory_methods():
    required = [
        name
        for name, value in vars(MemoryLedger).items()
        if not name.startswith("_") and callable(value)
    ]
    missing = [name for name in required if not callable(getattr(PostgresLedger, name, None))]
    assert missing == []


def test_flag_off_keeps_memory(monkeypatch):
    monkeypatch.delenv("ESCALES_POSTGRES_ENABLED", raising=False)
    monkeypatch.setenv("ESCALES_STORE", "memory")
    reset_ledger()
    ledger = get_ledger()
    assert ledger.__class__.__name__ == "MemoryLedger"
    reset_ledger()


def test_flag_on_without_database_url_raises(monkeypatch):
    monkeypatch.setenv("ESCALES_POSTGRES_ENABLED", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    reset_ledger()
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        get_ledger()
    reset_ledger()


def test_postgres_flag_is_off_by_default(monkeypatch):
    monkeypatch.delenv("ESCALES_POSTGRES_ENABLED", raising=False)
    assert postgres_enabled() is False


pytestmark_live_db = pytest.mark.skipif(not _reachable(), reason="Postgres is not reachable")


@pytest.fixture
def pg(monkeypatch):
    monkeypatch.setenv("ESCALES_POSTGRES_ENABLED", "1")
    monkeypatch.setenv("DATABASE_URL", DSN)
    monkeypatch.setenv("ESCALES_STORE", "memory")
    reset_ledger()
    ledger = get_ledger()
    yield ledger
    reset_ledger()
    import psycopg

    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(
            """
            TRUNCATE escales_pledges, escales_milestones, escales_audit,
                     escales_finance, escales_webhooks, escales_webhook_log
            """
        )


@pytestmark_live_db
def test_postgres_ledger_survives_a_new_process_handle(pg):
    async def body():
        milestone = f"dep-{uuid.uuid4().hex[:8]}"
        await pg.ensure_milestone(
            milestone,
            meta={"arrival_iso": "2026-11-14T00:00:00+00:00", "title": "Mayotte"},
        )
        saved = await pg.save_pledge({
            "_id": uuid.uuid4().hex,
            "status": "authorized",
            "milestone_id": milestone,
            "amount_eur": "120.00",
            "order_id": "ORDER-PG",
            "authorization_id": "AUTH-PG",
            "capture_id": "CAP-PG",
            "client_key": f"key-{uuid.uuid4().hex}",
        })
        await pg.append_finance({
            "_id": "FIN-PG",
            "at": "2026-11-14T00:00:00+00:00",
            "kind": "pledge_captured",
            "capture_id": "CAP-PG",
            "pledge_id": saved["_id"],
        })
        await pg.update_finance("FIN-PG", {"note": "kept"})
        await pg.record_webhook_outcome({
            "transmission_id": "evt-pg",
            "event_type": "X",
            "outcome": "accepted",
        })
        assert await pg.claim_webhook("evt-pg", {"event_type": "X"}) is True
        assert await pg.claim_webhook("evt-pg", {"event_type": "X"}) is False
        await pg.set_demo_cancelled(milestone, True)
        return saved["_id"], milestone

    pledge_id, milestone = asyncio.run(body())
    reset_ledger()
    again = get_ledger()
    found = asyncio.run(again.get_pledge(pledge_id))
    assert found["status"] == "authorized"
    assert found["milestone_id"] == milestone
    assert asyncio.run(again.find_pledge_by_order_id("ORDER-PG"))["_id"] == pledge_id
    assert asyncio.run(again.find_pledge_by_capture_id("CAP-PG"))["_id"] == pledge_id
    assert asyncio.run(again.has_webhook("evt-pg")) is True
    finance = asyncio.run(again.list_finance())
    assert finance[0]["note"] == "kept"
    outcomes = asyncio.run(again.list_webhook_outcomes())
    assert outcomes[0]["transmission_id"] == "evt-pg"
    cancelled = asyncio.run(again.get_milestone(milestone))
    assert cancelled["meta"]["demo_cancelled"] is True

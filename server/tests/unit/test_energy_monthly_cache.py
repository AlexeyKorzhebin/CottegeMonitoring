"""Database integration checks; all fixture changes are rolled back.

ENERGY_CACHE_TEST_PSQL must point at an isolated migrated Timescale database.
"""

import os
import shlex
import subprocess
from pathlib import Path

import pytest

SQL_DIR = Path(__file__).resolve().parents[2] / "alembic/sql"


def test_monthly_migration_sources_ship_with_alembic():
    for name in ("energy_monthly_samples.sql", "energy_monthly_uncached.sql",
                 "energy_monthly_cache.sql"):
        assert (SQL_DIR / name).is_file()
    source = (SQL_DIR / "energy_monthly_cache.sql").read_text()
    assert "FOR UPDATE" in source
    assert "pg_try_advisory_xact_lock" in source
    assert "backfilled_at" in source


def test_monthly_cache_invalidation_and_exact_refresh():
    command = os.getenv("ENERGY_CACHE_TEST_PSQL")
    if not command:
        pytest.skip("Set ENERGY_CACHE_TEST_PSQL to an isolated migrated Timescale database")
    fixture = r"""
BEGIN;
INSERT INTO events(house_id,ts,ga,type,value,raw_json) VALUES
 ('qa-monthly-cache','2026-09-01 00:00+03','32/1/59','knx.groupwrite','1000','{}'),
 ('qa-monthly-cache','2026-09-30 23:55+03','32/1/59','knx.groupwrite','3000','{}');
CALL public.energy_monthly_refresh_job(NULL, NULL);
DO $$ BEGIN
 IF (SELECT count(*) FROM timescaledb_information.jobs WHERE proc_schema='public'
     AND proc_name='energy_monthly_refresh_job' AND scheduled
     AND schedule_interval=interval '5 minutes') <> 1 THEN
   RAISE EXCEPTION 'expected one scheduled monthly refresh job';
 END IF;
 IF NOT EXISTS (SELECT FROM energy_monthly_cache WHERE house_id='qa-monthly-cache'
   AND month='2026-09-01' AND month_kwh=2000 AND NOT dirty) THEN
   RAISE EXCEPTION 'closed month was not refreshed';
 END IF;
 IF NOT EXISTS (SELECT FROM energy_monthly_cache WHERE house_id='qa-monthly-cache'
   AND month='2026-10-01') THEN
   RAISE EXCEPTION 'next month boundary dependency was not invalidated';
 END IF;
END $$;
UPDATE events SET value='3500' WHERE house_id='qa-monthly-cache'
 AND ts='2026-09-30 23:55+03';
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM energy_monthly_cache WHERE house_id='qa-monthly-cache'
   AND month='2026-09-01' AND dirty) THEN RAISE EXCEPTION 'update not dirty'; END IF;
 IF (SELECT month_kwh FROM energy_monthly_cached('2026-09-01 00:00+03',
   '2026-10-01 00:00+03','qa-monthly-cache')) IS DISTINCT FROM 2500 THEN
   RAISE EXCEPTION 'dirty read served stale data'; END IF;
END $$;
SELECT energy_monthly_refresh();
DO $$ BEGIN
 IF EXISTS (
   (SELECT * FROM energy_monthly_cached(
      '2026-09-01 00:00+03','2026-10-01 00:00+03','qa-monthly-cache')
    EXCEPT SELECT * FROM energy_monthly_uncached(
      '2026-09-01 00:00+03','2026-10-01 00:00+03','qa-monthly-cache'))
   UNION ALL
   (SELECT * FROM energy_monthly_uncached(
      '2026-09-01 00:00+03','2026-10-01 00:00+03','qa-monthly-cache')
    EXCEPT SELECT * FROM energy_monthly_cached(
      '2026-09-01 00:00+03','2026-10-01 00:00+03','qa-monthly-cache'))
 ) THEN RAISE EXCEPTION 'cached/canonical mismatch'; END IF;
 IF EXISTS (SELECT FROM energy_monthly_cached(now()+interval '1 hour',
    now()+interval '2 hours','qa-monthly-cache')) THEN RAISE EXCEPTION 'future month'; END IF;
END $$;
DELETE FROM events WHERE house_id='qa-monthly-cache' AND ts='2026-09-30 23:55+03';
DO $$ BEGIN
 IF EXISTS (SELECT FROM energy_monthly_samples WHERE house_id='qa-monthly-cache'
    AND ts='2026-09-30 23:55+03') THEN RAISE EXCEPTION 'deleted source remains'; END IF;
 IF NOT EXISTS (SELECT FROM energy_monthly_source_rows WHERE house_id='qa-monthly-cache'
    AND ts='2026-09-30 23:55+03' AND deleted) THEN RAISE EXCEPTION 'missing tombstone'; END IF;
END $$;
ROLLBACK;
"""
    result = subprocess.run(shlex.split(command) + ["-X", "-v", "ON_ERROR_STOP=1"],
                            input=fixture, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr

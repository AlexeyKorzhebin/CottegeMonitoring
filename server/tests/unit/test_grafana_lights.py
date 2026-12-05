"""Scoped light layout and temporal query regression checks."""
import importlib.util
from pathlib import Path


def generator():
    spec = importlib.util.spec_from_file_location(
        "light_dashboards", Path(__file__).parents[2] / "deploy/grafana/generate_dashboards.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_lights_keep_every_room_and_history_with_compact_canvases():
    g = generator()
    panels = g.lights()["panels"]
    canvases = [p for p in panels if p["type"] == "canvas"]
    assert sum(len(p["options"]["root"]["elements"]) // 2 for p in canvases) == 20
    assert max(p["gridPos"]["y"] + p["gridPos"]["h"] for p in canvases) == 14
    assert len([p for p in panels if p["type"] == "state-timeline"]) == 3
    duration = next(p for p in panels if p["title"] == "Время горения по комнатам")
    assert "ч " in duration["targets"][0]["rawSql"]
    assert "мин" in duration["targets"][0]["rawSql"]
    assert '"max"' not in str(duration["fieldConfig"])


def test_shared_history_uses_bounded_anchors_and_half_open_range():
    g = generator()
    sql = g._light_history_sql(g.LIGHTS_1F)
    assert "LEFT JOIN LATERAL" in sql
    assert "ORDER BY e.ts DESC LIMIT 1" in sql
    assert "e.ts >= b.lo AND e.ts < b.hi" in sql
    assert "source = latest_source" in sql
    assert "count(state) = count(*)" in sql
    assert "min(state) = max(state)" in sql
    assert "DISTINCT ON" not in sql
    climate = g.climate()
    relay = next(p for p in climate["panels"] if p["type"] == "state-timeline")
    relay_sql = relay["targets"][0]["rawSql"]
    assert "${climate_room:sqlstring}" in relay_sql
    assert "('1/5/5', 'Гостиная')" in relay_sql
    assert "('1/5/6', 'Гостиная')" in relay_sql
    assert "rooms(ga, room) WHERE room IN" in relay_sql
    assert relay["fieldConfig"]["defaults"]["custom"]["spanNulls"] is True
    assert "coalesce(state, -1) AS value" in relay_sql
    assert relay["fieldConfig"]["defaults"]["mappings"][0]["options"]["-1"]["text"] == "Нет данных"


def test_duration_retains_off_and_unknown_rooms():
    g = generator()
    sql = g._light_hours_sql(g.LIGHTS_1F)
    assert "HAVING" not in sql
    assert "unknown_seconds" in sql and "known_on_seconds" in sql
    assert "state IS NULL" in sql
    assert "hi > lo" in sql


def test_postgres_state_intervals_and_ties():
    """Opt-in read-only SQL check; events is a query-local synthetic relation."""
    import json
    import os
    import subprocess
    import pytest
    host = os.getenv("COTTAGE_GRAFANA_SQL_TEST_HOST")
    if not host:
        pytest.skip("set COTTAGE_GRAFANA_SQL_TEST_HOST for read-only PostgreSQL smoke")
    g = generator()
    cases = ["off", "missing", "late", "conflict", "same", "boundary", "seed_conflict", "invalid"]
    rows = [("off", -1, "false"), ("late", 1800, "true"),
            ("conflict", -1, "true"), ("conflict", 600, "true"),
            ("conflict", 600, "false"), ("conflict", 1200, "false"),
            ("same", -1, "true"), ("same", -1, "true"),
            ("boundary", -1, "false"), ("boundary", 0, "true"),
            ("boundary", 3600, "false"), ("seed_conflict", -1, "true"),
            ("seed_conflict", -1, "false"), ("invalid", -1, "null")]
    values = ",".join(
        f"('house','{ga}','2020-01-01'::timestamptz + interval '{sec} seconds','{value}'::jsonb)"
        for ga, sec, value in rows)
    fixture = f"events(house_id,ga,ts,value) AS (VALUES {values}), "
    sql = g._light_hours_sql([(name, name) for name in cases])
    sql = sql.replace("$__timeFrom()", "'2020-01-01'")
    sql = sql.replace("$__timeTo()", "'2020-01-01 01:00:00'")
    sql = sql.replace("WITH bounds", "WITH " + fixture + "bounds", 1)
    result = subprocess.run(
        ["ssh", host, "sudo", "-nu", "postgres", "psql", "-XqAt",
         "-v", "ON_ERROR_STOP=1", "-d", "cottage_monitoring"],
        input="BEGIN READ ONLY; SET LOCAL ROLE cottage_grafana;\n"
              + "SELECT json_agg(x) FROM (" + sql + ") x;\nROLLBACK;",
        text=True, capture_output=True, check=True)
    expected = {"off": (0, 0, 0), "missing": (None, None, 3600),
                "late": (None, 1800, 1800), "conflict": (None, 600, 600),
                "same": (3600, 3600, 0), "boundary": (3600, 3600, 0),
                "seed_conflict": (None, None, 3600), "invalid": (None, None, 3600)}
    for row in json.loads(result.stdout):
        assert tuple(row[k] for k in ["seconds", "known_on_seconds", "unknown_seconds"]) == expected.pop(row["room"])
    assert not expected

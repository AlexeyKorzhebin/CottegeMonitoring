import importlib.util
import json
import os
import shlex
import subprocess

import pytest
from pathlib import Path


def _load_generate_dashboards():
    path = Path(__file__).resolve().parents[2] / "deploy/grafana/generate_dashboards.py"
    spec = importlib.util.spec_from_file_location("gd", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _threshold_color(steps: list[dict], value: float) -> str:
    color = steps[0]["color"]
    for step in steps[1:]:
        if value >= step["value"]:
            color = step["color"]
        else:
            break
    return color


def test_generated_ai_srv_dashboard_contains_gas() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    blob = json.dumps(dash)
    assert dash["uid"] == "cottage-ai-srv"
    assert "35/1/2" in blob
    assert "35/1/1" in blob
    assert any(link.get("url") == "/grafana/d/cottage-ai-srv/" for link in mod.DASH_LINKS)


def test_ai_srv_rpm_thresholds_are_two_sided() -> None:
    mod = _load_generate_dashboards()
    steps = mod.AI_RPM_THRESHOLDS["steps"]
    assert _threshold_color(steps, -1) == "red"
    assert _threshold_color(steps, 0) == "green"
    assert _threshold_color(steps, 1500) == "green"
    assert _threshold_color(steps, 1999) == "green"
    assert _threshold_color(steps, 2500) == "yellow"
    assert _threshold_color(steps, 3000) == "orange"
    assert _threshold_color(steps, 3500) == "red"
    dash = mod.ai_srv()
    rpm = next(p for p in dash["panels"] if p.get("title") == "RPM")
    assert rpm["fieldConfig"]["defaults"]["thresholds"] == mod.AI_RPM_THRESHOLDS
    assert rpm["options"]["colorMode"] == "background"


def test_ai_srv_pwm_is_percent_of_255() -> None:
    mod = _load_generate_dashboards()
    steps = mod.AI_PWM_THRESHOLDS["steps"]
    assert _threshold_color(steps, -1) == "red"
    assert _threshold_color(steps, 0) == "green"
    assert _threshold_color(steps, 30) == "green"
    assert _threshold_color(steps, 50) == "yellow"
    assert _threshold_color(steps, 60) == "orange"
    assert _threshold_color(steps, 70) == "red"
    assert _threshold_color(steps, 100) == "red"
    dash = mod.ai_srv()
    pwm = next(p for p in dash["panels"] if p.get("title") == "PWM")
    sql = pwm["targets"][0]["rawSql"]
    assert "/ 255.0 * 100" in sql
    assert pwm["fieldConfig"]["defaults"]["unit"] == "percent"
    assert pwm["fieldConfig"]["defaults"]["thresholds"] == mod.AI_PWM_THRESHOLDS
    assert pwm["options"]["colorMode"] == "background"


def test_ai_srv_text_stats_avoid_grafana_nodata() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    status = next(p for p in dash["panels"] if p.get("title") == "Состояние AI-SRV")
    assert status["type"] == "table"
    assert "Охлаждение" in status["targets"][0]["rawSql"]
    accident = next(p for p in dash["panels"] if p.get("title") == "Последняя авария")
    sql = accident["targets"][0]["rawSql"]
    assert "Europe/Moscow" in sql
    for ga in range(15,20):
        assert f"35/1/{ga}" in sql
    assert accident["type"] == "table"


def test_ai_srv_vram_free_stat() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    free = next(p for p in dash["panels"] if p.get("title") == "VRAM свободно")
    assert all(p.get("title") != "VRAM занято" for p in dash["panels"])
    sql = free["targets"][0]["rawSql"]
    assert "35/1/9" in sql
    assert str(int(mod.AI_VRAM_TOTAL_GIB)) in sql or "64" in sql
    assert free["fieldConfig"]["defaults"]["thresholds"] == mod.AI_VRAM_FREE_THRESHOLDS
    assert free["fieldConfig"]["defaults"]["unit"] == "suffix:GiB"



def test_ai_srv_history_holds_sparse_series_across_range() -> None:
    """VRAM may have zero points in a short window — seed start/end or series vanishes."""
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    gpu = next(p for p in dash["panels"] if p.get("title") == "GPU % / VRAM / мощность")
    sql = gpu["targets"][0]["rawSql"]
    assert "last_before" in sql
    assert "last_at_end" in sql
    assert "35/1/9" in sql
    assert gpu["fieldConfig"]["defaults"]["custom"]["spanNulls"] is False


def test_ai_srv_online_follows_fresh_measurements() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    online = next(p for p in dash["panels"] if p.get("title") == "Состояние AI-SRV")
    sql = online["targets"][0]["rawSql"]
    assert "interval '3 minutes'" in sql
    for ga in ("35/1/2", "35/1/3", "35/1/4", "35/1/8", "35/1/10"):
        assert ga in sql
    assert "'35/1/1'" in sql  # explicit availability false vetoes fresh measurements


def test_ai_srv_temp_thresholds() -> None:
    mod = _load_generate_dashboards()
    steps = mod.AI_TEMP_THRESHOLDS["steps"]
    assert _threshold_color(steps, -1) == "red"
    assert _threshold_color(steps, 45) == "green"
    assert _threshold_color(steps, 59.9) == "green"
    assert _threshold_color(steps, 60) == "yellow"
    assert _threshold_color(steps, 74.9) == "yellow"
    assert _threshold_color(steps, 75) == "orange"
    assert _threshold_color(steps, 80) == "orange"
    assert _threshold_color(steps, 80.1) == "red"
    assert _threshold_color(steps, 84) == "red"
    dash = mod.ai_srv()
    temp = next(p for p in dash["panels"] if p.get("title") == "Температура")
    assert temp["fieldConfig"]["defaults"]["thresholds"] == mod.AI_TEMP_THRESHOLDS
    assert temp["options"]["colorMode"] == "background"


def test_outlet_history_has_only_real_events_and_breaks_gaps() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    for title in ("Розетка: мощность / ток / напряжение",):
        panel = next(p for p in dash["panels"] if p.get("title") == title)
        sql = panel["targets"][0]["rawSql"]
        assert "FROM events e" in sql and "$__timeFilter(e.ts)" in sql
        assert "current_state" not in sql
        assert "last_before" not in sql and "last_at_end" not in sql
        custom = panel["fieldConfig"]["defaults"]["custom"]
        assert custom["spanNulls"] is False
        assert custom["insertNulls"] == 2 * 60 * 60 * 1000


def test_outlet_latest_identifies_actual_measurement_age() -> None:
    mod = _load_generate_dashboards()
    for title, ga, unit, decimals in mod.AI_SRV_PLUG_METRICS:
        panel = next(p for p in mod.ai_srv()["panels"] if p.get("title") == title)
        sql = panel["targets"][0]["rawSql"]
        assert ga in sql and "FROM events e" in sql
        assert "WHEN c.is_stale THEN -1" in sql and "c.last_ts IS NULL THEN NULL" in sql
        assert "to_char" not in sql and 'c.last_ts AS "Время измерения"' in sql
        assert panel["options"]["reduceOptions"]["fields"] == "/^value$/"
        fields = panel["fieldConfig"]["defaults"]
        assert (fields["unit"], fields["decimals"]) == (unit, decimals)
        assert fields["mappings"][0]["options"]["-1"] == {"text": "Устарело", "color": "red"}
        assert "current_state" not in sql


def test_outlet_daily_uses_selector_and_reports_partial_coverage() -> None:
    mod = _load_generate_dashboards()
    panel = next(p for p in mod.ai_srv()["panels"] if p.get("title") == "Энергия розетки по дням")
    assert "timeFrom" not in panel
    sql = panel["targets"][0]["rawSql"]
    assert "$__timeFilter(e.ts)" in sql
    assert "val >= prev_v" in sql
    assert "interval '2 hours'" in sql
    assert "prev_ts AT TIME ZONE 'Europe/Moscow') = day" in sql
    assert '"Покрытие, ч"' in sql


def test_host_history_is_bounded_and_snapshot_never_seeds_past():
    mod = _load_generate_dashboards()
    sql = mod._ai_events_ts_sql([("35/1/9", "VRAM"), ("35/1/8", "GPU")])
    assert "DISTINCT ON" not in sql and "cs_hold" not in sql
    assert "e.ga = g.ga AND e.ts >= b.t0 AND e.ts <= b.t1" in sql
    assert "cs.ts < b.t0" in sql and "cs.ts <= b.t1" in sql
    assert "unnest(ARRAY['35/1/9','35/1/8'])" in sql
    assert "heartbeat.ts > b.t0 - interval '3 minutes'" in sql
    assert "heartbeat.ts > b.t1 - interval '3 minutes'" in sql
    assert "interval '24 hours'" not in sql


def test_online_checks_latest_real_value_and_explicit_availability():
    mod = _load_generate_dashboards()
    sql = mod._ai_srv_online_sql()
    assert "ORDER BY e.ts DESC LIMIT 1" in sql
    assert "(m.value #>> '{}')::double precision >= 0" in sql
    assert "'35/1/1'" in sql and "('false','f','0')" in sql
    assert "e.ts <= now()" in sql


def test_cooling_series_have_distinct_colours_units_and_scales():
    mod = _load_generate_dashboards()
    panel = next(p for p in mod.ai_srv()["panels"] if p.get("title") == "Температура / RPM / PWM")
    props = [{p["id"]: p["value"] for p in o["properties"]} for o in panel["fieldConfig"]["overrides"]]
    assert {p["unit"] for p in props} == {"celsius", "rotrpm", "percent"}
    assert len({p["color"]["fixedColor"] for p in props}) == 3
    assert all("custom.axisLabel" in p for p in props)


def test_host_sentinel_is_null_and_sparse_hold_stops_at_offline():
    mod = _load_generate_dashboards()
    sql = mod._ai_events_ts_sql([("35/1/9", "VRAM")])
    assert "avg(CASE WHEN" in sql and ">= 0 THEN" in sql
    assert "offline.ts > z.ts AND offline.ts <= b.t0" in sql
    assert "offline.ts > z.ts AND offline.ts <= b.t1" in sql


def test_plug_status_shared_query_and_panel_ids():
    mod = _load_generate_dashboards()
    sql = mod.AI_PLUG_FRESHNESS_SQL
    assert not sql.endswith(";")
    for fragment in ("e.device_id = 'lm-main'", "e.house_id = 'house'",
                     "'knx.groupwrite', 'knx.groupresponse'", "e.ts <= now()",
                     "jsonb_typeof(e.value) = 'number'", "::numeric >= 0",
                     "interval '10 minutes'", "last_ts IS NULL"):
        assert fragment in sql
    dash = mod.ai_srv()
    status = next(p for p in dash["panels"] if p["title"] == "Состояние AI-SRV")
    assert status["id"] == 3
    assert status["type"] == "table"
    assert sql in status["targets"][0]["rawSql"]
    assert "string_agg(lower(channel)" in status["targets"][0]["rawSql"]
    assert all(p["title"] not in ("Online", "Serial", "Защита", "Данные",
                                 "Измерения розетки AI-SRV") for p in dash["panels"])
    attention = next(p for p in mod.overview()["panels"] if p["title"] == "Что требует внимания")
    assert sql in attention["targets"][0]["rawSql"]


def test_plug_freshness_postgres_fixtures():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run PostgreSQL fixture")
    mod = _load_generate_dashboards()
    fixture = """WITH events(house_id, device_id, ga, type, ts, value, id) AS (SELECT *, row_number() OVER () FROM (VALUES
      ('house','lm-main','35/1/20','knx.groupwrite',now()-interval '1 minute','0'::jsonb),
      ('house','other','35/1/20','knx.groupwrite',now()-interval '1 minute','99'::jsonb),
      ('house','lm-main','35/1/21','knx.groupresponse',now()-interval '11 minutes','1'::jsonb),
      ('house','lm-main','35/1/21','knx.groupwrite',now()+interval '1 minute','2'::jsonb),
      ('house','lm-main','35/1/21','knx.groupwrite',now(),'-1'::jsonb),
      ('house','lm-main','35/1/21','snapshot',now(),'3'::jsonb),
      ('house','other','35/1/21','knx.groupwrite',now(),'3'::jsonb),
      ('other','lm-main','35/1/21','knx.groupwrite',now(),'3'::jsonb),
      ('house','lm-main','35/1/22','knx.groupwrite',now(),'"invalid"'::jsonb),
      ('house','lm-main','35/1/23','knx.groupresponse',now()-interval '1 minute','2'::jsonb)
    ) rows) """
    sql = fixture + f"SELECT ga, is_stale, last_ts IS NULL, coalesce(last_value::text, 'null') FROM ({mod.AI_PLUG_FRESHNESS_SQL}) q ORDER BY ga;"
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=sql, text=True, capture_output=True, check=True)
    assert result.stdout.strip().splitlines() == ["35/1/20|f|f|0", "35/1/21|t|f|1", "35/1/22|t|t|null", "35/1/23|f|f|2"]


def test_host_history_carries_last_reading_and_preserves_offline_resets():
    mod = _load_generate_dashboards()
    sql = mod._ai_events_ts_sql([("35/1/2", "Temp"), ("35/1/4", "PWM")])
    assert "array_agg" in sql and "ORDER BY e.ts DESC))[1]" in sql
    assert "count(value) OVER (PARTITION BY ga ORDER BY time) AS segment" in sql
    assert "PARTITION BY ga,segment" in sql
    assert "SELECT offline.ts, g.ga, '-1'::jsonb" in sql


def test_host_history_locf_postgres_fixture():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run PostgreSQL fixture")
    mod = _load_generate_dashboards()
    fixture = """WITH events(house_id,ga,ts,value) AS (VALUES
      ('house','35/1/4','2026-01-01 00:00Z'::timestamptz,'77'::jsonb),
      ('house','35/1/3','2026-01-02 23:59Z'::timestamptz,'1300'::jsonb),
      ('house','35/1/3','2026-01-03 02:00Z'::timestamptz,'1301'::jsonb),
      ('house','35/1/1','2026-01-03 03:00Z'::timestamptz,'false'::jsonb),
      ('house','35/1/4','2026-01-03 04:00Z'::timestamptz,'80'::jsonb),
      ('house','35/1/3','2026-01-03 05:00Z'::timestamptz,'1302'::jsonb),
      ('house','35/1/3','2026-01-03 05:59Z'::timestamptz,'1303'::jsonb)
    ), current_state(house_id,ga,ts,value) AS (
      SELECT house_id,ga,ts,value FROM events WHERE false
    ) """
    sql = mod._ai_events_ts_sql([("35/1/4", "PWM"), ("35/1/3", "RPM")])
    sql = sql.replace("$__timeFrom()", "'2026-01-03 00:00Z'").replace(
        "$__timeTo()", "'2026-01-03 06:00Z'").replace(
        "$__timeGroupAlias(e.ts, $__interval)", "date_trunc('minute',e.ts) AS time")
    query = fixture + "SELECT to_char(time AT TIME ZONE 'UTC','HH24:MI'), coalesce(\"PWM\"::text,'null') FROM (" + sql + ") q WHERE extract(minute FROM time)=0 ORDER BY time;"
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=query, text=True, capture_output=True, check=True)
    assert result.stdout.strip().splitlines() == [
        "00:00|77", "02:00|77", "03:00|null", "04:00|80", "05:00|80", "06:00|80",
    ]


def test_plug_calendar_retains_missing_days_and_russian_labels():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for PostgreSQL calendar fixture")
    mod = _load_generate_dashboards()
    query = mod._ai_plug_daily_sql().replace(
        "$__timeFrom()", "timestamptz '2026-12-01 00:00+03'"
    ).replace("$__timeTo()", "timestamptz '2026-12-03 23:59+03'").replace(
        "$__timeFilter(e.ts)", "e.ts BETWEEN timestamptz '2026-12-01 00:00+03' AND timestamptz '2026-12-03 23:59+03'"
    )
    sql = """WITH events(house_id,device_id,ga,type,ts,value,raw_json) AS (VALUES
      ('house','lm-main','35/1/23','knx.groupwrite',timestamptz '2026-12-01 10:00+03','10'::jsonb, '{}'::jsonb),
      ('house','zigbee2mqtt-archive','35/1/23','zigbee.report',timestamptz '2026-12-01 11:00+03','11'::jsonb, '{"archive_source":"iot-gw-zigbee2mqtt-log"}'::jsonb)
    ), result AS (""" + query + """)
    SELECT "День", "Учтено, кВт·ч", "Покрытие, ч" FROM result;"""
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=sql, text=True, capture_output=True, check=True)
    rows = result.stdout.strip().splitlines()
    assert rows[0].startswith("01.12.2026|1|1.")
    assert rows[1:] == ["02.12.2026||", "03.12.2026||"]


def test_host_recovers_after_old_offline_but_keeps_new_offline():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for availability recovery fixture")
    mod = _load_generate_dashboards()
    cases = [
        # A fresh real measurement supersedes a historical offline notice.
        ("5 minutes", "1 minute", "30", 1),
        # A newer or simultaneous offline wins over the measurement.
        ("10 seconds", "1 minute", "30", 0),
        ("1 minute", "1 minute", "30", 0),
        # An old measurement cannot claim fresh connection.
        ("10 minutes", "5 minutes", "30", 0),
        # Invalid / sentinel data cannot act as evidence of recovery.
        ("5 minutes", "1 minute", "-1", 0),
        ("5 minutes", "1 minute", '"invalid"', 0),
    ]
    for offline_age, reading_age, value, expected in cases:
        fixture = f"""WITH events(house_id,ga,ts,value) AS (VALUES
          ('house','35/1/1',now()-interval '{offline_age}','false'::jsonb),
          ('house','35/1/2',now()-interval '{reading_age}','{value}'::jsonb),
          ('house','35/1/1',now()+interval '1 minute','true'::jsonb)
        ) SELECT value FROM ({mod._ai_srv_online_sql()}) q;"""
        result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                                input=fixture, text=True, capture_output=True, check=True)
        assert result.stdout.strip() == str(expected), (offline_age, reading_age, value)

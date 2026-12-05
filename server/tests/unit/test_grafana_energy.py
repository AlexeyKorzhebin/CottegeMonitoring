"""Regression checks for the generated electricity queries."""

import importlib.util
import os
from pathlib import Path
import shlex
import subprocess

import pytest


def load_generator():
    path = Path(__file__).resolve().parents[2] / "deploy/grafana/generate_dashboards.py"
    spec = importlib.util.spec_from_file_location("grafana", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dashboard_defaults_and_shared_tariff():
    generator = load_generator()
    electricity = generator.energy()
    overview = generator.overview()
    assert electricity["time"]["from"] == "now-30d"
    assert not next(
        link["keepTime"] for link in overview["links"] if link.get("title") == "Electricity"
    )
    assert electricity["timezone"] == overview["timezone"] == "Europe/Moscow"
    period, = electricity["templating"]["list"]
    assert period["name"] == "daily_period"
    assert period["current"] == {"text": "30 дней", "value": "29d/d", "selected": True}
    daily = next(p for p in electricity["panels"] if p["title"] == "Расход и стоимость по дням")
    assert daily["timeFrom"] == "${daily_period}"
    assert not overview.get("templating", {}).get("list")


def test_cost_over_tariff_boundary_and_empty_month():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    generator = load_generator()
    monthly = generator.energy_rollup_sql("'2026-08-01 00:00+03'", "'2026-11-01 00:00+03'")
    clipped = generator.energy_rollup_sql("'2026-10-02 00:00+03'", "'2026-10-03 00:00+03'")
    fixture = """
WITH events AS (
    SELECT ts::timestamptz, 'house'::text AS house_id, '32/1/59'::text AS ga, to_jsonb(kwh) AS value
    FROM (VALUES
        ('2026-09-01 00:00+03', 10000),
        ('2026-09-01 00:15+03', 12000),
        ('2026-09-30 23:55+03', 14000),
        ('2026-10-01 00:00+03', 14000),
        ('2026-10-01 23:50+03', 17800),
        ('2026-10-01 23:59+03', 17800),
        ('2026-10-02 00:05+03', 17800),
        ('2026-10-02 00:55+03', 18000),
        ('2026-10-02 23:59+03', 18000),
        ('2026-10-03 00:00+03', 18000),
        ('2026-10-30 23:59+03', 19999),
        ('2026-10-31 00:01+03', 19999),
        ('2026-10-31 23:55+03', 20001)
    ) AS readings(ts, kwh)
)
"""
    sql = fixture + f"""
SELECT month, coalesce(month_kwh::text, 'null'), coalesce(round(month_rub, 2)::text, 'null')
FROM ({monthly}) AS days
GROUP BY month, month_kwh, month_rub ORDER BY month;
""" + fixture + f"""
SELECT day, round(day_rub, 2),
       round(day_tier1_rub, 2), round(day_tier2_rub, 2), round(day_tier3_rub, 2)
FROM ({clipped}) AS days
WHERE day IN (date '2026-10-02', date '2026-10-31')
ORDER BY day;
"""
    result = subprocess.run(
        [*shlex.split(command), "-XAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "2026-08-01|null|null",
        "2026-09-01|4000|25198.00",
        "2026-10-01|6001|45988.86",
        "2026-10-02|1550.00|746.00|804.00|0.00",
        "2026-10-31|18.90|0.00|8.04|10.86",
    ]


def test_daily_dates_and_month_history_use_their_own_granularity():
    panels = {panel["title"]: panel for panel in load_generator().energy()["panels"]}
    daily = panels["Расход и стоимость по дням"]
    assert daily["type"] == "timeseries"
    assert daily["options"]["tooltip"]["mode"] == "multi"
    assert daily["fieldConfig"]["defaults"]["custom"]["stacking"]["mode"] == "normal"
    consumption = next(o for o in daily["fieldConfig"]["overrides"] if o["matcher"]["options"] == "Расход")
    props = {p["id"]: p["value"] for p in consumption["properties"]}
    assert props["custom.drawStyle"] == "line"
    assert props["custom.axisPlacement"] == "right"
    assert props["custom.stacking"]["mode"] == "none"
    target, = daily["targets"]
    assert target["format"] == "time_series"
    sql = target["rawSql"]
    assert 'AS "time"' in sql
    assert "day_kwh" in sql and all(f"day_tier{tier}_rub" in sql for tier in (1, 2, 3))
    assert "$__timeFrom()" in sql and "$__timeTo()" in sql
    assert "Оценка стоимости по дням" not in panels
    assert "Расход по диапазонам" not in panels
    history_sql = panels["Месяцы · расход и оценка"]["targets"][0]["rawSql"]
    assert "$__timeFrom()" not in history_sql
    assert "interval '11 months'" in history_sql


def test_dashboards_show_the_same_copyable_meter_reading_at_the_top():
    generator = load_generator()
    for dashboard in (generator.overview(), generator.energy()):
        meter = dashboard["panels"][0]
        assert meter["gridPos"] == {"x": 0, "y": 0, "w": 6, "h": 4}
        assert sum(p["gridPos"]["w"] for p in dashboard["panels"] if p["gridPos"]["y"] == 0) == 24
        assert meter["title"] == "Передать поставщику"
        assert meter["fieldConfig"]["defaults"]["custom"]["inspect"]
        target, = meter["targets"]
        sql = target["rawSql"]
        assert "value::text" in sql and "32/1/59" in sql
        assert "Обновлено" not in sql and "$__time" not in sql


def test_meter_preserves_copy_text_and_distinguishes_stale_readings():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    query = load_generator().supplier_meter(2)["targets"][0]["rawSql"]
    inputs = ["interval '59 minutes'", "interval '61 minutes'", "NULL::interval"]
    fixture = """
WITH current_state AS (
    SELECT 'house' AS house_id, '32-1-59' AS ga, to_jsonb(71580.4) AS value,
           now() - {age} AS ts WHERE {age} IS NOT NULL
)
"""
    sql = "\n".join(fixture.format(age=age) + f"""
SELECT "Показание, кВт·ч", style::jsonb->>'color' FROM ({query}) AS result;
""" for age in inputs)
    result = subprocess.run(
        [*shlex.split(command), "-XAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "71580.40|#73BF69",
        "71580.40|#F2495C",
        "Нет показаний|#F2495C",
    ]

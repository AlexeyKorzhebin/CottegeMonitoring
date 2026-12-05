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
    assert electricity["time"]["from"] == "now/M"
    assert electricity["timezone"] == overview["timezone"] == "Europe/Moscow"
    assert not any(dash.get("templating", {}).get("list") for dash in (electricity, overview))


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
        ('2026-10-31 23:55+03', 20001)
    ) AS readings(ts, kwh)
)
"""
    sql = fixture + f"""
SELECT month, coalesce(month_kwh::text, 'null'), coalesce(round(month_rub, 2)::text, 'null')
FROM ({monthly}) AS days
GROUP BY month, month_kwh, month_rub ORDER BY month;
""" + fixture + f"""
SELECT day, round(day_rub, 2)
FROM ({clipped}) AS days
WHERE day = date '2026-10-02';
"""
    result = subprocess.run(
        [*shlex.split(command), "-XAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "2026-08-01|null|null",
        "2026-09-01|4000|25198.00",
        "2026-10-01|6001|45988.86",
        "2026-10-02|1550.00",
    ]


def test_daily_dates_and_month_history_use_their_own_granularity():
    panels = {panel["title"]: panel for panel in load_generator().energy()["panels"]}
    for title in ("Расход по дням", "Оценка стоимости по дням"):
        assert panels[title]["type"] == "barchart"
        assert panels[title]["options"]["xField"] == "Дата МСК"
        assert panels[title]["targets"][0]["format"] == "table"
    for title in ("Расход по диапазонам", "Месяцы · расход и оценка"):
        sql = panels[title]["targets"][0]["rawSql"]
        assert "$__timeFrom()" not in sql
        assert "interval '11 months'" in sql


def test_overview_stat_selects_the_text_meter_timestamp():
    overview = load_generator().overview()
    timestamp = next(panel for panel in overview["panels"] if panel.get("description", "").startswith(
        "Время последнего полученного показания"
    ))
    assert timestamp["options"]["reduceOptions"]["fields"] == "/^value$/"

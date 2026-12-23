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
    assert electricity["time"]["from"] == "now-29d/d"
    assert not next(
        link["keepTime"] for link in overview["links"] if link.get("title") == "Electricity"
    )
    assert electricity["timezone"] == overview["timezone"] == "Europe/Moscow"
    presets = {r["display"]: r for r in electricity["timepicker"]["quick_ranges"]}
    assert presets["Последние 30 дней"]["from"] == electricity["time"]["from"]
    assert presets["7 дней"]["from"] == "now-6d/d"
    daily = next(p for p in electricity["panels"] if p["title"] == "Расход и стоимость по дням")
    assert all("timeFrom" not in p and "timeShift" not in p for p in electricity["panels"])
    controls = next(p for p in electricity["panels"] if p["type"] == "text")
    assert "from=" not in controls["options"]["content"]
    assert "DD.MM.YYYY" in daily["targets"][0]["rawSql"]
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
    SELECT ts::timestamptz, 'house'::text AS house_id, '32/1/59'::text AS ga, to_jsonb(kwh) AS value, 'knx.groupwrite'::text AS type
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


def test_selected_hours_keep_monthly_tariff_position_in_daily_graph():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    generator = load_generator()
    days = generator.energy_selected_days_sql("'2026-10-02 06:00+03'", "'2026-10-02 12:00+03'")
    # In the selected six hours the counter crosses 3,900 kWh for October.
    sql = f"""
WITH energy_monthly_samples AS (
    SELECT ts::timestamptz, 'house' AS house_id, '32/1/59' AS ga,
           to_jsonb(kwh) AS value, 'knx.groupwrite' AS type
    FROM (VALUES
        ('2026-10-01 00:00+03', 1000), ('2026-10-01 23:58+03', 4880),
        ('2026-10-02 00:00+03', 4880), ('2026-10-02 06:00+03', 4890),
        ('2026-10-02 12:00+03', 4910), ('2026-10-02 23:58+03', 4930)
    ) sample(ts, kwh)
)
SELECT day, day_kwh, round(day_rub, 2),
       round(day_tier1_rub, 2), round(day_tier2_rub, 2), round(day_tier3_rub, 2)
FROM ({days}) d;
"""
    result = subprocess.run(
        [*shlex.split(command), "-XAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.strip() == "2026-10-02|20|155.00|74.60|80.40|0.00"


def test_daily_and_monthly_charts_use_unique_calendar_rows_and_share_monthly_data():
    panels = {panel["title"]: panel for panel in load_generator().energy()["panels"]}
    daily = panels["Расход и стоимость по дням"]
    monthly = panels["Расход и стоимость по месяцам"]
    for panel, date_format in ((daily, "DD.MM.YYYY"), (monthly, "MM.YYYY")):
        assert panel["type"] == "volkovlabs-echarts-panel"
        assert "type: 'category', data: periods" in panel["options"]["getOption"]
        assert "stack: 'rub'" in panel["options"]["getOption"]
        assert "type: 'line', yAxisIndex: 1" in panel["options"]["getOption"]
        target, = panel["targets"]
        assert target["format"] == "table"
        assert date_format in target["rawSql"]
    assert "$__timeFrom()" in daily["targets"][0]["rawSql"] and "$__timeTo()" in daily["targets"][0]["rawSql"]
    assert "$__time" not in monthly["targets"][0]["rawSql"]
    assert "${month_period:sqlstring}" in monthly["targets"][0]["rawSql"]
    table = panels["Месяцы · расход и оценка"]
    assert table["targets"][0]["panelId"] == monthly["id"]
    summary = panels["Расход за месяц"]
    for name in ("До порога", "Стоимость", "Ставка"):
        assert panels[name]["targets"][0]["panelId"] == summary["id"]


def test_local_month_picker_bounds_across_new_year():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    # Capture the boundaries passed to the cache independently of installed tariff data.
    query = load_generator().energy_monthly_history_sql().replace(
        "energy_monthly_cached(", "pg_temp.capture_bounds("
    ).replace("now()", "timestamptz '2027-01-05 10:00+03'")
    sql = """
SET TIME ZONE 'Europe/Moscow';
CREATE FUNCTION pg_temp.capture_bounds(a timestamptz, b timestamptz)
RETURNS TABLE(first_month date, after_month date) LANGUAGE sql AS 'SELECT a::date, b::date';
"""
    for period in ("rolling12", "this_year", "last_year", "2026-09..2026-10", "2026-09..2026-09"):
        sql += query.replace("${month_period:sqlstring}", f"'{period}'") + ";\n"
    result = subprocess.run(
        [*shlex.split(command), "-qXAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "2026-02-01|2027-02-01", "2027-01-01|2027-02-01", "2026-01-01|2027-01-01",
        "2026-09-01|2026-11-01", "2026-09-01|2026-10-01",
    ]


def test_monthly_cache_query_and_canonical_function_are_in_sync():
    generator = load_generator()
    monthly = generator.energy_monthly_history_sql()
    assert "energy_monthly_cached" in monthly
    assert "${month_period:sqlstring}" in monthly and "$__time" not in monthly
    assert "energy_monthly_cached" not in generator.energy_current_month_sql()
    assert "energy_monthly_cached" not in generator.energy_rollup_sql()
    sql_path = Path(__file__).resolve().parents[2] / "alembic/sql/energy_monthly_uncached.sql"
    sql = sql_path.read_text(encoding="utf-8")
    assert sql == generator.energy_monthly_uncached_function_sql()
    assert "CROSS JOIN LATERAL" in sql
    assert "e.house_id = 'house'" not in sql
    assert sql.count("e.house_id = p_house_id") == 2
    assert sql.count("FROM public.energy_monthly_samples e") == 2
    assert "FROM events e" in generator.energy_rollup_sql()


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
    cases = [
        ("interval '59 minutes'", "interval '59 minutes'", "71580.4"),
        ("interval '61 minutes'", "interval '61 minutes'", "71580.4"),
        ("NULL::interval", "NULL::interval", "71580.4"),
        ("interval '1 minute'", "interval '61 minutes'", "71580.4"),
        ("interval '1 minute'", "interval '1 minute'", "71579.4"),
    ]
    fixture = """
WITH current_state AS (
    SELECT 'house' AS house_id, '32-1-59' AS ga, to_jsonb(71580.4) AS value,
           now() - {state_age} AS ts WHERE {state_age} IS NOT NULL
), events AS (
    SELECT 'house' AS house_id, '32/1/59' AS ga, 'knx.groupwrite' AS type,
           to_jsonb({event_value}::numeric) AS value, now() - {event_age} AS ts
    WHERE {event_age} IS NOT NULL
)
"""
    sql = "\n".join(fixture.format(state_age=state_age, event_age=event_age, event_value=value) + f"""
SELECT "Показание, кВт·ч", style::jsonb->>'color' FROM ({query}) AS result;
""" for state_age, event_age, value in cases)
    result = subprocess.run(
        [*shlex.split(command), "-XAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "71580.40|#73BF69",
        "71580.40|#F2495C",
        "Нет показаний|#F2495C",
        "71580.40|#F2495C",
        "71580.40|#F2495C",
    ]


def test_recover_day_pair_only_with_a_consistent_completed_day_report():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    rollup = load_generator().energy_rollup_sql("'2026-11-01 00:00+03'", "'2026-11-06 00:00+03'")
    readings = """
        ('2026-10-31 23:59', 0), ('2026-11-01 00:00', 0), ('2026-11-01 23:59', 3880),
        ('2026-11-02 00:00', 3880), ('2026-11-02 23:00', 3895),
        ('2026-11-03 20:00', 3925), ('2026-11-03 23:59', 3930),
        ('2026-11-04 00:01', 3930), ('2026-11-04 12:00', 3935),
        ('2026-11-04 12:05', 3932), ('2026-11-04 23:59', 3940),
        ('2026-11-05 00:01', 3940), ('2026-11-05 12:00', 7), ('2026-11-05 23:59', 3950)
    """
    # Missing, too small, sufficient, or conflicting completed-day totals.
    statements = ["SET TIME ZONE 'Europe/Moscow';"]
    for report, preceding_report in (("NULL", "NULL"), ("3", "NULL"), ("18", "NULL"), ("18", "31")):
        statements.append(f"""
WITH events AS (
    SELECT ts::timestamptz, 'house'::text AS house_id, '32/1/59'::text AS ga, to_jsonb(kwh) AS value, 'knx.groupwrite'::text AS type
    FROM (VALUES {readings}) AS r(ts, kwh)
    UNION ALL
    SELECT '2026-11-04 00:02'::timestamptz, 'house', '32/1/58', to_jsonb({report}::numeric), 'knx.groupwrite'
    UNION ALL
    SELECT '2026-11-03 00:02'::timestamptz, 'house', '32/1/58', to_jsonb({preceding_report}::numeric), 'knx.groupwrite'
)
SELECT day, day_kwh, day_source, round(day_tier1_rub, 2), round(day_tier2_rub, 2), month_kwh
FROM ({rollup}) days WHERE day BETWEEN '2026-11-02' AND '2026-11-05' ORDER BY day;
""")
    result = subprocess.run(
        [*shlex.split(command), "-qXAt", "-v", "ON_ERROR_STOP=1"],
        input="\n".join(statements), text=True, capture_output=True, check=True,
    )
    without_split = ["2026-11-02|||||3950", "2026-11-03|||||3950"]
    corrections = ["2026-11-04|10|3|0.00|80.40|3950", "2026-11-05|||||3950"]
    assert result.stdout.splitlines() == (without_split + corrections) * 2 + [
        "2026-11-02|32|1|149.20|96.48|3950", "2026-11-03|18|2|0.00|144.72|3950",
        *corrections,
    ] + without_split + corrections


def test_hourly_corrections_partial_windows_and_archive_fallback():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    generator = load_generator()
    hourly = generator.energy_hour_sql().replace(
        "$__timeFrom()", "'2026-11-11 00:00+03'::timestamptz"
    ).replace("$__timeTo()", "'2026-11-11 04:30+03'::timestamptz")
    sql = f"""
SET TIME ZONE 'Europe/Moscow';
WITH events AS (
    SELECT ts::timestamptz, 'house' AS house_id, ga, to_jsonb(kwh) AS value, 'knx.groupwrite' AS type
    FROM (VALUES
        ('2026-11-10 23:59', '32/1/59', 100), ('2026-11-11 00:01', '32/1/59', 101),
        ('2026-11-11 00:15', '32/1/59', 106), ('2026-11-11 00:20', '32/1/59', 104),
        ('2026-11-11 00:59', '32/1/59', 109), ('2026-11-11 02:05', '32/1/59', 125),
        ('2026-11-11 02:10', '32/1/59', 128), ('2026-11-11 03:02', '32/1/57', 7)
    ) r(ts,ga,kwh)
), lm_trend_archive_samples AS (
    SELECT 'house' AS house_id, '32/1/35' AS ga, 'AVERAGE' AS aggregation, 3600 AS resolution_seconds,
           hour AS bucket_start, hour + interval '1 hour' AS bucket_end, 1500.0 AS value
    FROM generate_series('2026-11-11 00:00+03'::timestamptz,
                         '2026-11-11 04:00+03'::timestamptz, interval '1 hour') AS hour
)
SELECT to_char(time,'HH24:MI'), round(value::numeric,2), metric FROM ({hourly}) h ORDER BY time;
"""
    result = subprocess.run(
        [*shlex.split(command), "-qXAt", "-v", "ON_ERROR_STOP=1"],
        input=sql, text=True, capture_output=True, check=True,
    )
    assert result.stdout.splitlines() == [
        "00:00|9.00|Расход", "01:00|1.50|По средней мощности LM",
        "02:00|7.00|Расход", "03:00|1.50|По средней мощности LM",
    ]


def test_technical_panels_visible_on_open():
    panels = load_generator().energy()["panels"]
    section = next(p for p in panels if p["type"] == "row" and "по фазам" in p["title"])
    assert not section["collapsed"]
    by_title = {p["title"]: p for p in panels[panels.index(section) + 1:]}
    expected = {"Мощность по фазам (P L1/L2/L3)", "Urms L1/L2/L3", "Irms L1/L2/L3",
                "Активная P", "Реактивная Q", "Полная S", "Коэффициент PF", "Частота",
                "Total P", "Часовой регистр", "Суточный регистр", "Total AP energy"}
    assert expected <= by_title.keys()
    phase = by_title["Мощность по фазам (P L1/L2/L3)"]
    controls = next(p for p in panels if p["type"] == "text")
    assert f"/grafana/d/cottage-energy/?${{__url_time_range}}&viewPanel={phase['id']}" in controls["options"]["content"]


def test_summary_quality_is_visible_next_to_values():
    generator = load_generator()
    panels = {p['title']: p for p in generator.energy()['panels']}
    summary = panels['Расход за месяц']
    sql = summary['targets'][0]['rawSql']
    assert "'Тариф не задан'" in sql
    assert sql.count("'≈ ' || status") == 2
    for title, field in [('Расход за месяц', 'consumption_quality'),
                         ('Стоимость', 'cost_quality'),
                         ('До порога', 'threshold_quality'), ('Ставка', 'rate_quality')]:
        panel = panels[title]
        assert field in panel['options']['reduceOptions']['fields']
        assert panel['options']['reduceOptions'].get('values', False) is False
        assert any(p['id'] == 'unit' and p['value'] == 'string'
                   for override in panel['fieldConfig']['overrides'] for p in override['properties'])


def test_daily_comparison_shows_actual_approximate_boundaries():
    command = os.getenv('GRAFANA_TEST_PSQL')
    if not command:
        pytest.skip('Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture')
    generator = load_generator()
    query = generator.energy_current_day_sql().replace('now()', "'2026-11-11 12:00+03'::timestamptz")
    fixture = """
WITH events AS (
 SELECT ts::timestamptz, 'house' AS house_id, '32/1/59' AS ga,
        to_jsonb(kwh) AS value, 'knx.groupwrite' AS type
 FROM (VALUES ('2026-11-10 23:58+03', 100), ('2026-11-11 11:52+03', 112),
              ('2026-11-09 23:55+03', 80), ('2026-11-10 11:45+03', 91)) r(ts,kwh)
)
"""
    result = subprocess.run([*shlex.split(command), '-qXAt', '-v', 'ON_ERROR_STOP=1'],
                            input=fixture + f'SELECT today_kwh, yesterday_kwh, quality FROM ({query}) d;',
                            text=True, capture_output=True, check=True)
    assert result.stdout.strip() == '12|11|Вчера: ≈ слабые границы'
    comparison = generator.energy_hour_sql(today_comparison=True)
    assert 'WHERE slot < extract(hour FROM c.local_now)' not in comparison
    assert 'CASE WHEN slot < extract(hour FROM c.local_now) THEN today.kwh END' in comparison
    assert 'Сегодня · ≈ средняя мощность LM' in comparison
    assert 'Вчера · счётчик/регистр' in comparison


def test_historical_tariff_warning_preserves_other_quality():
    panels = {p['title']: p for p in load_generator().energy()['panels']}
    daily = panels['Расход и стоимость по дням']['targets'][0]['rawSql']
    monthly = panels['Расход и стоимость по месяцам']['targets'][0]['rawSql']
    assert "d.day_kwh IS NOT NULL AND d.day_rub IS NULL" in daily
    assert "month_kwh IS NOT NULL AND month_rub IS NULL" in monthly
    assert "concat_ws('; ', CASE d.day_source" in daily
    assert "concat_ws('; ', status," in monthly
    assert "'Тариф не задан'" in daily and "'Тариф не задан'" in monthly
    assert panels['Стоимость']['fieldConfig']['defaults']['noValue'] == 'Нет данных'
    assert panels['Ставка']['fieldConfig']['defaults']['noValue'] == 'Нет данных'
    assert "WHEN tier IS NULL THEN 'Нет данных о расходе'" in panels['Расход за месяц']['targets'][0]['rawSql']
    table = panels['Месяцы · расход и оценка']
    assert 'Показания' in table['transformations'][0]['options']['include']['names']


def test_overview_light_count_distinguishes_unknown_states():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    generator = load_generator()
    query = generator._overview_light_count_sql()
    fixtures = [
        "SELECT 'house'::text AS house_id, '1-2-1'::text AS ga, 'true'::jsonb AS value WHERE false",
        "SELECT 'house'::text AS house_id, ga, value FROM (VALUES ('1-2-1', 'true'::jsonb), ('1-2-2', 'false'::jsonb), ('1-2-99', 'true'::jsonb)) s(ga,value)",
    ]
    sql = "\n".join(f"WITH current_state AS ({fixture}) SELECT * FROM ({query}) q;" for fixture in fixtures)
    result = subprocess.run([*shlex.split(command), "-qXAt", "-v", "ON_ERROR_STOP=1"],
                            input=sql, text=True, capture_output=True, check=True)
    assert result.stdout.splitlines() == ["0|20", "1|18"]


def test_period_summary_never_presents_partial_sum_as_complete():
    command = os.getenv('GRAFANA_TEST_PSQL')
    if not command:
        pytest.skip('Set GRAFANA_TEST_PSQL for period summary fixture')
    g = load_generator()
    for rows, expected in [
        ('(10::numeric,70::numeric,NULL::int),(20,160,NULL)', '30|230.00'),
        ('(10::numeric,70::numeric,NULL::int),(NULL,NULL,NULL)', 'missing|missing'),
        ('(10::numeric,NULL::numeric,NULL::int)', '10|missing'),
    ]:
        days = 'SELECT * FROM (VALUES ' + rows + ') d(day_kwh,day_rub,day_source)'
        sql = "SELECT coalesce(kwh::text,'missing'),coalesce(rub::text,'missing') FROM (" + g.energy_period_summary_sql(days) + ') q;'
        r = subprocess.run([*shlex.split(command), '-XqAt', '-v', 'ON_ERROR_STOP=1'], input=sql, text=True, capture_output=True, check=True)
        assert r.stdout.strip() == expected


def test_meter_readings_use_bill_boundaries_and_reject_stale_samples():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for bill boundary fixture")
    g = load_generator()
    fixture = """
    WITH energy_monthly_samples AS (
        SELECT ts::timestamptz, 'house' AS house_id, '32/1/59' AS ga,
               to_jsonb(kwh) AS value, 'knx.groupwrite' AS type
        FROM (VALUES
            ('2026-10-31 23:59+03', 100), ('2026-11-01 00:00+03', 101),
            ('2026-11-01 11:59+03', 112), ('2026-11-01 12:01+03', 113),
            ('2026-11-01 23:57+03', 124), ('2026-11-02 00:01+03', 125)
        ) s(ts, kwh)
    )
    """
    queries = []
    for end in ("01 12:00", "01 14:00", "02 00:00"):
        bill = g.energy_bill_sql("'2026-11-01 00:00+03'", f"'2026-11-{end}+03'")
        queries.append(f"SELECT meter_start, meter_end, kwh FROM ({bill}) q")
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=fixture + " UNION ALL ".join(queries) + ";",
                            text=True, capture_output=True, check=True)
    assert result.stdout.splitlines() == ["100|112|12", "100||", "100|125|25"]


def test_efficiency_shares_the_meter_and_prices_the_difference_across_tiers():
    g = load_generator()
    board = g.efficiency()
    assert board["timezone"] == "Europe/Moscow" and board["time"]["from"] == "now-29d/d"
    for panel in board["panels"][1:6]:
        assert panel["targets"][0]["panelId"] == board["panels"][0]["id"]
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for efficiency fixture")
    # 10 kWh left in tier 1. Actual and normal consumption both cross into tier 2.
    query = g.efficiency_sql().replace(g.energy_selected_days_sql(efficiency=True), """
        SELECT date '2026-11-05' AS day, 20::numeric AS day_kwh, 155::numeric AS day_rub,
               NULL::int AS day_source, $__timeFrom() AS lo, $__timeTo() AS hi,
               7.46 AS rate1, 8.04 AS rate2, 10.86 AS rate3,
               date '2026-11-01' AS month, 3890::numeric AS prior_kwh
    """).replace("$__timeFrom()", "timestamptz '2026-11-05 00:00+03'").replace(
        "$__timeTo()", "timestamptz '2026-11-06 00:00+03'")
    query = query.replace("public.energy_efficiency_models", """(SELECT 75.706::float8 AS intercept,
        -3.85::float8 AS slope,-9 AS low_c,5 AS high_c,26 AS samples,5 AS mae,date '2026-12-22' AS trained_on) seed""")
    sql = ""
    for temp in (0, 12):
        sql += f"""
        WITH events AS (
            SELECT ts, 'house' AS house_id, 'knx.groupwrite' AS type, '32/5/1' AS ga,
                   to_jsonb({temp}) AS value
            FROM generate_series(timestamptz '2026-11-05 00:00+03',
                                 timestamptz '2026-11-05 23:00+03',interval '1 hour') ts
        ), lm_trend_archive_samples AS (
            SELECT ts AS bucket_start, ts AS bucket_end, ga, house_id, 0 AS resolution_seconds,
                   0::float8 AS value FROM events WHERE false
        )
        SELECT actual_total,round(saved,2),round(saved_rub,2),heat FROM ({query}) result;
        """
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=sql, text=True, capture_output=True, check=True)
    assert result.stdout.splitlines() == ["20|55.71|447.88|", "20|||"]


def test_efficiency_training_and_floor_coverage():
    g = load_generator()
    zones = g.floor_energy_sql()
    assert "('1/4/5', 'Гостиная 1', 2200)" in zones and "('1/4/6', 'Гостиная 2', 200)" in zones
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for efficiency fixtures")
    zones = zones.replace("public.energy_floor_samples", "samples").replace(
        "$__timeFrom()", "timestamptz '2026-12-01 00:00+03'").replace(
        "$__timeTo()", "timestamptz '2026-12-01 00:10+03'")
    sql = f"""
        WITH events AS (
            SELECT 'house' AS house_id,'knx.groupwrite' AS type,'1/4/5' AS ga,
                   timestamptz '2026-11-30 23:59+03' AS ts,'true'::jsonb AS value
        ), samples AS (
            SELECT '1/4/5' AS ga, timestamptz '2026-12-01 00:08+03' AS ts, false AS active
        )
        SELECT "Учтено, кВт·ч", "Покрытие" FROM ({zones}) z
        WHERE "Зона" IN ('Гостиная 1','Гостиная 2') ORDER BY "Зона";
    """
    for n in (19, 20):
        train = g.efficiency_query("efficiency_train.sql").replace("__DAILY__", f"""
            WITH events AS (
                SELECT NULL::timestamptz AS ts, NULL::text AS ga, NULL::jsonb AS value,
                       NULL::text AS house_id, NULL::text AS type WHERE false
            ), daily AS (
                SELECT date '2026-11-01'+i AS day, i-10 AS outside, 75-4*(i-10) AS day_kwh,
                       NULL::int AS day_source, 1 AS fraction, 23 AS inside, 1 AS room_swing
                FROM generate_series(0,{n-1}) i
                UNION ALL SELECT date '2026-12-01', -5, 45, NULL, 1, 11, 1
                UNION ALL SELECT date '2026-12-02', -5, 150, NULL, 1, 22, 9
            )""").replace("from_at", "now()-interval '1 year'").replace("to_at", "now()")
        sql += f"SELECT count(*), max(round(a)), max(round(b)) FROM ({train}) t;"
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=sql, text=True, capture_output=True, check=True)
    assert result.stdout.splitlines() == ["0.15|60.0", "|0.0", "0||", "1|75|-4"]

"""Calendar and missing-data regression for the LogicMachine load table."""

import json
import os
from pathlib import Path
import shlex
import subprocess

import pytest


def test_lm_daily_table_includes_exactly_14_moscow_dates_and_preserves_missing_values():
    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL to run the PostgreSQL fixture")
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'load_sql_dashboards', Path(__file__).parents[2] / 'deploy/grafana/generate_dashboards.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    panel = next(p for p in g.lm_load()["panels"] if p["id"] == 10)
    sql = panel["targets"][0]["rawSql"].replace("now()", "timestamptz '2026-12-06 00:02+03'")
    fixture = f"""
WITH events AS (
 SELECT 'house' AS house_id, '34/1/8' AS ga, '1.5'::jsonb AS value,
        timestamptz '2026-12-05 21:00Z' AS ts
 UNION ALL SELECT 'house', '34/1/8', '"bad"'::jsonb, timestamptz '2026-12-05 21:01Z'
), result AS ({sql})
SELECT count(*), count(DISTINCT "Дата"), min("Средняя"), sum("Замеров"),
       count(*) FILTER (WHERE "Дата" = '06.12.2026' AND "Примечание" = 'Неполные сутки'),
       count(*) FILTER (WHERE "Примечание" = 'Нет данных' AND "Средняя" IS NULL),
       count(*) FILTER (WHERE "Дата" = '23.11.2026')
FROM result;
"""
    result = subprocess.run(
        [*shlex.split(command), "-qXAt", "-v", "ON_ERROR_STOP=1"],
        input=fixture, text=True, capture_output=True, check=True,
    )
    assert result.stdout.strip() == "42|14|1.500|1|1|41|3"


def test_all_three_current_load_cards_keep_their_links_and_use_their_own_measurements():
    dashboard = Path(__file__).resolve().parents[2] / "deploy/grafana/dashboards/cottage_lm_load.json"
    panels = {p["id"]: p for p in json.loads(dashboard.read_text())["panels"]}
    for panel_id, name, ga in [(3, "load1", "34/1/6"), (4, "load5", "34/1/7"), (5, "load15", "34/1/8")]:
        panel = panels[panel_id]
        assert panel["type"] == "stat"
        assert panel["title"].split(" · ")[0] == name
        assert f"e.ga = '{ga}'" in panel["targets"][0]["rawSql"]
        assert panel["gridPos"]["y"] < panels[8]["gridPos"]["y"]


def test_load_generator_keeps_numeric_measurements_and_explicit_time_scopes():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'load_dashboards', Path(__file__).parents[2] / 'deploy/grafana/generate_dashboards.py')
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    panels = {p['id']: p for p in g.lm_load()['panels']}
    for panel_id in (3, 4, 5, 8, 10):
        assert "jsonb_typeof(e.value) = 'number'" in panels[panel_id]['targets'][0]['rawSql']
    for panel_id in (3, 4, 5):
        assert panels[panel_id]['options']['text']['valueSize'] >= 80
    for panel_id in (3, 4, 5, 10):
        assert 'независимо от выбранного периода' in panels[panel_id]['description']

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
    dashboard = Path(__file__).resolve().parents[2] / "deploy/grafana/dashboards/cottage_lm_load.json"
    panel = next(p for p in json.loads(dashboard.read_text())["panels"] if p["id"] == 10)
    sql = panel["targets"][0]["rawSql"].replace("now()", "timestamptz '2026-12-06 00:02+03'")
    fixture = f"""
WITH events AS (
 SELECT 'house' AS house_id, '34/1/8' AS ga, '1.5'::jsonb AS value,
        timestamptz '2026-12-05 21:00Z' AS ts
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

"""Climate and battery audit regressions."""
import importlib.util
from pathlib import Path


def generator():
    spec = importlib.util.spec_from_file_location(
        "climate_dashboards", Path(__file__).parents[2] / "deploy/grafana/generate_dashboards.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_current_climate_precedes_every_history_and_retains_filters():
    panels = generator().climate()["panels"]
    current = [p for p in panels if p["type"] in ("table", "canvas")]
    history = [p for p in panels if p["type"] in ("timeseries", "state-timeline")]
    assert max(p["gridPos"]["y"] + p["gridPos"]["h"] for p in current) <= min(p["gridPos"]["y"] for p in history)
    air = next(p for p in panels if p["id"] == 1003)
    assert "${climate_room:sqlstring}" in air["targets"][0]["rawSql"]
    assert "LEFT JOIN current_state" in air["targets"][0]["rawSql"]
    zones = next(p for p in panels if p["title"] == "Зоны ТП: воздух, цель и пол")
    assert air["gridPos"] == {"x": 0, "y": 0, "w": 12, "h": 15}
    assert zones["gridPos"] == {"x": 12, "y": 0, "w": 12, "h": 15}
    assert 'GROUP BY v.room' in air["targets"][0]["rawSql"]
    assert len({p["id"] for p in panels}) == len(panels)
    assert not any(p["type"] == "text" for p in panels)


def test_weather_keeps_direction_units_and_missing_values():
    weather = next(p for p in generator().climate()["panels"] if p["title"] == "Погода сейчас")
    sql = weather["targets"][0]["rawSql"]
    assert "'32/5/5'" in sql
    assert "мм рт. ст." in sql and "°C" in sql and "Влажность, %" in sql
    assert "LEFT JOIN current_state" in sql


def test_battery_missing_differs_from_zero_and_age_is_event_based():
    panels = generator().batteries()["panels"]
    battery = next(p for p in panels if p["title"] == "Батарейки")
    sql = battery["targets"][0]["rawSql"]
    assert "coalesce" not in sql.lower()
    assert 'now() - last_event.ts' in sql
    assert 'cs.ts AS "Снимок обновлён"' in sql
    assert battery["fieldConfig"]["defaults"]["noValue"] == "Нет данных"
    assert next(p for p in panels if p["type"] == "timeseries")["id"] == 5


def test_battery_freshness_uses_numeric_events_not_snapshot_time():
    import os
    import shlex
    import subprocess
    import pytest

    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for battery freshness fixture")
    panel = next(p for p in generator().batteries()["panels"] if p["title"] == "Батарейки")
    sql = panel["targets"][0]["rawSql"]
    fixture = """WITH objects(house_id,ga,name,tags) AS (VALUES
      ('house','test/recent','recent','battery'), ('house','test/old','old','battery'),
      ('house','test/missing','missing','battery')
    ), current_state(house_id,ga,value,ts) AS (VALUES
      ('house','test/recent','0'::jsonb,now()), ('house','test/old','90'::jsonb,now()),
      ('house','test/missing','80'::jsonb,now())
    ), events(house_id,ga,type,value,ts) AS (VALUES
      ('house','test/recent','knx.groupwrite','0'::jsonb,now()-interval '1 hour'),
      ('house','test/old','knx.groupresponse','90'::jsonb,now()-interval '25 hours'),
      ('house','test/old','knx.groupwrite','"invalid"'::jsonb,now())
    ), result AS (""" + sql + """)
    SELECT count(*) FILTER (WHERE "Заряд, %"=0 AND "Заряд"='red|0 %' AND "Свежесть KNX"='Свежие данные'),
      count(*) FILTER (WHERE "Заряд, %" IN (80,90) AND "Заряд" IN ('red|80 %','red|90 %')
        AND "Последнее событие KNX" LIKE 'red|%'
        AND "Свежесть KNX"='Нет свежих данных') FROM result;"""
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=fixture, text=True, capture_output=True, check=True)
    assert result.stdout.strip() == "1|2"
    assert "Последний заряд без свежих данных" not in sql
    for name in ("Заряд", "Последнее событие KNX"):
        override = next(o for o in panel["fieldConfig"]["overrides"] if o["matcher"]["options"] == name)
        mappings = next(p["value"] for p in override["properties"] if p["id"] == "mappings")
        assert mappings[0]["options"]["result"] == {"text": "$1", "color": "red"}



def test_relay_missing_snapshot_is_unknown_instead_of_off():
    import os
    import shlex
    import subprocess
    import pytest

    command = os.getenv("GRAFANA_TEST_PSQL")
    if not command:
        pytest.skip("Set GRAFANA_TEST_PSQL for relay state fixture")
    sql = generator().heat_tiles("test", 0, 0, 24, 5)["targets"][0]["rawSql"]
    fixture = """WITH current_state(house_id,ga,value) AS (VALUES
      ('house','1-5-2','true'::jsonb), ('house','1-5-3','false'::jsonb),
      ('house','1-5-4','"invalid"'::jsonb)
    ), result AS (""" + sql + """)
    SELECT count(*), count(*) FILTER (WHERE value=1),
      count(*) FILTER (WHERE value=0), count(*) FILTER (WHERE value=-1) FROM result;"""
    result = subprocess.run([*shlex.split(command), "-XqAt", "-v", "ON_ERROR_STOP=1"],
                            input=fixture, text=True, capture_output=True, check=True)
    assert result.stdout.strip() == "13|1|1|11"

import importlib.util
import json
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
    serial = next(p for p in dash["panels"] if p.get("title") == "Serial")
    protection = next(p for p in dash["panels"] if p.get("title") == "Защита")
    reason = next(p for p in dash["panels"] if p.get("title") == "Причина")
    when = next(p for p in dash["panels"] if p.get("title") == "Время")
    crash_temp = next(p for p in dash["panels"] if p.get("title") == "°C аварии")
    for panel in (serial, protection, reason, when):
        sql = panel["targets"][0]["rawSql"]
        assert "AS time" not in sql
        assert panel["options"]["reduceOptions"]["fields"] == "/^value$/"
        assert panel["fieldConfig"]["defaults"]["noValue"]
    assert "нет данных" in serial["targets"][0]["rawSql"]
    assert "offline" in serial["targets"][0]["rawSql"]
    assert "interval '3 minutes'" in serial["targets"][0]["rawSql"]
    assert "нет" in reason["targets"][0]["rawSql"]
    assert "Europe/Moscow" in when["targets"][0]["rawSql"]
    assert crash_temp["fieldConfig"]["defaults"]["mappings"] == mod.AI_MISSING_NUM_MAPPINGS


def test_ai_srv_vram_free_stat() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    free = next(p for p in dash["panels"] if p.get("title") == "VRAM свободно")
    used = next(p for p in dash["panels"] if p.get("title") == "VRAM занято")
    sql = free["targets"][0]["rawSql"]
    assert "35/1/9" in sql
    assert str(int(mod.AI_VRAM_TOTAL_GIB)) in sql or "64" in sql
    assert free["fieldConfig"]["defaults"]["thresholds"] == mod.AI_VRAM_FREE_THRESHOLDS
    assert free["fieldConfig"]["defaults"]["unit"] == "suffix:GiB"
    assert used["targets"][0]["rawSql"]


def test_ai_srv_history_holds_sparse_series_across_range() -> None:
    """VRAM may have zero points in a short window — seed start/end or series vanishes."""
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    gpu = next(p for p in dash["panels"] if p.get("title") == "GPU % / VRAM / мощность")
    sql = gpu["targets"][0]["rawSql"]
    assert "last_before" in sql
    assert "last_at_end" in sql
    assert "35/1/9" in sql
    assert gpu["fieldConfig"]["defaults"]["custom"]["spanNulls"] == mod.SPAN_NULLS_AI_SRV_MS


def test_ai_srv_online_follows_fresh_measurements() -> None:
    mod = _load_generate_dashboards()
    dash = mod.ai_srv()
    online = next(p for p in dash["panels"] if p.get("title") == "Online")
    sql = online["targets"][0]["rawSql"]
    assert "interval '3 minutes'" in sql
    for ga in ("35/1/2", "35/1/3", "35/1/4", "35/1/8", "35/1/10"):
        assert ga in sql
    assert "'35/1/1'" not in sql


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
    for title in ("Розетка: мощность / ток / напряжение", "Розетка: энергия, кВт·ч"):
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
    for title, ga, *_ in mod.AI_SRV_PLUG_METRICS:
        panel = next(p for p in mod.ai_srv()["panels"] if p.get("title") == title)
        sql = panel["targets"][0]["rawSql"]
        assert ga in sql and "FROM events e" in sql
        assert "устарело" in sql and "to_char(e.ts" in sql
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

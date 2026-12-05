#!/usr/bin/env python3
"""Generate CottageMonitoring Grafana dashboards (JSON) for file provisioning."""

from __future__ import annotations

import json
from pathlib import Path

DS = {"type": "postgres", "uid": "cottage-monitoring-pg"}
OUT = Path(__file__).resolve().parent / "dashboards"

NUM = "(e.value #>> '{}')::double precision"
BOOL01 = "CASE WHEN lower(e.value #>> '{}') IN ('true','t','1') THEN 1 ELSE 0 END"
CS_NUM = "(cs.value #>> '{}')::double precision"
CS_BOOL = "CASE WHEN lower(cs.value #>> '{}') IN ('true','t','1') THEN 1 ELSE 0 END"
CS_JOIN = "replace(cs.ga, '-', '/')"

# Одноставочный тариф, сельский населённый пункт, Московская область.
# II полугодие 2026 (с 01.07.2026): 7.46 ₽/кВт·ч — 1-й диапазон (до 3900 кВт·ч/мес),
# 8.04 — 2-й (3900–6000), 10.86 — 3-й. Распоряжение Комитета по ценам и тарифам МО
# № 396-Р от 29.12.2025. Если регион/категория другие — менять здесь одно число.
# Сельский тариф, Московская область, одноставочный. Три диапазона за месяц.
# IV квартал 2026 (с 01.10.2026): 7,46 / 8,04 / 10,86 ₽/кВт·ч (распоряжение 396-Р).
TARIFF_RUB_KWH = 7.46   # 1-й: до 3900 кВт·ч
TARIFF_RUB_KWH_2 = 8.04  # 2-й: 3901–6000
TARIFF_RUB_KWH_3 = 10.86  # 3-й: свыше 6000
TIER1_MAX_KWH = 3900
TIER2_MAX_KWH = 6000
# До 01.10.2026 (I–III кварталы 2026): 6,29 / 6,67 / 6,77 ₽/кВт·ч (тот же 396-Р).
TARIFF_SWITCH_ISO = "2026-10-01"
TARIFF_PREV = (6.29, 6.67, 6.77)

# Порог для gauge мощности дома: зелёный до 4 кВт, жёлтый до 7, красный выше.
POWER_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "semi-dark-green", "value": None},
        {"color": "semi-dark-yellow", "value": 4000},
        {"color": "orange", "value": 7000},
        {"color": "semi-dark-red", "value": 9000},
    ],
}

# Instant lights: status 1/2/* (wall switches), not stale control 1/1/* (R-017).
LIGHTS_NOW_DESC = (
    "Жёлтая лампа = горит, тёмная = выключен. "
    "Источник: status 1/2/* (факт с выключателя), не control 1/1/*."
)
LIGHTS_HISTORY_DESC = (
    "Строб: жёлтый = ВКЛ, тёмный = выкл. Ширина полосы = сколько горел. "
    "Наведите курсор — длительность интервала. Сырые events, без группировки по интервалу."
)
LIGHT_ICON_ON = (
    "https://elion.black-castle.ru/grafana/public/img/cottage/light-on-128.png"
)
LIGHT_ICON_OFF = (
    "https://elion.black-castle.ru/grafana/public/img/cottage/light-off-128.png"
)
# Same GAs as history charts. Canvas cannot spawn elements from query rows.
LIGHTS_1F = [
    ("Гостиная", "1/2/6"),
    ("Кухня", "1/2/7"),
    ("Спальня", "1/2/4"),
    ("Холл", "1/2/3"),
    ("Тамбур", "1/2/2"),
    ("Серверная", "1/2/9"),
    ("Ванная", "1/2/8"),
    ("Торшер", "1/2/18"),
    ("Подсветка кухня", "1/2/19"),
]
LIGHTS_2F = [
    ("Настя", "1/2/12"),
    ("Тим", "1/2/13"),
    ("Кабинет", "1/2/14"),
    ("Холл 2эт", "1/2/15"),
    ("Гостевая", "1/2/11"),
    ("Ванна 2эт", "1/2/16"),
    ("Чердак", "1/2/17"),
    ("Тайфайтер", "1/2/20"),
]
LIGHTS_OUT = [
    ("Крыльцо", "1/2/1"),
    ("Терраса", "1/2/5"),
    ("Балкон", "1/2/10"),
]

# Тёплые полы: все зоны из manage_warm_floor.lua (floor 1/3/*, status 1/5/*).
# (label, floor_temp_ga, relay_status_ga) — GA совпадают по последнему октету.
HEAT_ZONES = [
    ("Тамбур", "1/3/2", "1/5/2"),
    ("Холл 1", "1/3/3", "1/5/3"),
    ("Спальня", "1/3/4", "1/5/4"),
    ("Гостиная 1", "1/3/5", "1/5/5"),
    ("Гостиная 2", "1/3/6", "1/5/6"),
    ("Кухня", "1/3/7", "1/5/7"),
    ("Ванная 1", "1/3/8", "1/5/8"),
    ("Холл 2", "1/3/10", "1/5/10"),
    ("Гостевая", "1/3/11", "1/5/11"),
    ("Настя", "1/3/12", "1/5/12"),
    ("Тим", "1/3/13", "1/5/13"),
    ("Ванная 2", "1/3/14", "1/5/14"),
    ("Кабинет", "1/3/15", "1/5/15"),
]
HEAT_RELAY_HISTORY_DESC = (
    "Строб как у света: жёлтый = реле ВКЛ (греет), тёмный = выкл. "
    "Ширина полосы = сколько грело. Status 1/5/*, сырые events."
)

# Zigbee воздух 33/1/* — все комнатные датчики (без чайника 33/1/37+).
# Тамбура отдельного воздуха нет (только пол 1/3/2). Гостевая = fl2_bedroom.
AIR_TEMP = [
    ("Улица", "32/5/1"),
    ("Серверная", "33/1/1"),
    ("Спальня 1эт", "33/1/4"),
    ("Гостиная", "33/1/7"),
    ("Ванная 1эт", "33/1/10"),
    ("Кухня", "33/1/13"),
    ("Кабинет", "33/1/16"),
    ("Тим", "33/1/19"),
    ("Настя", "33/1/22"),
    ("Холл 2эт", "33/1/25"),
    ("Холл 1эт", "33/1/28"),
    ("Ванная 2эт", "33/1/31"),
    ("Гостевая", "33/1/34"),
]
AIR_HUMIDITY = [
    ("Улица", "32/5/3"),
    ("Серверная", "33/1/2"),
    ("Спальня 1эт", "33/1/5"),
    ("Гостиная", "33/1/8"),
    ("Ванная 1эт", "33/1/11"),
    ("Кухня", "33/1/14"),
    ("Кабинет", "33/1/17"),
    ("Тим", "33/1/20"),
    ("Настя", "33/1/23"),
    ("Холл 2эт", "33/1/26"),
    ("Холл 1эт", "33/1/29"),
    ("Ванная 2эт", "33/1/32"),
    ("Гостевая", "33/1/35"),
]
BATTERIES = [
    ("Серверная", "33/1/3"),
    ("Спальня 1эт", "33/1/6"),
    ("Гостиная", "33/1/9"),
    ("Ванная 1эт", "33/1/12"),
    ("Кухня", "33/1/15"),
    ("Кабинет", "33/1/18"),
    ("Тим", "33/1/21"),
    ("Настя", "33/1/24"),
    ("Холл 2эт", "33/1/27"),
    ("Холл 1эт", "33/1/30"),
    ("Ванная 2эт", "33/1/33"),
    ("Гостевая", "33/1/36"),
]

# Cross-links between cottage dashboards (root_url includes /grafana/).
DASH_LINKS = [
    {
        "title": "Overview",
        "type": "link",
        "url": "/grafana/d/cottage-overview/",
        "icon": "home",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "Electricity",
        "type": "link",
        "url": "/grafana/d/cottage-energy/",
        "icon": "bolt",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "Climate",
        "type": "link",
        "url": "/grafana/d/cottage-climate/",
        "icon": "cloud",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "Lights",
        "type": "link",
        "url": "/grafana/d/cottage-lights/",
        "icon": "circle",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "Batteries",
        "type": "link",
        "url": "/grafana/d/cottage-batteries/",
        "icon": "battery",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "LM Load",
        "type": "link",
        "url": "/grafana/d/cottage-lm-load/",
        "icon": "heart-rate",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "AI-SRV",
        "type": "link",
        "url": "/grafana/d/cottage-ai-srv/",
        "icon": "monitor",
        "keepTime": True,
        "targetBlank": False,
    },
    {
        "title": "Все Cottage",
        "type": "dashboards",
        "tags": ["cottage"],
        "asDropdown": True,
        "includeVars": False,
        "keepTime": True,
        "targetBlank": False,
    },
]

NAV_MD = (
    "**Cottage:** "
    "[Overview](/grafana/d/cottage-overview/) · "
    "[Electricity](/grafana/d/cottage-energy/) · "
    "[Climate](/grafana/d/cottage-climate/) · "
    "[Lights](/grafana/d/cottage-lights/) · "
    "[Batteries](/grafana/d/cottage-batteries/) · "
    "[LM Load](/grafana/d/cottage-lm-load/) · "
    "[AI-SRV](/grafana/d/cottage-ai-srv/)"
)

# Utility meter: consumption Total — kWh with 2 decimals (no SI→MWh scaling).
METER_TOTAL_GA = "32/1/59"
METER_SQL = f"""
SELECT cs.ts AS time,
  round({CS_NUM}::numeric, 2) AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{METER_TOTAL_GA}'
""".strip()
METER_DESC = (
    "GA 32/1/59 energy_meter — consumption Total. "
    "Показания счётчика для ЖКХ, кВт·ч с точностью до 0.01."
)

_PANEL_ID = 0


def _next_id() -> int:
    global _PANEL_ID
    _PANEL_ID += 1
    return _PANEL_ID


def panel_common(title: str, ptype: str, x: int, y: int, w: int, h: int, **extra):
    p = {
        "id": _next_id(),
        "type": ptype,
        "title": title,
        "datasource": DS,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [],
    }
    p.update(extra)
    return p


def sql_target(ref: str, raw_sql: str, fmt: str = "time_series"):
    return {"refId": ref, "rawQuery": True, "format": fmt, "rawSql": raw_sql}


def nav_panel(y: int):
    p = panel_common("", "text", 0, y, 24, 2)
    p.pop("datasource", None)
    p["targets"] = []
    p["options"] = {
        "mode": "markdown",
        "content": NAV_MD,
    }
    p["transparent"] = True
    return p


# Connect sparse telemetry across empty $__timeGroup buckets (skip-unchanged MQTT).
# 1h: glue short traffic-optimization gaps; longer silence still shows as a break.
# Binary panels use state-timeline instead.
SPAN_NULLS_MS = 60 * 60 * 1000  # 1 hour
# AI-SRV VRAM (35/1/9) often silent many hours when unchanged (live max gap ~16h).
SPAN_NULLS_AI_SRV_MS = 24 * 60 * 60 * 1000  # 24 hours
INSERT_NULLS_MS = 2 * 24 * 60 * 60 * 1000  # 2 days between raw points


def timeseries(
    title,
    x,
    y,
    w,
    h,
    sql,
    unit=None,
    fill_opacity=0,
    description=None,
    span_nulls_ms: int | None = None,
):
    """Line chart. Default fill_opacity=0 — area fills under multi-series (°C/%) are noise."""
    p = panel_common(title, "timeseries", x, y, w, h)
    p["targets"] = [sql_target("A", sql)]
    # Do NOT use $__timeGroupAlias(..., NULL) over long ranges — it can allocate
    # huge null arrays and crash the browser (RangeError: Invalid array length).
    field_cfg = {
        "defaults": {
            "custom": {
                "fillOpacity": fill_opacity,
                "spanNulls": SPAN_NULLS_MS if span_nulls_ms is None else span_nulls_ms,
                # Also break if consecutive raw points are > 2 days apart.
                "insertNulls": INSERT_NULLS_MS,
                "lineInterpolation": "linear",
            }
        }
    }
    if unit:
        field_cfg["defaults"]["unit"] = unit
    p["fieldConfig"] = field_cfg
    p["options"] = {
        "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
        "tooltip": {"mode": "multi", "sort": "none"},
    }
    if description:
        p["description"] = description
    return p


def bars(
    title,
    x,
    y,
    w,
    h,
    sql,
    unit=None,
    description=None,
    stacking="none",
    bar_width=0.8,
    time_from=None,
    time_to=None,
):
    """Bar chart on a time axis — one bar per bucket, no smoothing.

    Bars are quantities (kWh per hour/day), not levels: keep spanNulls and
    insertNulls off, otherwise a missing bucket would be bridged by a line.
    Several series are drawn side by side (grouped) unless stacking != "none".
    """
    p = timeseries(title, x, y, w, h, sql, unit=unit, description=description)
    custom = p["fieldConfig"]["defaults"]["custom"]
    custom.update(
        {
            "drawStyle": "bars",
            "lineWidth": 0,
            "fillOpacity": 85,
            "barAlignment": 0,
            "barWidthFactor": bar_width,
            "stacking": {"mode": stacking, "group": "A"},
            "gradientMode": "none",
            "spanNulls": False,
        }
    )
    custom.pop("insertNulls", None)
    p["options"]["tooltip"] = {"mode": "multi", "sort": "none"}
    if time_from:
        # Panel-level range override (e.g. hourly stays 24h while the dashboard
        # default is 30d; monthly needs a year).
        p["timeFrom"] = time_from
    if time_to:
        # "Сегодня vs вчера" needs the full day: future hours carry yesterday's bars.
        p["timeTo"] = time_to
    return p


def grouped_bars(
    title,
    x,
    y,
    w,
    h,
    sql,
    unit=None,
    description=None,
    time_from=None,
    time_to=None,
    x_field=None,
    x_tick_label_rotation=0,
):
    """Bars side by side per x value (Bar chart panel).

    The time-series panel draws several bar series on top of each other; the
    barchart panel is the one that groups them ("Categorical charts with group
    support"). xField is omitted: barchart picks the first time field.
    """
    p = panel_common(title, "barchart", x, y, w, h)
    # Categorical x (string hour) => "table"; "time_series" without a time column is a 400.
    p["targets"] = [sql_target("A", sql, fmt="table")]
    defaults: dict = {
        "custom": {"fillOpacity": 85, "lineWidth": 1, "gradientMode": "none"},
    }
    if unit:
        defaults["unit"] = unit
    p["fieldConfig"] = {"defaults": defaults, "overrides": []}
    p["options"] = {
        "orientation": "vertical",
        "stacking": "none",
        "groupWidth": 0.7,
        "barWidth": 0.9,
        "barRadius": 0,
        "fullHighlight": False,
        "showValue": "never",
        "xTickLabelRotation": x_tick_label_rotation,
        "xTickLabelSpacing": 0,
        "xTickLabelMaxLength": 24,
        "legend": {"showLegend": True, "displayMode": "list", "placement": "bottom"},
        "tooltip": {"mode": "multi", "sort": "none"},
    }
    if x_field:
        p["options"]["xField"] = x_field
    if time_from:
        p["timeFrom"] = time_from
    if time_to:
        p["timeTo"] = time_to
    if description:
        p["description"] = description
    return p


def stat(
    title,
    x,
    y,
    w,
    h,
    sql,
    unit=None,
    decimals=1,
    description=None,
    mappings=None,
    graph_mode="area",
    text_mode="auto",
    color_mode="value",
    no_value=None,
    reduce_fields=None,
):
    p = panel_common(title, "stat", x, y, w, h)
    p["targets"] = [sql_target("A", sql, fmt="table")]
    defaults: dict = {
        "decimals": decimals,
        "color": {"mode": "thresholds"},
    }
    if unit:
        defaults["unit"] = unit
    if mappings:
        defaults["mappings"] = mappings
    if no_value is not None:
        defaults["noValue"] = no_value
    p["fieldConfig"] = {"defaults": defaults}
    reduce: dict = {"calcs": ["lastNotNull"]}
    if reduce_fields:
        reduce["fields"] = reduce_fields
    p["options"] = {
        "reduceOptions": reduce,
        "colorMode": color_mode,
        "graphMode": graph_mode,
        "textMode": text_mode,
    }
    if description:
        p["description"] = description
    return p


def gauge(
    title,
    x,
    y,
    w,
    h,
    sql,
    unit=None,
    decimals=1,
    min_value=0,
    max_value=100,
    thresholds=None,
    description=None,
):
    """Single-value gauge with thresholds (shows how close to the limit)."""
    p = panel_common(title, "gauge", x, y, w, h)
    p["targets"] = [sql_target("A", sql, fmt="table")]
    defaults: dict = {
        "decimals": decimals,
        "min": min_value,
        "max": max_value,
        "color": {"mode": "thresholds"},
    }
    if unit:
        defaults["unit"] = unit
    if thresholds:
        defaults["thresholds"] = thresholds
    p["fieldConfig"] = {"defaults": defaults}
    p["options"] = {
        "reduceOptions": {"calcs": ["lastNotNull"]},
        "showThresholdLabels": False,
        "showThresholdMarkers": True,
        "orientation": "auto",
    }
    if description:
        p["description"] = description
    return p


def on_off_stat(title, x, y, w, h, sql, description=None):
    """Boolean 0/1 → ON/OFF with colors."""
    return stat(
        title,
        x,
        y,
        w,
        h,
        sql,
        decimals=0,
        description=description,
        graph_mode="none",
        text_mode="value",
        color_mode="background",
        mappings=[
            {
                "type": "value",
                "options": {
                    "0": {"text": "OFF", "color": "semi-dark-red", "index": 0},
                    "1": {"text": "ON", "color": "semi-dark-green", "index": 1},
                },
            }
        ],
    )


def _light_icon_sql(rooms: list[tuple[str, str]]) -> str:
    """One row, one URL column per room. Canvas Field mode needs named columns."""
    cols = []
    for name, ga in rooms:
        cols.append(
            f"""  MAX(CASE WHEN {CS_JOIN} = '{ga}' THEN
    CASE WHEN {CS_BOOL} = 1 THEN '{LIGHT_ICON_ON}' ELSE '{LIGHT_ICON_OFF}' END
  END) AS "{name}\""""
        )
    gas = ", ".join(f"'{ga}'" for _name, ga in rooms)
    return (
        "SELECT\n"
        + ",\n".join(cols)
        + f"\nFROM current_state cs\nWHERE cs.house_id = 'house'\n  AND {CS_JOIN} IN ({gas})"
    )


def _canvas_rect(*, name, left, top, width, height, image_field=None, text=None, text_size=12):
    el = {
        "name": name,
        "type": "rectangle",
        "constraint": {"horizontal": "left", "vertical": "top"},
        "placement": {
            "left": left,
            "top": top,
            "width": width,
            "height": height,
            "rotation": 0,
        },
        "background": {"color": {"fixed": "transparent"}},
        "border": {"width": 0},
        "connections": [],
        "config": {
            "align": "center",
            "valign": "middle",
            "color": {"fixed": "#C8C8C8"},
        },
    }
    if image_field:
        el["background"]["image"] = {"mode": "field", "field": image_field}
        el["background"]["size"] = "contain"
    if text is not None:
        el["config"]["text"] = {"mode": "fixed", "fixed": text}
        el["config"]["size"] = text_size
    return el


def light_tiles(title, x, y, w, h, rooms: list[tuple[str, str]], cols: int, description=None):
    """Canvas grid: PNG lamp tile + room caption. Stat cannot embed images."""
    icon = 88
    label_h = 22
    gap_x = 16
    gap_y = 10
    pad = 8
    elements = []
    for i, (name, _ga) in enumerate(rooms):
        col = i % cols
        row = i // cols
        left = pad + col * (icon + gap_x)
        top = pad + row * (icon + label_h + gap_y)
        elements.append(
            _canvas_rect(
                name=f"{name} icon",
                left=left,
                top=top,
                width=icon,
                height=icon,
                image_field=name,
            )
        )
        elements.append(
            _canvas_rect(
                name=f"{name} label",
                left=left,
                top=top + icon,
                width=icon,
                height=label_h,
                text=name,
                text_size=11,
            )
        )
    p = panel_common(title, "canvas", x, y, w, h)
    p["targets"] = [sql_target("A", _light_icon_sql(rooms), fmt="table")]
    p["options"] = {
        "inlineEditing": False,
        "showAdvancedTypes": True,
        "panZoom": False,
        "zoomToContent": True,
        "tooltip": {"mode": "none"},
        "root": {"name": "Element", "type": "frame", "elements": elements},
    }
    p["description"] = description or LIGHTS_NOW_DESC
    return p


def _light_history_sql(rooms: list[tuple[str, str]]) -> str:
    """Raw on/off events plus last state at range start (so the first strobe has duration)."""
    cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in rooms)
    gas = ", ".join(f"'{ga}'" for _name, ga in rooms)
    return f"""
WITH last_before AS (
  SELECT DISTINCT ON (e.ga)
    $__timeFrom()::timestamptz AS ts,
    e.ga,
    e.value
  FROM events e
  WHERE e.house_id = 'house'
    AND e.ga IN ({gas})
    AND e.ts < $__timeFrom()::timestamptz
  ORDER BY e.ga, e.ts DESC
),
in_range AS (
  SELECT e.ts, e.ga, e.value
  FROM events e
  WHERE e.house_id = 'house'
    AND e.ga IN ({gas})
    AND $__timeFilter(e.ts)
)
SELECT
  s.ts AS time,
  CASE WHEN lower(s.value #>> '{{}}') IN ('true','t','1') THEN 1 ELSE 0 END AS value,
  CASE s.ga {cases} END AS metric
FROM (
  SELECT ts, ga, value FROM last_before
  UNION ALL
  SELECT ts, ga, value FROM in_range
) s
ORDER BY time, metric
""".strip()


def light_history(
    title,
    x,
    y,
    w,
    h,
    rooms: list[tuple[str, str]],
    description: str | None = None,
):
    """State timeline (strobe): yellow = on, dark = off, bar width = duration."""
    p = panel_common(title, "state-timeline", x, y, w, h)
    p["targets"] = [sql_target("A", _light_history_sql(rooms), fmt="time_series")]
    p["fieldConfig"] = {
        "defaults": {
            "decimals": 0,
            "custom": {
                "fillOpacity": 100,
                "lineWidth": 0,
                "spanNulls": True,
            },
            "color": {"mode": "thresholds"},
            "thresholds": {
                "mode": "absolute",
                "steps": [
                    {"color": "#3A3A3A", "value": None},
                    {"color": "#3A3A3A", "value": 0},
                    {"color": "#F5C400", "value": 1},
                ],
            },
            "mappings": [
                {
                    "type": "value",
                    "options": {
                        "0": {"text": "выкл", "color": "#3A3A3A", "index": 0},
                        "1": {"text": "ВКЛ", "color": "#F5C400", "index": 1},
                    },
                }
            ],
        }
    }
    p["options"] = {
        "mergeValues": True,
        "showValue": "never",
        "alignValue": "center",
        "rowHeight": 0.85,
        "legend": {
            "displayMode": "list",
            "placement": "bottom",
            "showLegend": True,
        },
        "tooltip": {"mode": "single", "sort": "none"},
        "perPage": 20,
    }
    p["description"] = description or LIGHTS_HISTORY_DESC
    return p


def _wide_avg_sql(series: list[tuple[str, str]]) -> str:
    """Wide timeseries: one avg() column per (label, ga)."""
    cols = ",\n  ".join(
        f'avg({NUM}) FILTER (WHERE e.ga = \'{ga}\') AS "{name}"' for name, ga in series
    )
    gas = ", ".join(f"'{ga}'" for _name, ga in series)
    return f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  {cols}
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ({gas})
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip()


def _floor_temp_history_sql(zones: list[tuple[str, str, str]]) -> str:
    """Wide timeseries: one column per floor-temp GA (1/3/*)."""
    return _wide_avg_sql([(name, floor_ga) for name, floor_ga, _relay in zones])


def heat_tiles(title, x, y, w, h, description=None):
    """Glanceable floor-relay grid: orange = heating, dark = off. Status 1/5/*."""
    sql = f"""
SELECT
  now() AS time,
  CASE WHEN {CS_BOOL} = 1 THEN 1 ELSE 0 END AS value,
  replace(replace(o.name, 'ТП - ', ''), ' :status', '') AS metric
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.tags LIKE '%heat%'
  AND o.tags LIKE '%status%'
  AND o.tags NOT LIKE '%control%'
ORDER BY time, metric
""".strip()
    p = panel_common(title, "stat", x, y, w, h)
    p["targets"] = [sql_target("A", sql, fmt="time_series")]
    p["fieldConfig"] = {
        "defaults": {
            "decimals": 0,
            "color": {"mode": "thresholds"},
            "thresholds": {
                "mode": "absolute",
                "steps": [
                    {"color": "#3A3A3A", "value": None},
                    {"color": "#3A3A3A", "value": 0},
                    {"color": "#E85D04", "value": 1},
                ],
            },
            "mappings": [
                {
                    "type": "value",
                    "options": {
                        "0": {"text": "○", "index": 0},
                        "1": {"text": "греет", "index": 1},
                    },
                }
            ],
        }
    }
    p["options"] = {
        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
        "orientation": "auto",
        "textMode": "value_and_name",
        "colorMode": "background",
        "graphMode": "none",
        "justifyMode": "center",
        "wideLayout": True,
        "showPercentChange": False,
    }
    p["description"] = description or "Оранжевая плитка = реле зоны греет. Статусы 1/5/*."
    return p


def table(title, x, y, w, h, sql, description=None, field_config=None):
    p = panel_common(title, "table", x, y, w, h)
    p["targets"] = [sql_target("A", sql, fmt="table")]
    if description:
        p["description"] = description
    if field_config:
        p["fieldConfig"] = field_config
    return p


def meter_stat(title, x, y, w, h):
    """Counter for utilities: e.g. 67126.65 kWh (never auto-scale to MWh)."""
    return stat(
        title,
        x,
        y,
        w,
        h,
        METER_SQL,
        unit="suffix:kWh",
        decimals=2,
        graph_mode="none",
        text_mode="value",
        description=METER_DESC,
    )


def row(title, y):
    return {
        "id": _next_id(),
        "type": "row",
        "title": title,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "collapsed": False,
    }


def textbox_var(name: str, value: str, label: str) -> dict:
    """Dashboard textbox variable (e.g. tariff) — changeable without redeploy."""
    v = str(value)
    return {
        "name": name,
        "label": label,
        "type": "textbox",
        "query": v,
        "current": {"selected": False, "text": v, "value": v},
        "options": [{"selected": True, "text": v, "value": v}],
        "hide": 0,
    }


def dashboard(
    title: str,
    uid: str,
    panels: list,
    tags: list[str],
    refresh="30s",
    time_from="now-24h",
    variables: list | None = None,
):
    # Default auto-refresh 30s (instant tiles + most graphs). Batteries / LM Load use 1m.
    for i, p in enumerate(panels, start=1):
        p["id"] = i
    return {
        "id": None,
        "uid": uid,
        "title": title,
        "tags": tags,
        "timezone": "browser",
        "schemaVersion": 39,
        "version": 1,
        "editable": True,
        "graphTooltip": 1,
        "refresh": refresh,
        "time": {"from": time_from, "to": "now"},
        "templating": {"list": variables or []},
        "annotations": {"list": []},
        "links": DASH_LINKS,
        "panels": panels,
    }


def _tiered_cost_sql(kwh_expr: str, month_expr: str | None = None) -> str:
    """Progressive monthly tariff: 7.46 up to 3900 kWh, 8.04 up to 6000, 10.86 above.

    With month_expr, months before 01.07.2026 use the H1 prices (6.29/6.67/6.77).
    """
    def price(idx: int, name: str) -> str:
        if month_expr is None:
            return f"(${name}::numeric)"
        return (
            f"(CASE WHEN {month_expr} < timestamp '{TARIFF_SWITCH_ISO}' "
            f"THEN {TARIFF_PREV[idx]}::numeric ELSE (${name}::numeric) END)"
        )

    p1, p2, p3 = price(0, "tariff1"), price(1, "tariff2"), price(2, "tariff3")
    return (
        f"(LEAST({kwh_expr}, {TIER1_MAX_KWH})::numeric * {p1}"
        f" + GREATEST(LEAST({kwh_expr}, {TIER2_MAX_KWH}) - {TIER1_MAX_KWH}, 0)::numeric * {p2}"
        f" + GREATEST({kwh_expr} - {TIER2_MAX_KWH}, 0)::numeric * {p3})"
    )


def _today_cost_sql() -> str:
    """Progressive cost of today's kWh: month-to-date prefix + today's delta."""
    f_now = _tiered_cost_sql("(p.prev + p.kwh)", "p.mon")
    f_prev = _tiered_cost_sql("p.prev", "p.mon")
    return f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND e.ts >= (date_trunc('month', now() AT TIME ZONE 'Europe/Moscow') AT TIME ZONE 'Europe/Moscow')
), d AS (
  SELECT (s.ts AT TIME ZONE 'Europe/Moscow')::date AS day,
         sum(s.val - s.prev_v) AS kwh
  FROM s
  WHERE s.prev_v IS NOT NULL AND s.ts - s.prev_ts <= interval '2 hours'
  GROUP BY 1
), p AS (
  SELECT day, kwh, date_trunc('month', day) AS mon,
         coalesce(sum(kwh) OVER (PARTITION BY date_trunc('month', day) ORDER BY day
                  ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS prev
  FROM d
)
SELECT now() AS time, round({f_now} - {f_prev}, 0) AS value
FROM p
WHERE p.day = (now() AT TIME ZONE 'Europe/Moscow')::date
""".strip()



def _energy_kwh_sql(start_expr: str, end_expr: str = "now()", multiplier_sql: str | None = None) -> str:
    """kWh between two timestamps as deltas of the cumulative meter 32/1/59.

    The per-day register 32/1/58 arrives once a day (1 point / 48 h) and cannot be
    used for arithmetic; the cumulative total is sampled every ~2 min.
    """
    value = "coalesce(sum(s.val - s.prev_v), 0)"
    if multiplier_sql is not None:
        value = f"({value} * {multiplier_sql})"
    return f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND e.ts >= {start_expr}
    AND e.ts < {end_expr}
)
SELECT now() AS time, round(({value})::numeric, 2) AS value
FROM s
WHERE s.prev_v IS NOT NULL AND s.ts - s.prev_ts <= interval '2 hours'
""".strip()


def _energy_delta_pct_sql(day_start: str, yday_start: str) -> str:
    """Today vs yesterday energy delta, % (negative = cheaper)."""
    return f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND e.ts >= {yday_start}
    AND e.ts < now()
), a AS (
  SELECT
    sum(s.val - s.prev_v) FILTER (WHERE s.ts >= {day_start}) AS today_kwh,
    sum(s.val - s.prev_v) FILTER (WHERE s.ts <  now() - interval '1 day') AS yday_kwh
  FROM s
  WHERE s.prev_v IS NOT NULL AND s.ts - s.prev_ts <= interval '2 hours'
)
SELECT now() AS time,
       round((((today_kwh / nullif(yday_kwh, 0)) - 1) * 100)::numeric, 1) AS value
FROM a
""".strip()


def overview():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Сейчас", y))
    y += 1

    panels.append(
        on_off_stat(
            "Дом online",
            0,
            y,
            3,
            4,
            """
SELECT now() AS time,
  CASE
    WHEN online_status = 'online'
     AND last_seen > now() - interval '3 minutes'
    THEN 1 ELSE 0
  END AS value
FROM houses WHERE house_id = 'house'
""".strip(),
            description="ON, только если контроллер online и last_seen не старше 3 минут.",
        )
    )
    panels.append(
        on_off_stat(
            "Автоотопление",
            3,
            y,
            3,
            4,
            f"""
SELECT cs.ts AS time, {CS_BOOL} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '1/7/1'
""".strip(),
            description=(
                "GA 1/7/1 — автобалансировка тёплых полов. ON = алгоритм сам включает реле."
            ),
        )
    )
    panels.append(
        gauge(
            "Мощность сейчас",
            6,
            y,
            5,
            4,
            f"""
SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/1/35'
""".strip(),
            unit="watt",
            decimals=0,
            min_value=0,
            max_value=10000,
            thresholds=POWER_THRESHOLDS,
            description=(
                "Total P — активная мощность (сколько реально потребляем прямо сейчас), Вт. "
                "Зелёный до 4 кВт, жёлтый 4–7, красный выше 9."
            ),
        )
    )
    panels.append(
        meter_stat("Показания счётчика", 11, y, 5, 4)
    )
    panels.append(
        stat(
            "За сутки",
            16,
            y,
            3,
            4,
            f"""
SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/1/58'
""".strip(),
            unit="suffix:kWh",
            decimals=2,
            description="Потребление за текущие сутки, кВт·ч.",
        )
    )
    panels.append(
        stat(
            "Улица",
            19,
            y,
            2,
            4,
            f"""
SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/5/1'
""".strip(),
            unit="celsius",
            decimals=1,
            description="Температура снаружи.",
        )
    )
    panels.append(
        stat(
            "PF (коэф. мощности)",
            21,
            y,
            3,
            4,
            f"""
SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/1/38'
""".strip(),
            decimals=2,
            description=(
                "PF = Power Factor (коэффициент мощности). "
                "Показывает, насколько эффективно используется ток: 1.0 — идеально, "
                "ниже ~0.9 — много реактивной нагрузки (насосы, блоки питания). "
                "Не путать с потреблением кВт·ч."
            ),
        )
    )
    y += 4

    panels.append(
        timeseries(
            "Мощность (Total P)",
            0,
            y,
            24,
            7,
            f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) AS "Total P"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga = '32/1/35'
  AND $__timeFilter(e.ts)
GROUP BY 1
ORDER BY 1
""".strip(),
            unit="watt",
            description="Активная мощность дома во времени.",
        )
    )
    y += 7

    # Деньги и сравнение с вчера. Считаем дельты кумулятивного счётчика 32/1/59:
    # регистр "за сутки" (32/1/58) приходит раз в день и для арифметики не годится.
    day_start = "(date_trunc('day', now() AT TIME ZONE 'Europe/Moscow') AT TIME ZONE 'Europe/Moscow')"
    yday_start = f"({day_start} - interval '1 day')"
    panels.append(row("Расход и деньги", y))
    y += 1
    panels.append(
        stat(
            "Стоимость за сутки, ₽",
            0,
            y,
            4,
            4,
            _today_cost_sql(),
            unit="currencyRUB",
            decimals=0,
            no_value="нет данных",
            description=(
                "Сегодняшний расход × тариф $tariff ₽/кВт·ч "
                "(сельский, Московская область, одноставочный). "
                "Тариф меняется в переменной сверху."
            ),
        )
    )
    panels.append(
        stat(
            "Сегодня, кВт·ч",
            4,
            y,
            4,
            4,
            _energy_kwh_sql(day_start),
            unit="suffix:kWh",
            decimals=2,
            no_value="нет данных",
            description="Расход с 00:00 МСК по дельтам счётчика 32/1/59.",
        )
    )
    panels.append(
        stat(
            "Вчера (к этому часу)",
            8,
            y,
            4,
            4,
            _energy_kwh_sql(yday_start, "now() - interval '1 day'"),
            unit="suffix:kWh",
            decimals=2,
            no_value="нет данных",
            description="Расход вчера за тот же интервал, что прошёл с 00:00 сегодня (МСК).",
        )
    )
    delta_pct = stat(
        "Δ к вчера",
        12,
        y,
        4,
        4,
        _energy_delta_pct_sql(day_start, yday_start),
        unit="percent",
        decimals=1,
        no_value="нет данных",
        description="Расход сегодня против вчера за тот же интервал, %. Отрицательное — экономнее.",
    )
    delta_pct["fieldConfig"]["defaults"]["thresholds"] = {
        "mode": "absolute",
        "steps": [
            {"color": "semi-dark-green", "value": None},
            {"color": "semi-dark-yellow", "value": 0},
            {"color": "semi-dark-red", "value": 5},
        ],
    }
    panels.append(delta_pct)
    panels.append(
        stat(
            "Свет включён, шт",
            16,
            y,
            4,
            4,
            """
SELECT now() AS time, count(*) AS value
FROM current_state cs
WHERE cs.house_id = 'house'
  AND replace(cs.ga, '-', '/') LIKE '1/2/%'
  AND lower(cs.value #>> '{}') IN ('true','t','1')
""".strip(),
            decimals=0,
            no_value="нет данных",
            description="Сколько статусов света 1/2/* сейчас в положении ON.",
        )
    )
    y += 4

    panels.append(row("Свет", y))
    y += 1
    panels.append(light_tiles("1 этаж", 0, y, 10, 10, LIGHTS_1F, cols=3))
    panels.append(light_tiles("2 этаж", 10, y, 10, 10, LIGHTS_2F, cols=3))
    panels.append(light_tiles("Улица", 20, y, 4, 10, LIGHTS_OUT, cols=1))
    y += 10

    panels.append(row("Тёплые полы", y))
    y += 1
    panels.append(heat_tiles("Реле зон", 0, y, 24, 5))
    y += 5

    panels.append(row("Температура и влажность в помещениях (воздух 33/1/*)", y))
    y += 1
    panels.append(
        table(
            "Воздух °C",
            0,
            y,
            12,
            8,
            f"""
SELECT
  CASE o.ga
    WHEN '33/1/7' THEN 'Гостиная'
    WHEN '33/1/13' THEN 'Кухня'
    WHEN '33/1/4' THEN 'Спальня 1эт'
    WHEN '33/1/28' THEN 'Холл 1эт'
    WHEN '33/1/10' THEN 'Ванная 1эт'
    WHEN '33/1/1' THEN 'Серверная'
    WHEN '33/1/34' THEN 'Гостевая'
    WHEN '33/1/22' THEN 'Настя'
    WHEN '33/1/19' THEN 'Тим'
    WHEN '33/1/16' THEN 'Кабинет'
    WHEN '33/1/25' THEN 'Холл 2эт'
    WHEN '33/1/31' THEN 'Ванная 2эт'
    ELSE o.name
  END AS room,
  round({CS_NUM}::numeric, 2) AS temp_c,
  cs.ts AS updated
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.tags LIKE '%temperature%'
  AND o.ga LIKE '33/1/%'
ORDER BY room
""".strip(),
            description="Температура воздуха в помещении (Zigbee 33/1/*), не пол.",
        )
    )
    panels.append(
        table(
            "Влажность %",
            12,
            y,
            12,
            8,
            f"""
SELECT
  CASE o.ga
    WHEN '33/1/8' THEN 'Гостиная'
    WHEN '33/1/14' THEN 'Кухня'
    WHEN '33/1/5' THEN 'Спальня 1эт'
    WHEN '33/1/29' THEN 'Холл 1эт'
    WHEN '33/1/11' THEN 'Ванная 1эт'
    WHEN '33/1/2' THEN 'Серверная'
    WHEN '33/1/35' THEN 'Гостевая'
    WHEN '33/1/23' THEN 'Настя'
    WHEN '33/1/20' THEN 'Тим'
    WHEN '33/1/17' THEN 'Кабинет'
    WHEN '33/1/26' THEN 'Холл 2эт'
    WHEN '33/1/32' THEN 'Ванная 2эт'
    ELSE o.name
  END AS room,
  round({CS_NUM}::numeric, 0) AS humidity_pct,
  cs.ts AS updated
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.tags LIKE '%humidity%'
  AND o.ga LIKE '33/1/%'
ORDER BY room
""".strip(),
            description="Влажность воздуха в помещениях (Zigbee 33/1/*).",
        )
    )

    return dashboard(
        "Cottage — Overview",
        "cottage-overview",
        panels,
        ["cottage", "overview"],
        variables=[
            textbox_var("tariff1", f"{TARIFF_RUB_KWH:.2f}", "Тариф 1 (≤3900 кВт·ч)"),
            textbox_var("tariff2", f"{TARIFF_RUB_KWH_2:.2f}", "Тариф 2 (3901–6000)"),
            textbox_var("tariff3", f"{TARIFF_RUB_KWH_3:.2f}", "Тариф 3 (>6000)"),
        ],
    )


def _monthly_energy_sql(kind: str) -> str:
    """Monthly kWh / cost / effective price for the last 12 MSK months.

    generate_series keeps months without data on the axis: NULL (no bar) instead
    of a fake zero. Until 01.10.2026 the rural tariff was 6.29/6.67/6.77.
    """
    cte = f"""
WITH months AS (
  SELECT generate_series(
    date_trunc('month', now() AT TIME ZONE 'Europe/Moscow') - interval '11 months',
    date_trunc('month', now() AT TIME ZONE 'Europe/Moscow'),
    interval '1 month'
  ) AS mon
), s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND e.ts >= ((date_trunc('month', now() AT TIME ZONE 'Europe/Moscow') - interval '11 months') AT TIME ZONE 'Europe/Moscow')
), m AS (
  SELECT date_trunc('month', s.ts AT TIME ZONE 'Europe/Moscow') AS mon,
         sum(s.val - s.prev_v) AS kwh
  FROM s
  WHERE s.prev_v IS NOT NULL AND s.ts - s.prev_ts <= interval '2 hours'
  GROUP BY 1
)
"""
    cost = _tiered_cost_sql("m.kwh", "months.mon")
    if kind == "energy":
        value = 'round(m.kwh::numeric, 1) AS "кВт·ч"'
    elif kind == "cost":
        value = f'round({cost}, 0) AS "₽"'
    else:
        value = f'round({cost} / nullif(m.kwh::numeric, 0), 2) AS "₽/кВт·ч"'
    return f"""{cte}
SELECT
  CASE extract(month FROM months.mon)
    WHEN 1 THEN 'янв' WHEN 2 THEN 'фев' WHEN 3 THEN 'мар'
    WHEN 4 THEN 'апр' WHEN 5 THEN 'май' WHEN 6 THEN 'июн'
    WHEN 7 THEN 'июл' WHEN 8 THEN 'авг' WHEN 9 THEN 'сен'
    WHEN 10 THEN 'окт' WHEN 11 THEN 'ноя' ELSE 'дек' END AS "месяц",
  {value}
FROM months LEFT JOIN m USING (mon)
ORDER BY months.mon""".strip()


def energy():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Мгновенные / счётчик", y))
    y += 1

    # Prominent meter reading for utilities (32/1/59)
    panels.append(meter_stat("Показания счётчика (для ЖКХ)", 0, y, 8, 5))

    specs = [
        (
            "Total P",
            "32/1/35",
            "watt",
            0,
            "Активная мощность — реальное потребление сейчас, Вт (то, за что платим по сути).",
        ),
        (
            "Total Q",
            "32/1/36",
            None,
            0,
            "Реактивная мощность, вар. Не учитывается в кВт·ч, но нагружает сеть (двигатели, ИБП).",
        ),
        (
            "Total S",
            "32/1/37",
            "voltamp",
            0,
            "Полная мощность S = √(P²+Q²), ВА. Сколько «тянет» сеть с учётом реактивной части.",
        ),
        (
            "PF",
            "32/1/38",
            None,
            2,
            "Power Factor — коэффициент мощности (P/S). "
            "1.0 = идеально; ниже 0.9 — много реактивной нагрузки.",
        ),
        (
            "Частота",
            "32/1/7",
            "hertz",
            1,
            "Частота сети, Гц. Норма ~50 Гц.",
        ),
        (
            "Час",
            "32/1/57",
            "suffix:kWh",
            3,
            "Энергия за текущий час, кВт·ч.",
        ),
        (
            "Сутки",
            "32/1/58",
            "suffix:kWh",
            2,
            "Энергия за текущие сутки, кВт·ч.",
        ),
        (
            "AP energy 32/1/39",
            "32/1/39",
            "suffix:kWh",
            2,
            "Другой регистр счётчика (Total AP energy). Для ЖКХ используем 32/1/59 сверху.",
        ),
    ]
    # 8 specs in 2 rows under the big meter? Put them to the right of meter in 2x4
    for i, (title, ga, unit, dec, desc) in enumerate(specs):
        col = 8 + (i % 4) * 4
        row_y = y + (i // 4) * 5
        panels.append(
            stat(
                title,
                col,
                row_y,
                4,
                5,
                f"""
SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'
""".strip(),
                unit=unit,
                decimals=dec,
                description=desc,
            )
        )
    y += 10

    panels.append(row("Мощность", y))
    y += 1
    panels.append(
        timeseries(
            "Total P",
            0,
            y,
            24,
            8,
            f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) AS "Total P"
FROM events e
WHERE e.house_id = 'house' AND e.ga = '32/1/35' AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="watt",
            description="Активная мощность дома, Вт.",
        )
    )
    y += 8
    panels.append(
        timeseries(
            "Мощность по фазам (P L1/L2/L3)",
            0,
            y,
            24,
            8,
            f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) FILTER (WHERE e.ga = '32/1/13') AS "L1",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/21') AS "L2",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/29') AS "L3"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ('32/1/13','32/1/21','32/1/29')
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="watt",
            description="Активная мощность по фазам L1/L2/L3.",
        )
    )
    y += 8

    panels.append(row("Напряжение и ток", y))
    y += 1
    panels.append(
        timeseries(
            "Urms L1/L2/L3",
            0,
            y,
            12,
            7,
            f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) FILTER (WHERE e.ga = '32/1/1') AS "L1",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/3') AS "L2",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/5') AS "L3"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ('32/1/1','32/1/3','32/1/5')
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="volt",
            description="Действующее напряжение по фазам, В. Норма ~230 В.",
        )
    )
    panels.append(
        timeseries(
            "Irms L1/L2/L3",
            12,
            y,
            12,
            7,
            f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) FILTER (WHERE e.ga = '32/1/11') AS "L1",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/19') AS "L2",
  avg({NUM}) FILTER (WHERE e.ga = '32/1/27') AS "L3"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ('32/1/11','32/1/19','32/1/27')
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="amp",
            description="Действующий ток по фазам, А.",
        )
    )
    y += 7

    panels.append(row("Потребление", y))
    y += 1

    # Bars are built from deltas of the cumulative meter (32/1/59). The per-hour
    # (32/1/57) and per-day (32/1/58) registers are published too rarely
    # (27 points / 48 h and 1 point / 48 h) to build bars from them.
    panels.append(
        bars(
            "Энергия по часам",
            0,
            y,
            12,
            9,
            f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND $__timeFilter(e.ts)
)
SELECT date_trunc('hour', s.ts) AS time,
       sum(s.val - s.prev_v) AS "кВт·ч"
FROM s
WHERE s.prev_v IS NOT NULL
  AND s.ts - s.prev_ts <= interval '2 hours'
GROUP BY 1 ORDER BY 1
""".strip(),
            time_from="24h",
            unit="suffix:kWh",
            description="Расход за каждый час, кВт·ч — дельта кумулятивного счётчика 32/1/59. "
            "Разрывы длиннее 2 ч (контроллер был offline) не превращаются в ложный всплеск.",
        )
    )
    panels.append(
        bars(
            "Энергия по дням (МСК)",
            12,
            y,
            12,
            9,
            f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND $__timeFilter(e.ts)
)
SELECT (date_trunc('day', s.ts AT TIME ZONE 'Europe/Moscow') AT TIME ZONE 'Europe/Moscow') AS time,
       sum(s.val - s.prev_v) AS "кВт·ч"
FROM s
WHERE s.prev_v IS NOT NULL
  AND s.ts - s.prev_ts <= interval '2 hours'
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="suffix:kWh",
            description="Суточный расход, кВт·ч. Сутки по московскому времени; период — из календаря сверху.",
        )
    )
    y += 9
    panels.append(
        grouped_bars(
            "Сегодня vs вчера по часам",
            0,
            y,
            24,
            9,
            f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND e.ts >= ((date_trunc('day', now() AT TIME ZONE 'Europe/Moscow') - interval '1 day') AT TIME ZONE 'Europe/Moscow')
    AND e.ts <  ((date_trunc('day', now() AT TIME ZONE 'Europe/Moscow') + interval '1 day') AT TIME ZONE 'Europe/Moscow')
), h AS (
  SELECT date_trunc('hour', s.ts AT TIME ZONE 'Europe/Moscow') AS h_local,
         sum(s.val - s.prev_v) AS kwh
  FROM s
  WHERE s.prev_v IS NOT NULL
    AND s.ts - s.prev_ts <= interval '2 hours'
  GROUP BY 1
)
SELECT to_char(h_local, 'HH24:00') AS "Час",
       sum(kwh) FILTER (WHERE h_local >= date_trunc('day', now() AT TIME ZONE 'Europe/Moscow')) AS "Сегодня",
       sum(kwh) FILTER (WHERE h_local <  date_trunc('day', now() AT TIME ZONE 'Europe/Moscow')) AS "Вчера"
FROM h
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="suffix:kWh",
            description=(
                "Сгруппированные столбики: час сегодня рядом с тем же часом вчера. "
                "Ось — все 24 часа: у часов, которых сегодня ещё не было, видна вчерашняя колонка."
            ),
            x_field="Час",
        )
    )
    y += 9

    panels.append(row("Деньги", y))
    y += 1
    cost_today = _tiered_cost_sql("(p.prev + p.kwh)", "p.mon")
    cost_prev = _tiered_cost_sql("p.prev", "p.mon")
    panels.append(
        bars(
            "Стоимость по дням, ₽",
            0,
            y,
            24,
            9,
            f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '32/1/59'
    AND $__timeFilter(e.ts)
), d AS (
  SELECT (s.ts AT TIME ZONE 'Europe/Moscow')::date AS day,
         sum(s.val - s.prev_v) AS kwh
  FROM s
  WHERE s.prev_v IS NOT NULL AND s.ts - s.prev_ts <= interval '2 hours'
  GROUP BY 1
), p AS (
  SELECT day, kwh, date_trunc('month', day) AS mon,
         coalesce(sum(kwh) OVER (PARTITION BY date_trunc('month', day) ORDER BY day
                  ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS prev
  FROM d
)
SELECT (p.day::timestamp AT TIME ZONE 'Europe/Moscow') AS time,
       round({cost_today} - {cost_prev}, 0) AS "₽"
FROM p
ORDER BY 1
""".strip(),
            unit="currencyRUB",
            description=(
                "Стоимость суток прогрессивно по диапазонам месяца: "
                "7.46 / 8.04 / 10.86 ₽/кВт·ч. Период — из календаря сверху."
            ),
        )
    )

    y += 9

    panels.append(row("По месяцам", y))
    y += 1
    monthly = [
        (
            "Энергия по месяцам",
            "energy",
            "suffix:kWh",
            "Расход по месяцам (МСК) за 12 месяцев. Пустой столбик = данных за месяц нет.",
        ),
        (
            "Стоимость по месяцам",
            "cost",
            "currencyRUB",
            "Стоимость по месяцам прогрессивно: 7.46 / 8.04 / 10.86 ₽/кВт·ч "
            "(до 01.10.2026 — 6.29 / 6.67 / 6.77). Пустой столбик = нет данных.",
        ),
        (
            "Средняя цена, ₽/кВт·ч",
            "price",
            "currencyRUB",
            "Фактическая средняя цена = стоимость / кВт·ч. "
            "При неизменном тарифе совпадает с ним; ниже/выше — если тариф менялся.",
        ),
    ]
    for i, (title, kind, unit, desc) in enumerate(monthly):
        panels.append(
            grouped_bars(
                title,
                i * 8,
                y,
                8,
                10,
                _monthly_energy_sql(kind),
                unit=unit,
                description=desc,
                x_field="месяц",
                x_tick_label_rotation=-90,
            )
        )

    return dashboard(
        "Cottage — Electricity",
        "cottage-energy",
        panels,
        ["cottage", "energy", "electricity"],
        time_from="now-30d",
        variables=[
            textbox_var("tariff1", f"{TARIFF_RUB_KWH:.2f}", "Тариф 1 (≤3900 кВт·ч)"),
            textbox_var("tariff2", f"{TARIFF_RUB_KWH_2:.2f}", "Тариф 2 (3901–6000)"),
            textbox_var("tariff3", f"{TARIFF_RUB_KWH_3:.2f}", "Тариф 3 (>6000)"),
        ],
    )


def climate():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Температура воздуха в помещениях (33/1/*)", y))
    y += 1
    panels.append(
        timeseries(
            "Воздух в комнатах + улица",
            0,
            y,
            24,
            11,
            _wide_avg_sql(AIR_TEMP),
            unit="celsius",
            description=(
                "Все Zigbee-датчики воздуха 33/1/* + улица 32/5/1. "
                "Тамбура отдельного воздуха нет (только пол)."
            ),
        )
    )
    y += 11

    panels.append(row("Влажность в помещениях (33/1/*)", y))
    y += 1
    panels.append(
        timeseries(
            "Влажность воздуха",
            0,
            y,
            16,
            11,
            _wide_avg_sql(AIR_HUMIDITY),
            unit="humidity",
            description="Все Zigbee humidity 33/1/* + улица 32/5/3.",
        )
    )
    panels.append(
        table(
            "Погода сейчас",
            16,
            y,
            8,
            7,
            f"""
SELECT
  CASE o.ga
    WHEN '32/5/1' THEN 'Температура'
    WHEN '32/5/2' THEN 'Ощущается'
    WHEN '32/5/3' THEN 'Влажность'
    WHEN '32/5/4' THEN 'Давление'
    WHEN '32/5/6' THEN 'Ветер м/с'
    WHEN '32/5/7' THEN 'Порывы м/с'
    WHEN '32/5/8' THEN 'Описание'
    ELSE o.name
  END AS metric,
  cs.value #>> '{{}}' AS value,
  cs.ts AS updated
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.ga IN ('32/5/1','32/5/2','32/5/3','32/5/4','32/5/6','32/5/7','32/5/8')
ORDER BY o.ga
""".strip(),
        )
    )
    y += 11

    panels.append(row("Тёплые полы: температура В ПОЛУ (1/3/*) vs уставка", y))
    y += 1
    panels.append(
        table(
            "Зоны ТП (пол, не воздух)",
            0,
            y,
            14,
            10,
            f"""
WITH floor_t AS (
  SELECT o.ga, replace(o.name, 'Темп - ', '') AS zone, {CS_NUM} AS floor_c
  FROM objects o
  JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
  WHERE o.house_id = 'house'
    AND o.tags LIKE '%heat%' AND o.tags LIKE '%temp%'
    AND o.tags NOT LIKE '%setpoint%'
    AND o.ga LIKE '1/3/%'
),
sp AS (
  SELECT o.ga, replace(o.name, 'Уставка ТП - ', '') AS zone, {CS_NUM} AS setpoint_c
  FROM objects o
  JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
  WHERE o.house_id = 'house' AND o.tags LIKE '%setpoint%'
),
rel AS (
  SELECT replace(replace(o.name, 'ТП - ', ''), ' :status', '') AS zone,
         {CS_BOOL} AS relay_on
  FROM objects o
  JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
  WHERE o.house_id = 'house'
    AND o.tags LIKE '%heat%' AND o.tags LIKE '%status%'
)
SELECT
  CASE WHEN coalesce(r.relay_on, 0) = 1 THEN '🔥' ELSE '❄' END AS icon,
  f.zone,
  round(f.floor_c::numeric, 2) AS floor_c,
  round(s.setpoint_c::numeric, 1) AS setpoint_c,
  CASE WHEN coalesce(r.relay_on, 0) = 1 THEN 'ON' ELSE 'OFF' END AS relay
FROM floor_t f
LEFT JOIN sp s ON trim(both FROM s.zone) = trim(both FROM f.zone)
LEFT JOIN rel r ON r.zone = f.zone
  OR r.zone = replace(f.zone, '1 этаж', '1 этажа')
  OR replace(r.zone, '1 этажа', '1 этаж') = f.zone
ORDER BY f.zone
""".strip(),
            description=(
                "🔥 греет / ❄ выкл. "
                "floor_c — температура В ПЛЁНКЕ ПОЛА (1/3/*), не воздух в комнате. "
                "setpoint — уставка комфорта (1/6/*)."
            ),
        )
    )
    floor_ts = timeseries(
        "Температура В ПОЛУ (1/3/*)",
        14,
        y,
        10,
        10,
        _floor_temp_history_sql(HEAT_ZONES),
        unit="celsius",
        description=(
            "Все зоны ТП из manage_warm_floor (1/3/*), не только комнаты с картой. "
            "В т.ч. тамбур, холлы, ванные, кабинет, гостевая. "
            "Красная линия — защитный предел 28 °C."
        ),
    )
    floor_ts["fieldConfig"]["defaults"]["thresholds"] = {
        "mode": "absolute",
        "steps": [
            {"color": "transparent", "value": None},
            {"color": "semi-dark-red", "value": 28},
        ],
    }
    floor_ts["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "line"}
    panels.append(floor_ts)
    y += 10

    panels.append(row("Реле отопления (история)", y))
    y += 1
    heat_relays = [(name, relay_ga) for name, _floor, relay_ga in HEAT_ZONES]
    panels.append(
        light_history(
            "Реле ТП",
            0,
            y,
            24,
            12,
            heat_relays,
            description=HEAT_RELAY_HISTORY_DESC,
        )
    )

    return dashboard(
        "Cottage — Climate",
        "cottage-climate",
        panels,
        ["cottage", "climate", "temperature"],
    )


def _light_hours_sql(rooms: list[tuple[str, str]]) -> str:
    """Hours ON per room over the panel range (state at range start is seeded)."""
    cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in rooms)
    gas = ", ".join(f"'{ga}'" for _name, ga in rooms)
    return f"""
WITH seeded AS (
  SELECT $__timeFrom()::timestamptz AS ts, e.ga, e.value
  FROM (
    SELECT DISTINCT ON (ga) ga, value
    FROM events
    WHERE house_id = 'house' AND ga IN ({gas})
      AND ts < $__timeFrom()::timestamptz
    ORDER BY ga, ts DESC
  ) e
  UNION ALL
  SELECT e.ts, e.ga, e.value
  FROM events e
  WHERE e.house_id = 'house' AND e.ga IN ({gas}) AND $__timeFilter(e.ts)
),
d AS (
  SELECT s.ga, s.ts,
         CASE WHEN lower(s.value #>> '{{}}') IN ('true','t','1') THEN 1 ELSE 0 END AS on,
         lead(s.ts) OVER (PARTITION BY s.ga ORDER BY s.ts) AS next_ts
  FROM seeded s
)
SELECT
  CASE d.ga {cases} END AS room,
  round((sum(EXTRACT(EPOCH FROM (coalesce(d.next_ts, least(now(), $__timeTo()::timestamptz)) - d.ts)))
         FILTER (WHERE d.on = 1))::numeric / 3600.0, 2) AS hours
FROM d
GROUP BY d.ga
HAVING sum(EXTRACT(EPOCH FROM (coalesce(d.next_ts, least(now(), $__timeTo()::timestamptz)) - d.ts)))
       FILTER (WHERE d.on = 1) > 0
ORDER BY hours DESC
""".strip()


def lights():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Сейчас", y))
    y += 1
    panels.append(light_tiles("1 этаж", 0, y, 24, 10, LIGHTS_1F, cols=5))
    y += 10
    panels.append(light_tiles("2 этаж", 0, y, 16, 10, LIGHTS_2F, cols=4))
    panels.append(light_tiles("Улица", 16, y, 8, 10, LIGHTS_OUT, cols=3))
    y += 10
    panels.append(row("История", y))
    y += 1
    panels.append(light_history("1 этаж", 0, y, 24, 9, LIGHTS_1F))
    y += 9
    panels.append(light_history("2 этаж", 0, y, 16, 9, LIGHTS_2F))
    panels.append(light_history("Улица", 16, y, 8, 9, LIGHTS_OUT))
    y += 9

    panels.append(row("Сколько горело", y))
    y += 1
    panels.append(
        table(
            "Часы горения по комнатам",
            0,
            y,
            24,
            10,
            _light_hours_sql(LIGHTS_1F + LIGHTS_2F + LIGHTS_OUT),
            description=(
                "Суммарное время в состоянии ON за выбранный период. "
                "Считается по событиям 1/2/*, состояние на начало периода учитывается. "
                "Шкала: зелёный до 2 ч, жёлтый до 4, оранжевый до 6, красный больше."
            ),
            field_config={
                "defaults": {},
                "overrides": [
                    {
                        "matcher": {"id": "byName", "options": "hours"},
                        "properties": [
                            {"id": "unit", "value": "h"},
                            {"id": "decimals", "value": 1},
                            {"id": "min", "value": 0},
                            {"id": "max", "value": 8},
                            {
                                "id": "custom.cellOptions",
                                "value": {"type": "gauge", "mode": "gradient"},
                            },
                            {
                                "id": "thresholds",
                                "value": {
                                    "mode": "absolute",
                                    "steps": [
                                        {"color": "semi-dark-green", "value": None},
                                        {"color": "semi-dark-yellow", "value": 2},
                                        {"color": "orange", "value": 4},
                                        {"color": "semi-dark-red", "value": 6},
                                    ],
                                },
                            },
                        ],
                    }
                ],
            },
        )
    )
    return dashboard(
        "Cottage — Lights",
        "cottage-lights",
        panels,
        ["cottage", "lights"],
    )


def batteries():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Заряд батареек Zigbee", y))
    y += 1

    bat_thresholds = {
        "mode": "absolute",
        "steps": [
            {"color": "dark-red", "value": None},
            {"color": "dark-red", "value": 0},
            {"color": "dark-yellow", "value": 20},
            {"color": "dark-green", "value": 50},
        ],
    }

    # One colored table
    panels.append(
        table(
            "Батарейки",
            0,
            y,
            14,
            14,
            f"""
SELECT
  CASE
    WHEN {CS_NUM} < 20 THEN '🔴'
    WHEN {CS_NUM} < 50 THEN '🟡'
    ELSE '🟢'
  END AS lvl,
  CASE
    WHEN o.ga = '33/1/3' THEN 'Серверная'
    WHEN o.ga = '33/1/6' THEN 'Спальня 1эт'
    WHEN o.ga = '33/1/9' THEN 'Гостиная'
    WHEN o.ga = '33/1/12' THEN 'Ванная 1эт'
    WHEN o.ga = '33/1/15' THEN 'Кухня'
    WHEN o.ga = '33/1/18' THEN 'Кабинет'
    WHEN o.ga = '33/1/21' THEN 'Тим'
    WHEN o.ga = '33/1/24' THEN 'Настя'
    WHEN o.ga = '33/1/27' THEN 'Холл 2эт'
    WHEN o.ga = '33/1/30' THEN 'Холл 1эт'
    WHEN o.ga = '33/1/33' THEN 'Ванная 2эт'
    WHEN o.ga = '33/1/36' THEN 'Гостевая'
    WHEN o.ga = '32/7/15' THEN 'PIR sensor 1'
    ELSE replace(replace(o.name, 'zb_sensor_', ''), '_battery', '')
  END AS sensor,
  round({CS_NUM}::numeric, 0) AS battery_pct,
  cs.ts AS updated,
  o.ga
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.tags LIKE '%battery%'
ORDER BY battery_pct ASC, sensor
""".strip(),
            description=(
                "🟢 ≥50% · 🟡 20–49% · 🔴 <20%. "
                "Zigbee датчики температуры/влажности + PIR."
            ),
            field_config={
                "defaults": {},
                "overrides": [
                    {
                        "matcher": {"id": "byName", "options": "battery_pct"},
                        "properties": [
                            {"id": "unit", "value": "percent"},
                            {"id": "decimals", "value": 0},
                            {"id": "thresholds", "value": bat_thresholds},
                            {
                                "id": "custom.cellOptions",
                                "value": {"type": "color-background", "mode": "basic"},
                            },
                        ],
                    }
                ],
            },
        )
    )

    # Gauges for worst / all — compact stats on the right sorted by SQL still show as individual
    # Show critical (<50) as stats
    panels.append(
        table(
            "Нужна замена / контроль (<50%)",
            14,
            y,
            10,
            7,
            f"""
SELECT
  CASE
    WHEN {CS_NUM} < 20 THEN '🔴'
    ELSE '🟡'
  END AS lvl,
  CASE
    WHEN o.ga = '33/1/3' THEN 'Серверная'
    WHEN o.ga = '33/1/6' THEN 'Спальня 1эт'
    WHEN o.ga = '33/1/9' THEN 'Гостиная'
    WHEN o.ga = '33/1/12' THEN 'Ванная 1эт'
    WHEN o.ga = '33/1/15' THEN 'Кухня'
    WHEN o.ga = '33/1/18' THEN 'Кабинет'
    WHEN o.ga = '33/1/21' THEN 'Тим'
    WHEN o.ga = '33/1/24' THEN 'Настя'
    WHEN o.ga = '33/1/27' THEN 'Холл 2эт'
    WHEN o.ga = '33/1/30' THEN 'Холл 1эт'
    WHEN o.ga = '33/1/33' THEN 'Ванная 2эт'
    WHEN o.ga = '33/1/36' THEN 'Гостевая'
    WHEN o.ga = '32/7/15' THEN 'PIR sensor 1'
    ELSE o.name
  END AS sensor,
  round({CS_NUM}::numeric, 0) AS battery_pct
FROM objects o
JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.tags LIKE '%battery%'
  AND {CS_NUM} < 50
ORDER BY battery_pct ASC
""".strip(),
            description="Сенсоры с зарядом ниже 50%.",
            field_config={
                "defaults": {},
                "overrides": [
                    {
                        "matcher": {"id": "byName", "options": "battery_pct"},
                        "properties": [
                            {"id": "unit", "value": "percent"},
                            {"id": "thresholds", "value": bat_thresholds},
                            {
                                "id": "custom.cellOptions",
                                "value": {"type": "color-background", "mode": "basic"},
                            },
                        ],
                    }
                ],
            },
        )
    )
    y += 14
    panels.append(
        timeseries(
            "Заряд во времени",
            0,
            y,
            24,
            9,
            _wide_avg_sql(BATTERIES),
            unit="percent",
            description="Все Zigbee battery 33/1/* (обновляется редко).",
        )
    )

    return dashboard(
        "Cottage — Batteries",
        "cottage-batteries",
        panels,
        ["cottage", "batteries"],
        refresh="1m",
    )


LOAD_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "semi-dark-green", "value": None},
        {"color": "semi-dark-yellow", "value": 1.0},
        {"color": "orange", "value": 1.5},
        {"color": "semi-dark-red", "value": 2.0},
    ],
}


def _load_latest_sql(ga: str) -> str:
    return f"""
SELECT e.ts AS time, {NUM} AS value
FROM events e
WHERE e.house_id = 'house' AND e.ga = '{ga}'
ORDER BY e.ts DESC
LIMIT 1
""".strip()


def _load_num_overrides(colnames: list[str]) -> list[dict]:
    """Color numeric table cells by the same loadavg thresholds."""
    return [
        {
            "matcher": {"id": "byName", "options": name},
            "properties": [
                {"id": "decimals", "value": 3},
                {"id": "thresholds", "value": LOAD_THRESHOLDS},
                {
                    "id": "custom.cellOptions",
                    "value": {"type": "color-background", "mode": "basic"},
                },
                {"id": "color", "value": {"mode": "thresholds"}},
            ],
        }
        for name in colnames
    ]


def lm_load():
    """LogicMachine CPU loadavg from GA 34/1/6..8."""
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Сейчас (loadavg LM)", y))
    y += 1

    # Все три — одинаковые gauge: раньше load15 был gauge, а 1/5 текстом (разнобой).
    for i, (title, ga, desc) in enumerate(
        [
            ("load1", "34/1/6", "Средняя загрузка за 1 мин (GA 34/1/6)."),
            ("load5", "34/1/7", "Средняя загрузка за 5 мин (GA 34/1/7)."),
            ("load15", "34/1/8", "Средняя загрузка за 15 мин (GA 34/1/8). Алерт при >2.0."),
        ]
    ):
        panels.append(
            gauge(
                title,
                i * 4,
                y,
                4,
                4,
                _load_latest_sql(ga),
                decimals=2,
                min_value=0,
                max_value=3,
                thresholds=LOAD_THRESHOLDS,
                description=desc,
            )
        )

    panels.append(
        table(
            "Порог алерта",
            12,
            y,
            12,
            4,
            """
SELECT
  'load15 > 2.0 for 10m' AS rule,
  'warning' AS severity,
  'Telegram · team=cottage' AS notify
""".strip(),
            description="Grafana alert: cottage-lm-load15-high → cottage-telegram.",
        )
    )
    y += 4

    panels.append(row("История", y))
    y += 1
    ts = timeseries(
        "Loadavg LM (1 / 5 / 15 мин)",
        0,
        y,
        24,
        10,
        f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) FILTER (WHERE e.ga = '34/1/6') AS "load1",
  avg({NUM}) FILTER (WHERE e.ga = '34/1/7') AS "load5",
  avg({NUM}) FILTER (WHERE e.ga = '34/1/8') AS "load15"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ('34/1/6','34/1/7','34/1/8')
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
        description=(
            "Зелёный <1.0 · жёлтый 1.0–1.5 · оранжевый 1.5–2.0 · красный >2.0. "
            "Линия 2.0 — порог алерта load15. Цифры сверху — цвет фона по тем же порогам."
        ),
    )
    ts["fieldConfig"]["defaults"]["thresholds"] = LOAD_THRESHOLDS
    ts["fieldConfig"]["defaults"]["color"] = {"mode": "palette-classic"}
    ts["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "line+area"}
    panels.append(ts)
    y += 10

    panels.append(row("По дням (MSK)", y))
    y += 1
    panels.append(
        table(
            "Суточные avg / p50 / p95 / max",
            0,
            y,
            24,
            10,
            f"""
WITH e AS (
  SELECT
    e.ga,
    (e.ts AT TIME ZONE 'Europe/Moscow')::date AS day,
    {NUM} AS v
  FROM events e
  WHERE e.house_id = 'house'
    AND e.ga IN ('34/1/6','34/1/7','34/1/8')
    AND e.ts > now() - interval '14 days'
)
SELECT
  day,
  CASE ga
    WHEN '34/1/6' THEN 'load1'
    WHEN '34/1/7' THEN 'load5'
    WHEN '34/1/8' THEN 'load15'
  END AS metric,
  count(*) AS n,
  round(avg(v)::numeric, 3) AS avg,
  round(percentile_cont(0.5) WITHIN GROUP (ORDER BY v)::numeric, 3) AS p50,
  round(percentile_cont(0.95) WITHIN GROUP (ORDER BY v)::numeric, 3) AS p95,
  round(max(v)::numeric, 3) AS max
FROM e
WHERE v IS NOT NULL
GROUP BY day, ga
ORDER BY day DESC, metric
""".strip(),
            description=(
                "Ячейки avg/p50/p95/max окрашены: "
                "зелёный <1 · жёлтый ≥1 · оранжевый ≥1.5 · красный ≥2."
            ),
            field_config={
                "defaults": {},
                "overrides": _load_num_overrides(["avg", "p50", "p95", "max"]),
            },
        )
    )

    return dashboard(
        "Cottage — LM Load",
        "cottage-lm-load",
        panels,
        ["cottage", "load", "logicmachine"],
        refresh="1m",
    )


# −1 нет данных — красный. Живая шкала: <60 зелёный, 60–75 жёлтый, 75–80 оранжевый, >80 красный.
# Защита GPU по firmware по-прежнему 84 °C.
AI_TEMP_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "red", "value": None},
        {"color": "green", "value": 0},
        {"color": "yellow", "value": 60},
        {"color": "orange", "value": 75},
        {"color": "red", "value": 80.1},
    ],
}

# RPM/PWM: 0 и простой — зелёный; −1 (нет данных) и верх шкалы — красный.
# Grafana красит «от порога и выше». 5000 RPM / PWM 255 — уже потолок, красный раньше.
AI_RPM_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "red", "value": None},
        {"color": "green", "value": 0},
        {"color": "yellow", "value": 2000},
        {"color": "orange", "value": 2700},
        {"color": "red", "value": 3500},
    ],
}

# PWM на дашборде в % от 255. 0–100 PWM ≈ 0–39%; 180 PWM ≈ 71%.
AI_PWM_PCT_EXPR = f"CASE WHEN {NUM} < 0 THEN -1 ELSE {NUM} / 255.0 * 100 END"
AI_PWM_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "red", "value": None},
        {"color": "green", "value": 0},
        {"color": "yellow", "value": 40},
        {"color": "orange", "value": 55},
        {"color": "red", "value": 70},
    ],
}

AI_MISSING_NUM_MAPPINGS = [
    {
        "type": "value",
        "options": {"-1": {"text": "—", "index": 0}},
    }
]


# Живые измерения. Снимок KNX после включения дома обновляет current_state,
# но не пишет новых events, пока GPU-хост сам не публикует MQTT.
AI_SRV_FRESH = "3 minutes"
AI_SRV_HEARTBEAT_GAS = ("35/1/2", "35/1/3", "35/1/4", "35/1/8", "35/1/10")

# Zigbee-розетка AI-SRV_Switcher. Не путать мощность розетки 35/1/20 с GPU 35/1/10.
AI_SRV_PLUG_STATUS_GA = "32/6/6"
AI_SRV_PLUG_METRICS = (
    ("Мощность розетки", "35/1/20", "watt", 0),
    ("Ток розетки", "35/1/21", "amp", 2),
    ("Напряжение розетки", "35/1/22", "volt", 1),
    ("Энергия розетки", "35/1/23", "suffix:kWh", 2),
)

# GA 35/1/9 = used GiB; отдельного free нет. Total из спеки / live max ≈ 63.1.
AI_VRAM_TOTAL_GIB = 64.0
# Мало свободно → красный; много → зелёный.
AI_VRAM_FREE_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "red", "value": None},
        {"color": "red", "value": 0},
        {"color": "orange", "value": 4},
        {"color": "yellow", "value": 8},
        {"color": "green", "value": 16},
    ],
}


def _ai_srv_heartbeat_sql() -> str:
    gas = ", ".join(f"'{ga}'" for ga in AI_SRV_HEARTBEAT_GAS)
    return f"""(
  SELECT max(e.ts) FROM events e
  WHERE e.house_id = 'house' AND e.ga IN ({gas})
)"""


def _ai_srv_online_sql() -> str:
    return f"""
SELECT now() AS time,
  CASE
    WHEN {_ai_srv_heartbeat_sql()} > now() - interval '{AI_SRV_FRESH}'
    THEN 1 ELSE 0
  END AS value
""".strip()


def _ai_srv_latest_num_sql(ga: str, expr: str | None = None) -> str:
    value_expr = expr or NUM
    return f"""
SELECT now() AS time,
  CASE
    WHEN {_ai_srv_heartbeat_sql()} > now() - interval '{AI_SRV_FRESH}'
    THEN (
      SELECT {value_expr}
      FROM events e
      WHERE e.house_id = 'house' AND e.ga = '{ga}'
      ORDER BY e.ts DESC
      LIMIT 1
    )
    ELSE NULL
  END AS value
""".strip()


def _ai_srv_vram_free_sql() -> str:
    """Free VRAM GiB = total − used (35/1/9). Offline / −1 → NULL."""
    return f"""
SELECT now() AS time,
  CASE
    WHEN {_ai_srv_heartbeat_sql()} > now() - interval '{AI_SRV_FRESH}'
    THEN (
      SELECT CASE
        WHEN {NUM} < 0 THEN NULL
        ELSE round(({AI_VRAM_TOTAL_GIB} - {NUM})::numeric, 2)
      END
      FROM events e
      WHERE e.house_id = 'house' AND e.ga = '35/1/9'
      ORDER BY e.ts DESC
      LIMIT 1
    )
    ELSE NULL
  END AS value
""".strip()


def _ai_srv_text_sql(ga: str, empty_label: str = "нет данных") -> str:
    return f"""
SELECT CASE
  WHEN hb.ts IS NULL OR hb.ts <= now() - interval '{AI_SRV_FRESH}' THEN 'offline'
  WHEN cur.value IS NULL OR lower(cur.value) IN ('none', 'unknown', '') THEN '{empty_label}'
  ELSE cur.value
END AS value
FROM (SELECT {_ai_srv_heartbeat_sql()} AS ts) hb
LEFT JOIN LATERAL (
  SELECT e.value #>> '{{}}' AS value
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '{ga}'
  ORDER BY e.ts DESC
  LIMIT 1
) cur ON true
""".strip()


def _load_latest_bool_sql(ga: str) -> str:
    return f"""
SELECT e.ts AS time, {BOOL01} AS value
FROM events e
WHERE e.house_id = 'house' AND e.ga = '{ga}'
ORDER BY e.ts DESC
LIMIT 1
""".strip()


def _load_latest_text_sql(ga: str) -> str:
    return (
        "SELECT e.ts AS time, e.value #>> '{}' AS value\n"
        "FROM events e\n"
        f"WHERE e.house_id = 'house' AND e.ga = '{ga}'\n"
        "ORDER BY e.ts DESC LIMIT 1"
    )


def _cs_latest_text_sql(ga: str) -> str:
    return f"""
SELECT cs.ts AS time, cs.value #>> '{{}}' AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'
""".strip()


def _cs_latest_num_sql(ga: str) -> str:
    return f"""
SELECT now() AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'
""".strip()


def _cs_text_value_sql(ga: str, empty_label: str = "—") -> str:
    """Одна колонка value, без time: иначе Grafana stat пишет No data на строках."""
    return f"""
SELECT CASE
  WHEN cs.value IS NULL THEN '{empty_label}'
  WHEN lower(cs.value #>> '{{}}') IN ('none', 'unknown', '') THEN '{empty_label}'
  ELSE cs.value #>> '{{}}'
END AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'
""".strip()


def _cs_accident_time_sql() -> str:
    return f"""
SELECT CASE
  WHEN cs.value IS NULL THEN '—'
  WHEN lower(cs.value #>> '{{}}') IN ('none', 'unknown', '') THEN '—'
  ELSE to_char(
    (cs.value #>> '{{}}')::timestamptz AT TIME ZONE 'Europe/Moscow',
    'DD.MM.YYYY HH24:MI'
  )
END AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '35/1/19'
""".strip()


def _load_latest_pwm_pct_sql() -> str:
    return f"""
SELECT e.ts AS time, round(({AI_PWM_PCT_EXPR})::numeric, 0) AS value
FROM events e
WHERE e.house_id = 'house' AND e.ga = '35/1/4'
ORDER BY e.ts DESC
LIMIT 1
""".strip()


def _ai_events_ts_sql(series: list[tuple[str, str]], *, expr_by_ga: dict | None = None) -> str:
    """Wide history with hold: seed last value at range start/end.

    VRAM (and other skip-unchanged GAs) can have no points inside a short window;
    without boundary seeds Grafana drops the series entirely. Same idea as lights
    state-timeline last_before, plus last_at_end so the line reaches \"now\".
    """
    expr_by_ga = expr_by_ga or {}
    avgs = ",\n  ".join(
        f'avg({expr_by_ga.get(ga, NUM)}) FILTER (WHERE e.ga = \'{ga}\') AS "{alias}"'
        for ga, alias in series
    )
    gas = ",".join(f"'{ga}'" for ga, _ in series)
    return f"""
WITH bounds AS (
  SELECT $__timeFrom()::timestamptz AS t0, $__timeTo()::timestamptz AS t1
),
src AS (
  SELECT e.ts, e.ga, e.value
  FROM events e
  WHERE e.house_id = 'house' AND e.ga IN ({gas})
  UNION ALL
  SELECT cs.ts, replace(cs.ga, '-', '/') AS ga, cs.value
  FROM current_state cs
  WHERE cs.house_id = 'house' AND replace(cs.ga, '-', '/') IN ({gas})
),
last_before AS (
  SELECT DISTINCT ON (s.ga)
    b.t0 AS ts,
    s.ga,
    s.value
  FROM src s
  CROSS JOIN bounds b
  WHERE s.ts < b.t0
  ORDER BY s.ga, s.ts DESC
),
cs_hold AS (
  SELECT b.t0 AS ts, replace(cs.ga, '-', '/') AS ga, cs.value
  FROM current_state cs
  CROSS JOIN bounds b
  WHERE cs.house_id = 'house'
    AND replace(cs.ga, '-', '/') IN ({gas})
    AND NOT EXISTS (
      SELECT 1 FROM last_before lb WHERE lb.ga = replace(cs.ga, '-', '/')
    )
),
in_range AS (
  SELECT s.ts, s.ga, s.value
  FROM src s
  CROSS JOIN bounds b
  WHERE s.ts >= b.t0 AND s.ts <= b.t1
),
last_at_end AS (
  SELECT DISTINCT ON (s.ga)
    b.t1 AS ts,
    s.ga,
    s.value
  FROM src s
  CROSS JOIN bounds b
  WHERE s.ts <= b.t1
  ORDER BY s.ga, s.ts DESC
)
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  {avgs}
FROM (
  SELECT ts, ga, value FROM last_before
  UNION ALL
  SELECT ts, ga, value FROM cs_hold
  UNION ALL
  SELECT ts, ga, value FROM in_range
  UNION ALL
  SELECT ts, ga, value FROM last_at_end
) e
GROUP BY 1 ORDER BY 1
""".strip()


def ai_srv():
    """GPU host AI-SRV metrics from GA 35/1/1..19 plus plug 32/6/6 and 35/1/20–23."""
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Сейчас", y))
    y += 1

    panels.append(
        on_off_stat(
            "Online",
            0,
            y,
            4,
            4,
            _ai_srv_online_sql(),
            description=(
                "ON только если за 3 минуты были измерения хоста "
                "(температура, RPM, PWM, GPU, мощность). "
                "Последнее «online» в KNX после включения дома не считается."
            ),
        )
    )
    temp_stat = stat(
        "Температура",
        4,
        y,
        4,
        4,
        _ai_srv_latest_num_sql("35/1/2"),
        unit="celsius",
        decimals=1,
        color_mode="background",
        no_value="offline",
        description=(
            "GA 35/1/2. −1 = нет данных. "
            "Зелёный <60 · жёлтый 60–75 · оранжевый 75–80 · красный >80. "
            "Защита GPU 84 °C."
        ),
    )
    temp_stat["fieldConfig"]["defaults"]["thresholds"] = AI_TEMP_THRESHOLDS
    panels.append(temp_stat)
    rpm_stat = stat(
        "RPM",
        8,
        y,
        4,
        4,
        _ai_srv_latest_num_sql("35/1/3"),
        decimals=0,
        color_mode="background",
        no_value="offline",
        description=(
            "GA 35/1/3. 0 = вентилятор стоит. −1 = нет данных. "
            "Красный <0 (−1 нет данных) или ≥3500 · зелёный 0–2000 · жёлтый 2000–2700 · оранжевый 2700–3500."
        ),
    )
    rpm_stat["fieldConfig"]["defaults"]["thresholds"] = AI_RPM_THRESHOLDS
    panels.append(rpm_stat)
    pwm_stat = stat(
        "PWM",
        12,
        y,
        4,
        4,
        _ai_srv_latest_num_sql("35/1/4", f"round(({AI_PWM_PCT_EXPR})::numeric, 0)"),
        unit="percent",
        decimals=0,
        color_mode="background",
        no_value="offline",
        description=(
            "GA 35/1/4. Доля команды 0…255. −1 = нет данных. "
            "Зелёный 0–40% · жёлтый 40–55% · оранжевый 55–70% · красный ≥70% (≈ PWM 180)."
        ),
    )
    pwm_stat["fieldConfig"]["defaults"]["thresholds"] = AI_PWM_THRESHOLDS
    panels.append(pwm_stat)
    panels.append(
        stat(
            "Serial",
            16,
            y,
            4,
            4,
            _ai_srv_text_sql("35/1/5"),
            decimals=0,
            graph_mode="none",
            text_mode="value",
            color_mode="background",
            no_value="нет данных",
            reduce_fields="/^value$/",
            mappings=[
                {
                    "type": "value",
                    "options": {
                        "connected": {"text": "connected", "color": "green", "index": 0},
                        "error": {"text": "error", "color": "red", "index": 1},
                        "offline": {"text": "offline", "color": "red", "index": 2},
                        "нет данных": {"text": "нет данных", "color": "text", "index": 3},
                    },
                }
            ],
            description=(
                "GA 35/1/5 serial_state. Без свежих измерений хоста — offline, "
                "даже если в KNX осталось connected."
            ),
        )
    )
    panels.append(
        stat(
            "Защита",
            20,
            y,
            4,
            4,
            _ai_srv_text_sql("35/1/6"),
            decimals=0,
            graph_mode="none",
            text_mode="value",
            color_mode="background",
            no_value="нет данных",
            reduce_fields="/^value$/",
            mappings=[
                {
                    "type": "value",
                    "options": {
                        "monitoring": {"text": "monitoring", "color": "green", "index": 0},
                        "sensor_unavailable": {
                            "text": "sensor_unavailable",
                            "color": "orange",
                            "index": 1,
                        },
                        "alarm": {"text": "alarm", "color": "red", "index": 2},
                        "offline": {"text": "offline", "color": "red", "index": 3},
                        "нет данных": {"text": "нет данных", "color": "text", "index": 4},
                    },
                }
            ],
            description="GA 35/1/6 protection_state. Без свежих измерений хоста — offline.",
        )
    )
    y += 4

    used_stat = stat(
        "VRAM занято",
        0,
        y,
        6,
        4,
        _ai_srv_latest_num_sql("35/1/9"),
        unit="suffix:GiB",
        decimals=2,
        color_mode="background",
        no_value="offline",
        description=f"GA 35/1/9 used. Всего на карте {AI_VRAM_TOTAL_GIB:g} GiB.",
    )
    panels.append(used_stat)
    free_stat = stat(
        "VRAM свободно",
        6,
        y,
        6,
        4,
        _ai_srv_vram_free_sql(),
        unit="suffix:GiB",
        decimals=2,
        color_mode="background",
        no_value="offline",
        description=(
            f"Свободно = {AI_VRAM_TOTAL_GIB:g} − занято (35/1/9). "
            "Отдельного GA free нет. Зелёный ≥16 · жёлтый ≥8 · оранжевый ≥4 · красный <4."
        ),
    )
    free_stat["fieldConfig"]["defaults"]["thresholds"] = AI_VRAM_FREE_THRESHOLDS
    panels.append(free_stat)
    y += 4

    panels.append(row("История", y))
    y += 1
    ts_cool = timeseries(
        "Температура / RPM / PWM",
        0,
        y,
        24,
        10,
        _ai_events_ts_sql(
            [
                ("35/1/2", "Температура"),
                ("35/1/3", "RPM"),
                ("35/1/4", "PWM %"),
            ],
            expr_by_ga={"35/1/4": AI_PWM_PCT_EXPR},
        ),
        description=(
            "−1 не скрываем: это дыра в данных. "
            "Температура: <60 зелёный, 60–75 жёлтый, 75–80 оранжевый, >80 красный. "
            "Защита GPU 84 °C — без Telegram-алерта в этой волне."
        ),
        span_nulls_ms=SPAN_NULLS_AI_SRV_MS,
    )
    ts_cool["fieldConfig"]["overrides"] = [
        {
            "matcher": {"id": "byName", "options": "Температура"},
            "properties": [
                {"id": "unit", "value": "celsius"},
                {"id": "thresholds", "value": AI_TEMP_THRESHOLDS},
                {"id": "color", "value": {"mode": "thresholds"}},
                {"id": "custom.thresholdsStyle", "value": {"mode": "line+area"}},
            ],
        },
        {
            "matcher": {"id": "byName", "options": "RPM"},
            "properties": [
                {"id": "custom.axisPlacement", "value": "right"},
                {"id": "thresholds", "value": AI_RPM_THRESHOLDS},
                {"id": "color", "value": {"mode": "thresholds"}},
                {"id": "custom.thresholdsStyle", "value": {"mode": "line+area"}},
            ],
        },
        {
            "matcher": {"id": "byName", "options": "PWM %"},
            "properties": [
                {"id": "unit", "value": "percent"},
                {"id": "custom.axisPlacement", "value": "right"},
                {"id": "thresholds", "value": AI_PWM_THRESHOLDS},
                {"id": "color", "value": {"mode": "thresholds"}},
                {"id": "custom.thresholdsStyle", "value": {"mode": "line+area"}},
            ],
        },
    ]
    panels.append(ts_cool)
    y += 10

    ts_gpu = timeseries(
        "GPU % / VRAM / мощность",
        0,
        y,
        24,
        8,
        _ai_events_ts_sql(
            [
                ("35/1/8", "GPU %"),
                ("35/1/9", "VRAM GiB"),
                ("35/1/10", "Мощность"),
            ]
        ),
        description=(
            "GA 35/1/8…10. −1 = просадка / offline. 0% GPU = idle. "
            "VRAM шлётся редко (skip-unchanged): держим последнее значение "
            "на границах окна + spanNulls 24 ч, иначе серия пропадает."
        ),
        span_nulls_ms=SPAN_NULLS_AI_SRV_MS,
    )
    ts_gpu["fieldConfig"]["overrides"] = [
        {
            "matcher": {"id": "byName", "options": "GPU %"},
            "properties": [{"id": "unit", "value": "percent"}],
        },
        {
            "matcher": {"id": "byName", "options": "VRAM GiB"},
            "properties": [{"id": "unit", "value": "suffix:GiB"}],
        },
        {
            "matcher": {"id": "byName", "options": "Мощность"},
            "properties": [
                {"id": "unit", "value": "watt"},
                {"id": "custom.axisPlacement", "value": "right"},
            ],
        },
    ]
    panels.append(ts_gpu)
    y += 8

    ts_host = timeseries(
        "CPU / RAM / диск",
        0,
        y,
        24,
        8,
        _ai_events_ts_sql(
            [
                ("35/1/11", "CPU %"),
                ("35/1/12", "RAM GiB"),
                ("35/1/13", "Диск %"),
            ]
        ),
        description="GA 35/1/11…13. −1 = просадка / offline.",
        span_nulls_ms=SPAN_NULLS_AI_SRV_MS,
    )
    ts_host["fieldConfig"]["overrides"] = [
        {
            "matcher": {"id": "byName", "options": "CPU %"},
            "properties": [{"id": "unit", "value": "percent"}],
        },
        {
            "matcher": {"id": "byName", "options": "RAM GiB"},
            "properties": [
                {"id": "unit", "value": "suffix:GiB"},
                {"id": "custom.axisPlacement", "value": "right"},
            ],
        },
        {
            "matcher": {"id": "byName", "options": "Диск %"},
            "properties": [{"id": "unit", "value": "percent"}],
        },
    ]
    panels.append(ts_host)
    y += 8

    panels.append(row("Розетка AI-SRV_Switcher", y))
    y += 1
    panels.append(
        on_off_stat(
            "Розетка",
            0,
            y,
            4,
            4,
            f"""
SELECT now() AS time, {CS_BOOL} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{AI_SRV_PLUG_STATUS_GA}'
""".strip(),
            description=(
                "GA 32/6/6 — status Zigbee-розетки AI-SRV_Switcher. "
                "Пишем в control 32/6/5, здесь только факт вкл/выкл."
            ),
        )
    )
    for i, (title, ga, unit, decimals) in enumerate(AI_SRV_PLUG_METRICS):
        panels.append(
            stat(
                title,
                4 + i * 5,
                y,
                5,
                4,
                _cs_latest_num_sql(ga),
                unit=unit,
                decimals=decimals,
                description=(
                    f"GA {ga} — розетка AI-SRV_Switcher. "
                    "Не путать с мощностью GPU 35/1/10."
                ),
            )
        )
    y += 4
    # Мощность/ток/напряжение и энергия — разные масштабы (Вт vs кВт·ч vs В),
    # на одной оси энергия и ток были нечитаемы. Два графика + столбики по дням.
    ts_plug_power = timeseries(
        "Розетка: мощность / ток / напряжение",
        0,
        y,
        12,
        8,
        _ai_events_ts_sql(
            [
                ("35/1/20", "Мощность"),
                ("35/1/21", "Ток"),
                ("35/1/22", "Напряжение"),
            ]
        ),
        description=(
            "GA 35/1/20–22 розетки AI-SRV_Switcher (Вт / А / В). "
            "Не путать с мощностью GPU 35/1/10."
        ),
        span_nulls_ms=SPAN_NULLS_AI_SRV_MS,
    )
    ts_plug_power["fieldConfig"]["overrides"] = [
        {
            "matcher": {"id": "byName", "options": "Мощность"},
            "properties": [{"id": "unit", "value": "watt"}],
        },
        {
            "matcher": {"id": "byName", "options": "Ток"},
            "properties": [
                {"id": "unit", "value": "amp"},
                {"id": "custom.axisPlacement", "value": "right"},
            ],
        },
        {
            "matcher": {"id": "byName", "options": "Напряжение"},
            "properties": [
                {"id": "unit", "value": "volt"},
                {"id": "custom.axisPlacement", "value": "right"},
            ],
        },
    ]
    panels.append(ts_plug_power)
    panels.append(
        timeseries(
            "Розетка: энергия, кВт·ч",
            12,
            y,
            12,
            8,
            _ai_events_ts_sql([("35/1/23", "Энергия")]),
            unit="suffix:kWh",
            description="GA 35/1/23 — накопленная энергия розетки AI-SRV_Switcher.",
            span_nulls_ms=SPAN_NULLS_AI_SRV_MS,
        )
    )
    y += 8
    panels.append(
        bars(
            "Энергия розетки по дням",
            0,
            y,
            24,
            8,
            f"""
WITH s AS (
  SELECT e.ts,
         {NUM} AS val,
         lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
         lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ga = '35/1/23'
    AND $__timeFilter(e.ts)
)
SELECT (date_trunc('day', s.ts AT TIME ZONE 'Europe/Moscow') AT TIME ZONE 'Europe/Moscow') AS time,
       sum(s.val - s.prev_v) AS "кВт·ч"
FROM s
WHERE s.prev_v IS NOT NULL
  AND s.ts - s.prev_ts <= interval '2 hours'
GROUP BY 1 ORDER BY 1
""".strip(),
            unit="suffix:kWh",
            description="Суточная энергия розетки AI-SRV (дельта 35/1/23), сутки по МСК.",
            time_from="30d",
        )
    )
    y += 8

    panels.append(row("Авария", y))
    y += 1
    text_stat = {
        "decimals": 0,
        "graph_mode": "none",
        "text_mode": "value",
        "color_mode": "background",
        "no_value": "—",
        "reduce_fields": "/^value$/",
    }
    accident = [
        (
            "Причина",
            _cs_text_value_sql("35/1/15", "нет"),
            {**text_stat, "description": "GA 35/1/15 last_shutdown_reason.reason. none → «нет»."},
        ),
        (
            "ID",
            _cs_text_value_sql("35/1/16"),
            {**text_stat, "description": "GA 35/1/16 event_id."},
        ),
        (
            "Статус",
            _cs_text_value_sql("35/1/17"),
            {**text_stat, "description": "GA 35/1/17 last_shutdown_reason.status."},
        ),
        (
            "°C аварии",
            _cs_latest_num_sql("35/1/18"),
            {
                "unit": "celsius",
                "decimals": 1,
                "mappings": AI_MISSING_NUM_MAPPINGS,
                "description": (
                    "GA 35/1/18 — температура в момент аварии, не текущая GPU. "
                    "−1 / нет аварии → —."
                ),
            },
        ),
        (
            "Время",
            _cs_accident_time_sql(),
            {**text_stat, "description": "GA 35/1/19 timestamp_utc, Москва. none → —."},
        ),
    ]
    widths = [5, 5, 4, 4, 6]
    x = 0
    for (title, sql, extra), w in zip(accident, widths):  # noqa: B905 — Py<3.10
        kwargs = dict(extra)
        desc = kwargs.pop("description", "last_shutdown из current_state.")
        panels.append(
            stat(
                title,
                x,
                y,
                w,
                4,
                sql,
                description=desc,
                **kwargs,
            )
        )
        x += w

    return dashboard(
        "Cottage — AI-SRV",
        "cottage-ai-srv",
        panels,
        ["cottage", "gpu", "ai-srv"],
        refresh="30s",
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in [
        ("cottage_overview.json", overview),
        ("cottage_energy.json", energy),
        ("cottage_climate.json", climate),
        ("cottage_lights.json", lights),
        ("cottage_batteries.json", batteries),
        ("cottage_lm_load.json", lm_load),
        ("cottage_ai_srv.json", ai_srv),
    ]:
        path = OUT / name
        path.write_text(json.dumps(fn(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()

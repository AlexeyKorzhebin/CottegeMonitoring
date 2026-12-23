#!/usr/bin/env python3
"""Generate CottageMonitoring Grafana dashboards (JSON) for file provisioning."""

from __future__ import annotations

import json
import re
from pathlib import Path

DS = {"type": "postgres", "uid": "cottage-monitoring-pg"}
OUT = Path(__file__).resolve().parent / "dashboards"
AI_PLUG_FRESHNESS_SQL = (Path(__file__).resolve().parent / "ai_plug_freshness.sql").read_text(encoding="utf-8").strip()

NUM = "(e.value #>> '{}')::double precision"
BOOL01 = "CASE WHEN lower(e.value #>> '{}') IN ('true','t','1') THEN 1 ELSE 0 END"
CS_NUM = "(cs.value #>> '{}')::double precision"
CS_BOOL = "CASE WHEN lower(cs.value #>> '{}') IN ('true','t','1') THEN 1 ELSE 0 END"
CS_JOIN = "replace(cs.ga, '-', '/')"

# Instant lights: status 1/2/* (wall switches), not stale control 1/1/* (R-017).
LIGHTS_NOW_DESC = (
    "Жёлтая лампа = горит, тёмная = выключен; без лампы и «нет данных» = состояние неизвестно. "
    "Источник: status 1/2/* (факт с выключателя), не control 1/1/*."
)
LIGHTS_HISTORY_DESC = (
    "Строб: жёлтый = ВКЛ, тёмный = выкл. Ширина полосы = сколько горел. "
    "Наведите курсор — длительность интервала. Серый = нет достоверных показаний. "
    "События с одинаковым временем объединены; противоречивые показания отмечены серым. "
    "Если более новый снимок расходится с журналом, время переключения неизвестно: "
    "хвост до снимка серый, после снимка показано наблюдавшееся состояние."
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
    "Ширина полосы = сколько грело. Серый = нет достоверных показаний. Status 1/5/*."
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
        "title": "Экономика",
        "type": "link",
        "url": "/grafana/d/cottage-efficiency/",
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
SELECT round({CS_NUM}::numeric, 2) AS value,
  EXISTS (
    SELECT 1 FROM events e
    WHERE e.house_id = cs.house_id AND e.ga = '{METER_TOTAL_GA}'
      AND e.type IN ('knx.groupwrite', 'knx.groupresponse')
      AND e.ts >= now() - interval '1 hour' AND e.ts <= now()
      AND {NUM} = {CS_NUM}
  ) AS confirmed_fresh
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
    archive_series: list[tuple[str, str]] | None = None,
):
    """Line chart. Default fill_opacity=0 — area fills under multi-series (°C/%) are noise."""
    p = panel_common(title, "timeseries", x, y, w, h)
    p["targets"] = [sql_target("A", sql)]
    if archive_series:
        p["targets"].append(sql_target("B", _archive_avg_sql(archive_series)))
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
    if sql is not None:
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
    """Canvas image and caption fields; an unknown reading must never look OFF."""
    cols = []
    for name, ga in rooms:
        cols.append(
            f"""  MAX(CASE WHEN {CS_JOIN} = '{ga}' THEN
    CASE WHEN lower(cs.value #>> '{{}}') IN ('true','t','1') THEN '{LIGHT_ICON_ON}'
         WHEN lower(cs.value #>> '{{}}') IN ('false','f','0') THEN '{LIGHT_ICON_OFF}' END
  END) AS "{name}",
  CASE WHEN count(*) FILTER (WHERE {CS_JOIN} = '{ga}'
    AND lower(cs.value #>> '{{}}') IN ('true','t','1','false','f','0')) > 0
    THEN '{name}' ELSE '{name} · нет данных' END AS "{name} caption"
"""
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
    icon = 64
    label_h = 28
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
        caption = _canvas_rect(
            name=f"{name} label",
            left=left,
            top=top + icon,
            width=icon + gap_x,
            height=label_h,
            text=name,
            text_size=11,
        )
        caption["config"]["text"] = {"mode": "field", "field": f"{name} caption"}
        elements.append(caption)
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


def _light_state_ctes(rooms: list[tuple[str, str]], *, selected_rooms=False) -> str:
    """Index-bounded anchors; conflicting simultaneous states remain unknown."""
    room_names = _climate_ga_rooms() if selected_rooms else {}
    gas = ", ".join(f"('{ga}', '{room_names.get(ga, name)}')" for name, ga in rooms)
    room_filter = "WHERE room IN (${climate_room:sqlstring})" if selected_rooms else ""
    light_status = bool(rooms) and all(ga.startswith("1/2/") for _, ga in rooms)
    states_name = "base_states" if light_status else "states"
    sql = f"""bounds AS NOT MATERIALIZED (
  SELECT $__timeFrom()::timestamptz AS lo,
         greatest($__timeFrom()::timestamptz, least(now(), $__timeTo()::timestamptz)) AS hi
), requested AS (SELECT ga FROM (VALUES {gas}) rooms(ga, room) {room_filter}), raw AS (
  SELECT b.lo AS ts, g.ga, anchor.value, 0 AS source
  FROM requested g CROSS JOIN bounds b
  LEFT JOIN LATERAL (
    SELECT e.value FROM events e
    WHERE e.house_id = 'house' AND e.ga = g.ga AND e.ts = (
      SELECT e.ts FROM events e
      WHERE e.house_id = 'house' AND e.ga = g.ga AND e.ts < b.lo
      ORDER BY e.ts DESC LIMIT 1
    )
    OFFSET 0
  ) anchor ON true
  UNION ALL
  SELECT e.ts, e.ga, e.value, 1 AS source FROM events e CROSS JOIN bounds b
  WHERE e.house_id = 'house' AND e.ga IN (SELECT ga FROM requested)
    AND e.ts >= b.lo AND e.ts < b.hi
), decoded AS (
  SELECT ts, ga, source, max(source) OVER (PARTITION BY ts, ga) AS latest_source, CASE
    WHEN lower(value #>> '{{}}') IN ('true','t','1') THEN 1
    WHEN lower(value #>> '{{}}') IN ('false','f','0') THEN 0
  END AS state FROM raw
), {states_name} AS (
  SELECT ts, ga, CASE WHEN count(state) = count(*) AND min(state) = max(state)
                     THEN min(state) END AS state
  FROM decoded WHERE source = latest_source GROUP BY ts, ga
)"""
    # A controller snapshot is an observation, not a recovered switching event.
    # A later contradictory snapshot can invalidate the last event's tail, even
    # in a historical window; its value is never backdated. Preserve all earlier
    # event intervals. Relay history stays events-only.
    if light_status:
        sql += """, recovered_observations AS MATERIALIZED (
  SELECT g.ga, obs.ts, (SELECT prev.ts FROM events prev WHERE prev.house_id = 'house'
    AND prev.ga = g.ga AND prev.ts < obs.ts ORDER BY prev.ts DESC LIMIT 1) AS prior_ts
  FROM requested g CROSS JOIN bounds b
  CROSS JOIN LATERAL (
    SELECT e.ts FROM events e
    WHERE e.house_id = 'house' AND e.ga = g.ga AND e.ts > b.lo
      AND e.ts <= coalesce((SELECT nxt.ts FROM events nxt WHERE nxt.house_id = 'house'
        AND nxt.ga = g.ga AND nxt.ts >= b.hi ORDER BY nxt.ts LIMIT 1), b.hi)
      AND e.type = 'state_observation' AND e.raw_json ->> 'source' = 'lm_object_metadata_recovery'
    OFFSET 0
  ) obs
), event_states AS (
  SELECT s.ts, s.ga, CASE WHEN EXISTS (
    SELECT 1 FROM recovered_observations o
    WHERE o.ga = s.ga AND s.ts = greatest(b.lo, coalesce(o.prior_ts, b.lo))
  ) THEN NULL ELSE s.state END AS state
  FROM base_states s CROSS JOIN bounds b
), snapshots AS (
  SELECT g.ga, cs.ts, CASE
    WHEN lower(cs.value #>> '{}') IN ('true','t','1') THEN 1
    WHEN lower(cs.value #>> '{}') IN ('false','f','0') THEN 0
  END AS state, last.ts AS last_state_ts, last.state AS last_state
  FROM requested g CROSS JOIN bounds b
  JOIN LATERAL (
    SELECT cs.ts, cs.value FROM current_state cs
    WHERE cs.house_id = 'house' AND replace(cs.ga, '-', '/') = g.ga
    ORDER BY cs.ts DESC, cs.server_received_ts DESC LIMIT 1
  ) cs ON true
  JOIN LATERAL (
    SELECT ts, state FROM event_states s WHERE s.ga = g.ga ORDER BY ts DESC LIMIT 1
  ) last ON true
  JOIN LATERAL (
    SELECT max(e.ts) AS ts FROM events e WHERE e.house_id = 'house' AND e.ga = g.ga
      AND e.ts < greatest(cs.ts, b.hi)
  ) latest_event ON true
  WHERE cs.ts > coalesce(latest_event.ts, '-infinity'::timestamptz)
    AND coalesce(latest_event.ts, '-infinity'::timestamptz) < b.hi
), discrepancies AS (
  SELECT * FROM snapshots WHERE state IS NOT NULL AND state IS DISTINCT FROM last_state
), states AS (
  SELECT s.ts, s.ga, CASE
    WHEN d.ga IS NOT NULL AND s.ts = d.last_state_ts
      THEN CASE WHEN d.ts <= b.lo THEN d.state END
    ELSE s.state END AS state
  FROM event_states s CROSS JOIN bounds b LEFT JOIN discrepancies d ON d.ga = s.ga
  UNION ALL
  SELECT d.ts, d.ga, d.state FROM discrepancies d CROSS JOIN bounds b WHERE d.ts > b.lo AND d.ts < b.hi
)"""
    return sql


def _light_history_sql(rooms: list[tuple[str, str]], *, selected_rooms=False) -> str:
    cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in rooms)
    return f"""WITH {_light_state_ctes(rooms, selected_rooms=selected_rooms)}, timeline AS (
  SELECT ts, ga, state FROM states
  UNION ALL
  SELECT b.hi, g.ga, last.state FROM requested g CROSS JOIN bounds b
  LEFT JOIN LATERAL (SELECT state FROM states s WHERE s.ga = g.ga
                     ORDER BY ts DESC LIMIT 1) last ON true
)
SELECT ts AS time, coalesce(state, -1) AS value, CASE ga {cases} END AS metric
FROM timeline ORDER BY time, metric"""


def light_history(
    title,
    x,
    y,
    w,
    h,
    rooms: list[tuple[str, str]],
    description: str | None = None,
    selected_rooms: bool = False,
):
    """State timeline (strobe): yellow = on, dark = off, bar width = duration."""
    p = panel_common(title, "state-timeline", x, y, w, h)
    p["targets"] = [sql_target("A", _light_history_sql(rooms, selected_rooms=selected_rooms), fmt="time_series")]
    p["fieldConfig"] = {
        "defaults": {
            "decimals": 0,
            "custom": {
                "fillOpacity": 100,
                "lineWidth": 0,
                "spanNulls": True,
            },
            "color": {"mode": "fixed", "fixedColor": "#8A8F98"},
            "mappings": [
                {
                    "type": "value",
                    "options": {
                        "-1": {"text": "Нет данных", "color": "#8A8F98", "index": 2},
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


def _archive_avg_sql(series: list[tuple[str, str]]) -> str:
    """Return only existing LM archive series; raw events take precedence."""
    names = ", ".join(f"('{ga}', '{name} (архив LM, среднее)')" for name, ga in series)
    return f"""
WITH names(ga, metric) AS (VALUES {names}),
candidates AS MATERIALIZED (
  SELECT a.*, names.metric FROM lm_trend_archive_samples a JOIN names ON names.ga = a.ga
  WHERE a.house_id = 'house' AND a.aggregation = 'AVERAGE'
    AND a.bucket_start < $__timeTo() AND a.bucket_end > $__timeFrom()
),
raw_overlap AS MATERIALIZED (
  SELECT e.ga, e.ts FROM events e
  WHERE e.house_id = 'house' AND e.ga IN (SELECT ga FROM names)
    AND e.ts >= (SELECT min(bucket_start) FROM candidates)
    AND e.ts < (SELECT max(bucket_end) FROM candidates)
), samples AS (
  SELECT greatest($__timeFrom(), least($__timeTo(),
           a.bucket_start + (a.bucket_end - a.bucket_start) / 2)) AS ts,
         a.value, a.metric
  FROM candidates a
  WHERE NOT EXISTS (
      SELECT 1 FROM raw_overlap e WHERE e.ga = a.ga
        AND e.ts >= a.bucket_start AND e.ts < a.bucket_end
    )
    AND NOT EXISTS (
      SELECT 1 FROM lm_trend_archive_samples finer
      WHERE finer.house_id = a.house_id AND finer.ga = a.ga
        AND finer.aggregation = 'AVERAGE'
        AND finer.bucket_start < a.bucket_end AND finer.bucket_end > a.bucket_start
        AND (finer.resolution_seconds < a.resolution_seconds OR
             (finer.resolution_seconds = a.resolution_seconds AND
              (finer.trend_id, finer.bucket_start, finer.bucket_end) <
              (a.trend_id, a.bucket_start, a.bucket_end)))
    )
)
SELECT $__timeGroupAlias(ts, $__interval), avg(value) AS value, metric
FROM samples GROUP BY 1, metric ORDER BY 1, metric
""".strip()


def _floor_temp_history_sql(zones: list[tuple[str, str, str]]) -> str:
    """Wide timeseries: one column per floor-temp GA (1/3/*)."""
    return _wide_avg_sql([(name, floor_ga) for name, floor_ga, _relay in zones])


def heat_tiles(title, x, y, w, h, description=None, room_filter=None):
    """Glanceable floor-relay grid: orange = heating, dark = off. Status 1/5/*."""
    zone_values = ", ".join(f"('{ga}', '{name}')" for name, _, ga in HEAT_ZONES)
    zone_filter = room_filter.replace("o.ga", "z.ga") if room_filter else ""
    sql = f"""
SELECT
  now() AS time,
  CASE WHEN lower(cs.value #>> '{{}}') IN ('true','t','1') THEN 1
       WHEN lower(cs.value #>> '{{}}') IN ('false','f','0') THEN 0 ELSE -1 END AS value,
  z.name AS metric
FROM (VALUES {zone_values}) z(ga, name)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = z.ga
WHERE true{chr(10) + '  ' + zone_filter if zone_filter else ''}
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
                        "-1": {"text": "Нет данных", "color": "red", "index": 2},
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
        "text": {"titleSize": 11, "valueSize": 18},
    }
    p["description"] = description or "Оранжевая плитка = реле зоны греет. Статусы 1/5/*."
    return p


def table(title, x, y, w, h, sql, description=None, field_config=None):
    p = panel_common(title, "table", x, y, w, h)
    if sql is not None:
        p["targets"] = [sql_target("A", sql, fmt="table")]
    if description:
        p["description"] = description
    if field_config:
        p["fieldConfig"] = field_config
    return p


def supplier_meter(y):
    panel = table(
        "Передать поставщику", 0, y, 6, 4,
        f'''SELECT coalesce(value::text, 'Нет показаний') AS "Показание, кВт·ч",
       json_build_object(
           'color', CASE
               WHEN value >= 0 AND confirmed_fresh
               THEN '#73BF69' ELSE '#F2495C' END,
           'fontSize', '24px', 'fontWeight', '650'
       )::text AS style
FROM (SELECT 1) AS source LEFT JOIN ({METER_SQL}) AS reading ON true''',
        description=(
            "Накопительное показание счётчика 32/1/59. Зелёное — подтверждено событием KNX за последний час. "
            "Красное — устарело или отсутствует. Значение можно скопировать через просмотр ячейки."
        ),
        field_config={
            "defaults": {"custom": {"inspect": True, "align": "left", "styleField": "style"}},
            "overrides": [{
                "matcher": {"id": "byName", "options": "style"},
                "properties": [{"id": "custom.hidden", "value": True}],
            }],
        },
    )
    panel["options"] = {"showHeader": True, "cellHeight": "lg"}
    return panel


def row(title, y):
    return {
        "id": _next_id(),
        "type": "row",
        "title": title,
        "gridPos": {"h": 1, "w": 24, "x": 0, "y": y},
        "collapsed": False,
    }


def dashboard(title: str, uid: str, panels: list, tags: list[str], refresh="30s"):
    # Default auto-refresh 30s (instant tiles + most graphs). Batteries / LM Load use 1m.
    panel_id = 0
    for panel in panels:
        for item in (panel, *panel.get("panels", [])):
            panel_id += 1
            item["id"] = panel_id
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
        "time": {"from": "now-24h", "to": "now"},
        "annotations": {"list": []},
        "links": [
            {**link, "keepTime": False}
            if (uid in {"cottage-overview", "cottage-energy"} and link["title"] == "Electricity")
            or (uid in {"cottage-overview", "cottage-climate"} and link["title"] == "Экономика")
            else link
            for link in DASH_LINKS
            if link["title"] != "Экономика" or uid in {
                "cottage-overview", "cottage-energy", "cottage-climate", "cottage-efficiency"
            }
        ],
        "panels": panels,
    }


ENERGY_TIMEZONE = "Europe/Moscow"
ENERGY_METER_GA = METER_TOTAL_GA
ENERGY_TARIFF_SOURCE = "https://ktc.mosreg.ru/download/document/14554982"
# The two limits and dated rates are from tables 1 and 2 of MO order 396-R.
ENERGY_LIMIT_1 = 3900
ENERGY_LIMIT_2 = 6000
ENERGY_TARIFFS = (
    ("2026-01-01", "2026-10-01", "6.29", "6.67", "6.77"),
    ("2026-10-01", "2027-01-01", "7.46", "8.04", "10.86"),
)
ENERGY_VALUE = "(e.value #>> '{}')::numeric"
ENERGY_NUMERIC = """jsonb_typeof(e.value) IN ('number', 'string')
    AND (e.value #>> '{}') ~ '^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'"""
ENERGY_FILTER = f"e.house_id = 'house' AND e.ga = '{ENERGY_METER_GA}' AND {ENERGY_NUMERIC}"


def energy_tariffs_cte():
    rates = ",\n    ".join(
        f"(date '{start}', date '{stop}', {first}, {second}, {third})"
        for start, stop, first, second, third in ENERGY_TARIFFS
    )
    return f"""tariffs(since, until, rate1, rate2, rate3) AS (
    VALUES {rates}
)"""


def energy_tier_volumes_sql(kwh):
    return (
        f"LEAST({kwh}, {ENERGY_LIMIT_1})",
        f"GREATEST(LEAST({kwh}, {ENERGY_LIMIT_2}) - {ENERGY_LIMIT_1}, 0)",
        f"GREATEST({kwh} - {ENERGY_LIMIT_2}, 0)",
    )


def energy_charge_sql(kwh):
    charge = " + ".join(
        f"{volume} * rate{tier}"
        for tier, volume in enumerate(energy_tier_volumes_sql(kwh), 1)
    )
    return f"CASE WHEN {kwh} >= 0 THEN {charge} END"


def energy_rollup_sql(start="$__timeFrom()", stop="$__timeTo()",
                      source="events", house="'house'", include_cumulative=False):
    """Compute full monthly totals and the daily change in cumulative charges.

    Start at the first intersecting Moscow month. The caller applies the visible
    window after the charge computation. For short intervals inside a month,
    use the observation nearest midnight. Long gaps still count toward the month.
    """
    # Inline shared bounds so Timescale can prune chunks before reading samples.
    zone = ENERGY_TIMEZONE
    energy_filter = f"e.house_id = {house} AND e.ga = '{ENERGY_METER_GA}' AND {ENERGY_NUMERIC}"
    daily_tiers_sql = ",\n       ".join(
        f"CASE WHEN day_kwh IS NOT NULL AND cumulative_kwh - day_kwh >= 0 "
        f"THEN (({after}) - ({before})) * rate{tier} END AS day_tier{tier}_rub"
        for tier, (after, before) in enumerate(zip(
            energy_tier_volumes_sql("cumulative_kwh"),
            energy_tier_volumes_sql("cumulative_kwh - day_kwh"),
        ), 1)
    )
    return f"""
WITH requested AS (
    SELECT date_trunc('month', ({start})::timestamptz AT TIME ZONE '{zone}') AS first_month,
           date_trunc('month', (({stop})::timestamptz - interval '1 microsecond')
                     AT TIME ZONE '{zone}') + interval '1 month' AS after_month,
           now() AT TIME ZONE '{zone}' AS current_local
), bounds AS NOT MATERIALIZED (
    SELECT first_month, LEAST(after_month, current_local) AS end_local, current_local
    FROM requested
), {energy_tariffs_cte()},
samples AS (
    SELECT e.ts AT TIME ZONE '{zone}' AS local_ts, {ENERGY_VALUE} AS reading
    FROM {source} e CROSS JOIN bounds b
    WHERE {energy_filter}
      AND e.ts >= (b.first_month AT TIME ZONE '{zone}') - interval '2 hours'
      AND e.ts < (b.end_local AT TIME ZONE '{zone}')
), pairs AS (
    SELECT local_ts, reading, lag(reading) OVER w AS previous,
           lag(local_ts) OVER w AS previous_ts
    FROM samples WINDOW w AS (ORDER BY local_ts, reading)
), deltas AS (
    SELECT *, local_ts::date AS day, date_trunc('month', local_ts)::date AS month,
           local_ts - previous_ts > interval '2 hours' AS gap
    FROM pairs
), raw_days AS (
    SELECT d.day, d.month, min(local_ts) AS first_sample, max(local_ts) AS last_sample,
           sum(reading - previous) FILTER (
               WHERE NOT gap OR date_trunc('month', previous_ts)::date = d.month
           ) AS raw_kwh,
           sum(reading - previous) FILTER (
               WHERE NOT gap AND reading >= previous AND previous_ts::date < d.day
                 AND date_trunc('month', previous_ts)::date = d.month
                 AND local_ts - d.day::timestamp < d.day::timestamp - previous_ts
           ) AS before_midnight,
           max(greatest(reading, previous)) - min(least(reading, previous)) AS reading_span,
           bool_or(reading < previous) AS correction
    FROM deltas d CROSS JOIN bounds b
    WHERE d.local_ts >= b.first_month
    GROUP BY d.day, d.month
), day_totals AS (
    SELECT d.*, raw_kwh - coalesce(before_midnight, 0)
              + coalesce(lead(before_midnight) OVER (PARTITION BY month ORDER BY day), 0) AS kwh
    FROM raw_days d
), midnight_gaps AS (
    SELECT day, month, previous_ts, reading, previous FROM deltas
    WHERE gap AND day <> previous_ts::date
), uncertain_days AS (
    SELECT touched.day, count(*) AS gaps, bool_or(d.month <> date_trunc('month', d.previous_ts)::date) AS crosses_month
    FROM midnight_gaps d
    CROSS JOIN LATERAL unnest(ARRAY[d.day, d.previous_ts::date]) AS touched(day)
    GROUP BY touched.day
), reported_days AS (
    -- LogicMachine publishes the completed day near midnight. Later repeats
    -- (e.g. a reconnect) do not identify a new completed day.
    SELECT (e.ts AT TIME ZONE '{zone}')::date - 1 AS day, min({ENERGY_VALUE}) AS kwh
    FROM {source} e CROSS JOIN bounds b
    WHERE e.house_id = {house} AND e.ga = '32/1/58' AND e.type = 'knx.groupwrite' AND {ENERGY_NUMERIC}
      AND e.ts >= (b.first_month AT TIME ZONE '{zone}')
      AND e.ts < LEAST((b.end_local + interval '15 minutes') AT TIME ZONE '{zone}', now())
      AND (e.ts AT TIME ZONE '{zone}')::time < time '00:15'
    GROUP BY 1 HAVING min({ENERGY_VALUE}) = max({ENERGY_VALUE})
), split_gaps AS (
    -- Raw deltas currently book the entire gap to its later day. Only move
    -- the part corroborated by a completed daily report and both outer ends.
    SELECT l.day AS left_day, r.day AS right_day, x.transfer, lr.kwh IS NOT NULL AS reported_left
    FROM midnight_gaps g
    JOIN day_totals l ON l.day = g.previous_ts::date
    JOIN day_totals r ON r.day = g.day
    JOIN uncertain_days ul ON ul.day = l.day AND ul.gaps = 1
    JOIN uncertain_days ur ON ur.day = r.day AND ur.gaps = 1
    LEFT JOIN reported_days lr ON lr.day = l.day
    LEFT JOIN reported_days rr ON rr.day = r.day
    CROSS JOIN LATERAL (SELECT coalesce(lr.kwh - l.kwh, r.kwh - rr.kwh) AS transfer) x
    WHERE r.day = l.day + 1 AND l.month = r.month
      AND l.first_sample <= l.day + interval '2 hours'
      AND r.last_sample >= r.day + interval '1 day' - interval '2 hours'
      AND NOT l.correction AND NOT r.correction
      AND x.transfer BETWEEN 0 AND g.reading - g.previous
      AND (lr.kwh IS NULL OR rr.kwh IS NULL OR lr.kwh + rr.kwh = l.kwh + r.kwh)
), adjustments AS (
    SELECT side.day, max(side.transfer) AS transfer, max(side.end_shift) AS end_shift,
           max(side.source) AS source
    FROM split_gaps
    CROSS JOIN LATERAL (VALUES
        (left_day, transfer, transfer, CASE WHEN reported_left THEN 2 ELSE 1 END),
        (right_day, -transfer, 0, CASE WHEN reported_left THEN 1 ELSE 2 END)
    ) AS side(day, transfer, end_shift, source)
    GROUP BY side.day HAVING count(*) = 1
), calendar AS (
    SELECT series::date AS day, date_trunc('month', series)::date AS month,
           b.current_local
    FROM bounds b CROSS JOIN LATERAL generate_series(
        b.first_month, date_trunc('day', b.end_local - interval '1 microsecond'),
        interval '1 day'
    ) AS series
), totals AS (
    SELECT c.*, d.kwh, d.raw_kwh, d.reading_span,
           d.first_sample, d.last_sample, d.correction,
           u.day IS NOT NULL AS uncertain,
           sum(d.kwh) OVER chronological AS raw_cumulative,
           sum(d.kwh) OVER by_month AS net_month_kwh,
           min(d.first_sample) OVER by_month AS first_month_sample,
           max(d.last_sample) OVER by_month AS last_month_sample,
           bool_or(d.correction) OVER by_month AS month_correction,
           bool_or(u.crosses_month) OVER by_month AS month_gap
    FROM calendar c LEFT JOIN day_totals d USING (day, month)
    LEFT JOIN uncertain_days u ON u.day = c.day
    WINDOW by_month AS (PARTITION BY c.month),
           chronological AS (PARTITION BY c.month ORDER BY c.day ROWS UNBOUNDED PRECEDING)
), quality AS (
    SELECT t.*, a.source, raw_cumulative + coalesce(a.end_shift, 0) AS cumulative_kwh,
           CASE WHEN net_month_kwh >= 0 THEN net_month_kwh END AS month_kwh,
           CASE WHEN a.source IS NOT NULL THEN kwh + a.transfer
                WHEN NOT uncertain AND (NOT correction OR raw_kwh = reading_span) AND kwh >= 0
                     AND first_sample <= day + interval '2 hours'
                     AND last_sample >= LEAST(day + interval '1 day', current_local) - interval '2 hours'
                THEN kwh END AS day_kwh
    FROM totals t LEFT JOIN adjustments a USING (day)
)
SELECT day, month, day_kwh, month_kwh, rate1, rate2, rate3,{" cumulative_kwh," if include_cumulative else ""}
       coalesce(source, CASE WHEN correction AND day_kwh IS NOT NULL THEN 3 END) AS day_source,
       CASE WHEN day_kwh IS NOT NULL THEN
           ({energy_charge_sql("cumulative_kwh")}) - ({energy_charge_sql("cumulative_kwh - day_kwh")})
       END AS day_rub,
       {daily_tiers_sql},
       {energy_charge_sql("month_kwh")} AS month_rub,
       CASE WHEN month_kwh IS NOT NULL THEN LEAST(month_kwh, {ENERGY_LIMIT_1}) END AS tier1_kwh,
       CASE WHEN month_kwh IS NOT NULL THEN
           GREATEST(LEAST(month_kwh, {ENERGY_LIMIT_2}) - {ENERGY_LIMIT_1}, 0)
       END AS tier2_kwh,
       CASE WHEN month_kwh IS NOT NULL THEN GREATEST(month_kwh - {ENERGY_LIMIT_2}, 0) END AS tier3_kwh,
       CASE WHEN month_kwh IS NULL THEN 'Нет данных'
            WHEN month_gap OR first_month_sample > month + interval '2 hours'
              OR last_month_sample < LEAST(month + interval '1 month', current_local) - interval '2 hours'
              THEN 'Неполные показания'
            WHEN month_correction THEN 'Скачок счётчика'
            WHEN month = date_trunc('month', current_local)::date THEN 'По сегодня'
            ELSE 'Полный месяц' END AS status
FROM quality LEFT JOIN tariffs ON month >= since AND month < until
""".strip()


def energy_monthly_uncached_function_sql():
    """Generate the canonical monthly calculation used by the database cache."""
    rollup = energy_rollup_sql(
        "period.month_start AT TIME ZONE 'Europe/Moscow'",
        "(period.month_start + interval '1 month') AT TIME ZONE 'Europe/Moscow'",
        source="public.energy_monthly_samples", house="p_house_id",
    )
    return f"""-- Generated by generate_dashboards.py; do not edit by hand.
CREATE OR REPLACE FUNCTION energy_monthly_uncached(
    start_at timestamptz, stop_at timestamptz, p_house_id text DEFAULT 'house'
) RETURNS TABLE (
    month date, "time" timestamptz, month_kwh numeric, month_rub numeric,
    average_rate numeric, tier1_rub numeric, tier2_rub numeric, tier3_rub numeric,
    status text
) LANGUAGE sql STABLE AS $function$
SELECT DISTINCT r.month, r.month::timestamp AT TIME ZONE '{ENERGY_TIMEZONE}' AS time,
       r.month_kwh, r.month_rub, r.month_rub / nullif(r.month_kwh, 0) AS average_rate,
       r.tier1_kwh * r.rate1 AS tier1_rub, r.tier2_kwh * r.rate2 AS tier2_rub,
       r.tier3_kwh * r.rate3 AS tier3_rub, r.status
FROM generate_series(
    date_trunc('month', start_at AT TIME ZONE '{ENERGY_TIMEZONE}'),
    date_trunc('month', (LEAST(stop_at, now()) - interval '1 microsecond') AT TIME ZONE '{ENERGY_TIMEZONE}'),
    interval '1 month'
) AS period(month_start)
CROSS JOIN LATERAL ({rollup}) AS r
WHERE stop_at > start_at AND start_at < now()
$function$;
"""


def energy_monthly_history_sql():
    """Read complete billing months selected by the monthly chart's local picker."""
    return f"""
WITH requested AS (
    SELECT ${{month_period:sqlstring}}::text AS period,
           date_trunc('month', now() AT TIME ZONE '{ENERGY_TIMEZONE}') AS this_month
), parsed AS (
    SELECT *, regexp_match(period,
        '^([1-9][0-9]{{3}}-(?:0[1-9]|1[0-2]))[.][.]([1-9][0-9]{{3}}-(?:0[1-9]|1[0-2]))$') AS months
    FROM requested
), bounds AS (
    SELECT CASE WHEN period = 'this_year' THEN date_trunc('year', this_month)
                WHEN period = 'last_year' THEN date_trunc('year', this_month) - interval '1 year'
                WHEN months[1] <= months[2] THEN (months[1] || '-01')::date
                ELSE this_month - interval '11 months' END AS first_month,
           CASE WHEN period = 'last_year' THEN date_trunc('year', this_month)
                WHEN months[1] <= months[2] THEN (months[2] || '-01')::date + interval '1 month'
                ELSE this_month + interval '1 month' END AS after_month
    FROM parsed
)
SELECT m.* FROM bounds b CROSS JOIN LATERAL energy_monthly_cached(
    b.first_month AT TIME ZONE '{ENERGY_TIMEZONE}', b.after_month AT TIME ZONE '{ENERGY_TIMEZONE}'
) m
""".strip()


def energy_boundary_sql(at):
    """Match the daily rollup, which assigns month-boundary deltas to the new month."""
    local = f"({at} AT TIME ZONE '{ENERGY_TIMEZONE}')"
    return f"""SELECT e.ts, {ENERGY_VALUE} AS kwh FROM energy_monthly_samples e
        WHERE {ENERGY_FILTER}
          AND e.ts BETWEEN {at} - interval '10 minutes' AND {at} + interval '10 minutes'
          AND e.ts <= now()
          AND CASE WHEN {local} = date_trunc('month', {local}) THEN e.ts < {at}
                   WHEN {local}::time = time '00:00' THEN true ELSE e.ts <= {at} END
        ORDER BY abs(extract(epoch FROM e.ts - {at})), e.ts, {ENERGY_VALUE} DESC LIMIT 1"""


def energy_selected_days_sql(start="$__timeFrom()", stop="$__timeTo()", *, efficiency=False):
    """Keep canonical daily charges; measure only clipped boundary days anew.

    Partial days require counter anchors near each boundary and a trustworthy
    canonical day total for the month's progressive tariff position. Missing
    anchors or counter corrections leave the partial day unknown.
    """
    zone = ENERGY_TIMEZONE
    rollup = energy_rollup_sql(start, stop, source="energy_monthly_samples", include_cumulative=True)
    extra = "" if not efficiency else """,
       lo, hi, rate1, rate2, rate3, month,
       CASE WHEN whole_day THEN cumulative_kwh - day_kwh ELSE selected_start_kwh END AS prior_kwh"""
    tiers = ",\n       ".join(
        f"CASE WHEN whole_day THEN day_tier{tier}_rub WHEN selected_start_kwh >= 0 THEN "
        f"(({after}) - ({before})) * rate{tier} END AS day_tier{tier}_rub"
        for tier, (after, before) in enumerate(zip(
            energy_tier_volumes_sql("selected_end_kwh"),
            energy_tier_volumes_sql("selected_start_kwh"),
        ), 1)
    )
    return f"""
WITH clock AS NOT MATERIALIZED (
    SELECT ({start})::timestamptz AS start_at,
           LEAST(({stop})::timestamptz, now()) AS stop_at
), rollup AS (
{rollup}
), windows AS (
    SELECT r.*, greatest(c.start_at, r.day::timestamp AT TIME ZONE '{zone}') AS lo,
           least(c.stop_at, (r.day + 1)::timestamp AT TIME ZONE '{zone}') AS hi,
           r.day::timestamp AT TIME ZONE '{zone}' AS midnight,
           c.start_at <= r.day::timestamp AT TIME ZONE '{zone}' AND (
               c.stop_at >= (r.day + 1)::timestamp AT TIME ZONE '{zone}'
               OR (r.day = (now() AT TIME ZONE '{zone}')::date AND c.stop_at >= coalesce((
                   SELECT max(e.ts) FROM energy_monthly_samples e
                   WHERE {ENERGY_FILTER} AND e.ts >= now() - interval '2 hours' AND e.ts <= now()
               ), now()))
           ) AS whole_day
    FROM rollup r CROSS JOIN clock c
    WHERE c.stop_at > c.start_at
      AND r.day::timestamp AT TIME ZONE '{zone}' < c.stop_at
      AND (r.day + 1)::timestamp AT TIME ZONE '{zone}' > c.start_at
), clipped AS (
    SELECT w.*, CASE WHEN w.lo = w.midnight THEN anchor.kwh ELSE initial.kwh END AS initial_kwh,
           ending.kwh AS ending_kwh,
           anchor.kwh AS midnight_kwh,
           checks.lowest, checks.highest
    FROM windows w
    LEFT JOIN LATERAL (
        SELECT {ENERGY_VALUE} AS kwh FROM energy_monthly_samples e
        WHERE NOT w.whole_day AND {ENERGY_FILTER}
          AND e.ts BETWEEN w.lo - interval '10 minutes' AND w.lo
        ORDER BY e.ts DESC LIMIT 1
    ) initial ON true
    LEFT JOIN LATERAL (
        SELECT * FROM ({energy_boundary_sql("w.hi")}) reading WHERE NOT w.whole_day
    ) ending ON true
    LEFT JOIN LATERAL (
        SELECT * FROM ({energy_boundary_sql("w.midnight")}) reading WHERE NOT w.whole_day
    ) anchor ON true
    LEFT JOIN LATERAL (
        SELECT min({ENERGY_VALUE}) AS lowest, max({ENERGY_VALUE}) AS highest,
               bool_and(delta >= 0) AS monotonic
        FROM (
            SELECT e.*, {ENERGY_VALUE} - lag({ENERGY_VALUE}) OVER (ORDER BY e.ts, {ENERGY_VALUE}) AS delta
            FROM energy_monthly_samples e WHERE NOT w.whole_day AND {ENERGY_FILTER}
              AND e.ts BETWEEN w.midnight - interval '10 minutes' AND ending.ts
        ) e
    ) checks ON checks.monotonic
), validated AS (
    SELECT *, day_kwh IS NOT NULL AND cumulative_kwh - day_kwh >= 0 AND day_source IS NULL
              AND initial_kwh >= midnight_kwh AND ending_kwh >= initial_kwh
              AND lowest <= midnight_kwh AND highest = ending_kwh
              AND ending_kwh - midnight_kwh <= day_kwh AS valid_clip
    FROM clipped
), measured AS (
    SELECT *, CASE WHEN valid_clip THEN
                   cumulative_kwh - day_kwh + initial_kwh - midnight_kwh END AS selected_start_kwh,
              CASE WHEN valid_clip THEN
                   cumulative_kwh - day_kwh + ending_kwh - midnight_kwh END AS selected_end_kwh
    FROM validated
)
SELECT day,
       CASE WHEN whole_day THEN day_kwh ELSE selected_end_kwh - selected_start_kwh END AS day_kwh,
       CASE WHEN whole_day THEN day_rub ELSE
           ({energy_charge_sql("selected_end_kwh")}) - ({energy_charge_sql("selected_start_kwh")})
       END AS day_rub,
       {tiers},
       CASE WHEN whole_day THEN day_source END AS day_source{extra}
FROM measured ORDER BY day
""".strip()


def energy_period_summary_sql(days_sql=None):
    days_sql = days_sql if days_sql is not None else energy_selected_days_sql()
    return f"""WITH days AS ({days_sql})
SELECT CASE WHEN count(*) > 0 AND count(day_kwh) = count(*) THEN sum(day_kwh) END AS kwh,
       CASE WHEN count(*) > 0 AND count(day_kwh) = count(*) AND count(day_rub) = count(*)
            THEN round(sum(day_rub), 2) END AS rub,
       CASE WHEN count(*) = 0 THEN 'Нет данных за период'
            WHEN count(day_kwh) < count(*) THEN 'Неполные данные: ' || (count(*) - count(day_kwh))::text || ' дн.'
            WHEN count(day_rub) < count(*) THEN 'Тариф не задан для части периода'
            WHEN count(day_source) > 0 THEN 'Оценка · часть данных восстановлена'
            ELSE 'Оценка по показаниям и тарифам' END AS quality
FROM days"""


def energy_bill_sql(start="$__timeFrom()", stop="$__timeTo()"):
    return f"""WITH limits AS (
    SELECT ({start})::timestamptz AS lo, least(({stop})::timestamptz, now()) AS hi
), totals AS ({energy_period_summary_sql(energy_selected_days_sql(start, stop))})
SELECT totals.*, first_reading.kwh AS meter_start, last_reading.kwh AS meter_end
FROM totals CROSS JOIN limits b
LEFT JOIN LATERAL ({energy_boundary_sql("b.lo")}) first_reading ON b.lo < b.hi
LEFT JOIN LATERAL ({energy_boundary_sql("b.hi")}) last_reading ON b.lo < b.hi"""


def efficiency_query(name):
    return Path(__file__).with_name(name).read_text(encoding="utf-8").strip()


def efficiency_daily_sql(*, training=False):
    # Recovered samples can be displayed, but never train on a recovered day.
    archive = "" if training else """    UNION ALL
    SELECT bucket_start, ga, value, NULL
    FROM lm_trend_archive_samples
    WHERE house_id = 'house' AND ga = '32/5/1' AND resolution_seconds = 1800
      AND bucket_end > $__timeFrom() AND bucket_start < $__timeTo()"""
    return (efficiency_query("efficiency_days.sql").replace("__DAYS__", energy_selected_days_sql(efficiency=True))
            .replace("__ARCHIVE__", archive))


def efficiency_install_sql():
    training = (efficiency_query("efficiency_train.sql").replace("__DAILY__", efficiency_daily_sql(training=True))
                .replace("$__timeFrom()", "from_at").replace("$__timeTo()", "to_at"))
    return efficiency_query("efficiency_model.sql").replace("__TRAIN__", training)


def floor_energy_sql():
    # The active LM script defines pow in watts and ctrl on 1/4/N.
    lua = Path(__file__).resolve().parents[3] / "docs/superpowers/plans/manage_warm_floor.lua"
    entries = re.findall(r"^table\.insert\(floors,.*?ctrl='(1/4/\d+)',\s*pow=(\d+),",
                         lua.read_text(encoding="utf-8"), re.MULTILINE)
    zones = {relay.replace("1/5/", "1/4/"): name for name, _, relay in HEAT_ZONES}
    if len(entries) != len(zones) or set(dict(entries)) != set(zones):
        raise ValueError("Check LM floor powers and HEAT_ZONES before publishing")
    values = ",\n".join(f"    ('{ga}', '{zones[ga]}', {watts})" for ga, watts in entries)
    return efficiency_query("efficiency_zones.sql").replace("__ZONES__", values)


def efficiency_sql():
    return (efficiency_query("efficiency.sql").replace("__DAILY__", efficiency_daily_sql())
            .replace("__AFTER__", energy_charge_sql("after_estimate"))
            .replace("__BEFORE__", energy_charge_sql("(after_estimate - forecast)")))


def energy_current_month_sql():
    sql = energy_rollup_sql("now()", "now() + interval '1 microsecond'")
    return f"""
SELECT now() AS time, month_kwh AS kwh, month_rub AS rub, rate1, rate2, rate3,
       CASE WHEN month_kwh >= {ENERGY_LIMIT_2} THEN 3
            WHEN month_kwh >= {ENERGY_LIMIT_1} THEN 2
            WHEN month_kwh IS NOT NULL THEN 1 END AS tier,
       CASE WHEN month_kwh < {ENERGY_LIMIT_1} THEN {ENERGY_LIMIT_1} - month_kwh
            WHEN month_kwh < {ENERGY_LIMIT_2} THEN {ENERGY_LIMIT_2} - month_kwh END AS remaining_kwh,
       status
FROM ({sql}) AS rollup
ORDER BY day DESC LIMIT 1
""".strip()


def energy_current_day_sql():
    # Pick the latest sample before each boundary. Comparing counter readings
    # includes silent intervals without assigning their consumption to an hour.
    return f"""
WITH boundaries AS (
    SELECT date_trunc('day', now() AT TIME ZONE '{ENERGY_TIMEZONE}') AT TIME ZONE '{ENERGY_TIMEZONE}' AS day,
           now() AS at
), windows AS (
    SELECT 0 AS offset_days, day AS start_at, at AS end_at FROM boundaries
    UNION ALL
    SELECT 1, day - interval '24 hours', at - interval '24 hours' FROM boundaries
), readings AS (
    SELECT w.offset_days, ending.kwh - initial.kwh AS kwh, initial.ts AS start_sample, ending.ts AS end_sample, w.start_at, w.end_at
    FROM windows w
    LEFT JOIN LATERAL (
        SELECT e.ts, {ENERGY_VALUE} AS kwh FROM events e
        WHERE {ENERGY_FILTER} AND e.ts >= w.start_at - interval '2 hours' AND e.ts <= w.start_at
        ORDER BY e.ts DESC LIMIT 1
    ) initial ON true
    LEFT JOIN LATERAL (
        SELECT e.ts, {ENERGY_VALUE} AS kwh FROM events e
        WHERE {ENERGY_FILTER} AND e.ts >= GREATEST(w.start_at, w.end_at - interval '2 hours')
          AND e.ts <= w.end_at
        ORDER BY e.ts DESC LIMIT 1
    ) ending ON true
)
SELECT now() AS time,
       max(kwh) FILTER (WHERE offset_days = 0 AND kwh >= 0) AS today_kwh,
       max(kwh) FILTER (WHERE offset_days = 1 AND kwh >= 0) AS yesterday_kwh,
       string_agg(CASE offset_days WHEN 0 THEN 'Сегодня: ' ELSE 'Вчера: ' END ||
           CASE WHEN kwh IS NULL THEN 'нет данных'
                WHEN kwh < 0 THEN 'коррекция'
                WHEN start_sample < start_at - interval '10 minutes'
                  OR end_sample < end_at - interval '10 minutes' THEN '≈ слабые границы'
                END, '; ' ORDER BY offset_days) AS quality
FROM readings
""".strip()


def energy_hour_sql(today_comparison=False):
    # Reused clock values must stay visible to Timescale chunk exclusion.
    zone = ENERGY_TIMEZONE
    start = (
        f"(date_trunc('day', now() AT TIME ZONE '{zone}') - interval '1 day') AT TIME ZONE '{zone}'"
        if today_comparison else "$__timeFrom()::timestamptz"
    )
    stop = "now()" if today_comparison else "LEAST(now(), $__timeTo()::timestamptz)"
    query = f"""
WITH clock AS NOT MATERIALIZED (
    SELECT ({start}) AS start_at, {stop} AS stop_at,
           now() AT TIME ZONE '{zone}' AS local_now
), readings AS (
    SELECT e.ts, {ENERGY_VALUE} AS kwh FROM events e CROSS JOIN clock c
    WHERE {ENERGY_FILTER}
      AND e.ts >= c.start_at - interval '2 hours' AND e.ts < c.stop_at
), pairs AS (
    SELECT ts, kwh, lag(ts) OVER w AS previous_ts, lag(kwh) OVER w AS previous
    FROM readings WINDOW w AS (ORDER BY ts, kwh)
), metered AS (
    SELECT date_trunc('hour', ts AT TIME ZONE '{zone}') AS hour,
           (array_agg(previous ORDER BY ts, kwh))[1] AS initial,
           (array_agg(kwh ORDER BY ts DESC, kwh DESC))[1] AS ending,
           min(least(kwh, previous)) AS lowest, max(greatest(kwh, previous)) AS highest,
           min(previous_ts) AS first_anchor, max(ts) AS last_anchor
    FROM pairs CROSS JOIN clock c
    WHERE ts >= c.start_at
    GROUP BY 1
), reports AS (
    SELECT date_trunc('hour', e.ts AT TIME ZONE '{zone}') - interval '1 hour' AS hour,
           min({ENERGY_VALUE}) AS kwh
    FROM events e CROSS JOIN clock c
    WHERE e.house_id = 'house' AND e.ga = '32/1/57' AND e.type = 'knx.groupwrite'
      AND {ENERGY_NUMERIC}
      AND e.ts >= c.start_at AND e.ts < LEAST(now(), c.stop_at + interval '15 minutes')
      AND extract(minute FROM e.ts AT TIME ZONE '{zone}') < 15
    GROUP BY 1 HAVING min({ENERGY_VALUE}) = max({ENERGY_VALUE})
), hours AS (
    SELECT slot AT TIME ZONE '{zone}' AS hour,
           greatest(slot, start_at) AS lo, least(slot + interval '1 hour', stop_at) AS hi
    FROM clock CROSS JOIN LATERAL generate_series(
        date_trunc('hour', start_at AT TIME ZONE '{zone}') AT TIME ZONE '{zone}',
        stop_at - interval '1 microsecond', interval '1 hour'
    ) slot
), hourly AS (
    SELECT h.hour, h.lo AS time,
           coalesce(CASE WHEN m.first_anchor BETWEEN h.lo - interval '10 minutes' AND h.lo
                          AND m.last_anchor BETWEEN h.hi - interval '10 minutes' AND h.hi
                          AND m.initial = m.lowest AND m.ending = m.highest
                         THEN m.ending - m.initial END,
                    CASE WHEN h.hi - h.lo = interval '1 hour' THEN r.kwh END) AS kwh,
           a.value / 1000.0 AS archive_kwh
    FROM hours h LEFT JOIN metered m USING (hour) LEFT JOIN reports r USING (hour)
    LEFT JOIN lm_trend_archive_samples a
      ON a.house_id = 'house' AND a.ga = '32/1/35' AND a.aggregation = 'AVERAGE'
     AND a.resolution_seconds = 3600 AND a.bucket_start = h.lo AND a.bucket_end = h.hi
)
"""
    if not today_comparison:
        return query + """
SELECT time, coalesce(kwh, archive_kwh) AS value,
       CASE WHEN kwh IS NOT NULL THEN 'Расход' ELSE 'По средней мощности LM' END AS metric
FROM hourly WHERE coalesce(kwh, archive_kwh) IS NOT NULL ORDER BY time
""".strip()
    return query + """
SELECT lpad(slot::text, 2, '0') || ':00' AS "Час МСК",
       CASE WHEN slot < extract(hour FROM c.local_now) THEN today.kwh END AS "Сегодня · счётчик/регистр",
       CASE WHEN slot < extract(hour FROM c.local_now) AND today.kwh IS NULL THEN today.archive_kwh END AS "Сегодня · ≈ средняя мощность LM",
       yesterday.kwh AS "Вчера · счётчик/регистр",
       CASE WHEN yesterday.kwh IS NULL THEN yesterday.archive_kwh END AS "Вчера · ≈ средняя мощность LM"
FROM clock c CROSS JOIN generate_series(0, 23) AS slot
LEFT JOIN hourly today ON today.hour = date_trunc('day', c.local_now) + slot * interval '1 hour'
LEFT JOIN hourly yesterday ON yesterday.hour =
    date_trunc('day', c.local_now) - interval '1 day' + slot * interval '1 hour'
ORDER BY slot
""".strip()



def _overview_linked_table(title, x, y, w, h, sql, description):
    panel = table(title, x, y, w, h, sql, description=description, field_config={
        "defaults": {"custom": {"align": "left", "inspect": True}},
        "overrides": [
            {"matcher": {"id": "byName", "options": "Подробнее"},
             "properties": [{"id": "custom.hidden", "value": True}]},
            {"matcher": {"id": "byName", "options": "Место / устройство"},
             "properties": [{"id": "links", "value": [{"title": "Открыть подробности",
                 "url": "${__data.fields[Подробнее]}", "targetBlank": False}]}]},
        ],
    })
    panel["options"] = {"showHeader": True, "cellHeight": "sm"}
    return panel


def _overview_lights_sql():
    rows = []
    for floor, lights, panel_id in (("1 этаж", LIGHTS_1F, 3), ("2 этаж", LIGHTS_2F, 4), ("Улица", LIGHTS_OUT, 5)):
        rows.extend(f"('{name} · {floor}', '{ga}', '/grafana/d/cottage-lights/?viewPanel={panel_id}')"
                    for name, ga in lights)
    values = ",\n".join(rows)
    return f"""WITH known AS (
SELECT l.name, l.url, lower(cs.value #>> '{{}}') AS state
FROM (VALUES {values}) l(name, ga, url)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = l.ga
), visible AS (
SELECT name AS "Место / устройство",
       CASE WHEN state IN ('true','t','1') THEN 'Включён' ELSE 'Состояние неизвестно' END AS "Состояние",
       url AS "Подробнее"
FROM known WHERE state IN ('true','t','1') OR state IS NULL OR state NOT IN ('false','f','0')
)
SELECT * FROM visible
UNION ALL SELECT 'Все помещения', 'Весь свет выключен', '/grafana/d/cottage-lights/'
WHERE NOT EXISTS (SELECT 1 FROM visible)
ORDER BY 2, 1"""


def _overview_light_count_sql():
    gas = ",".join(f"('{ga}')" for _, ga in LIGHTS_1F + LIGHTS_2F + LIGHTS_OUT)
    return f"""WITH known AS (
SELECT lower(cs.value #>> '{{}}') AS state
FROM (VALUES {gas}) l(ga)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = l.ga
)
SELECT count(*) FILTER (WHERE state IN ('true','t','1')) AS "Включено",
       count(*) FILTER (WHERE state IS NULL OR state NOT IN ('true','t','1','false','f','0')) AS "Неизвестно"
FROM known"""


def _overview_attention_sql():
    floors = ",".join(f"('{name}', '{ga}', '{room}')"
                      for (name, ga, _), (room, _) in zip(HEAT_ZONES, _CLIMATE_ROOMS))
    batteries = ",".join(f"('{name}', '{ga}')" for name, ga in BATTERIES + [("PIR sensor 1", "32/7/15")])
    return f"""WITH issues AS (
SELECT 'Дом' AS place, 'Контроллер offline или last_seen старше 3 минут' AS issue,
       '/grafana/d/cottage-lm-load/' AS url
WHERE NOT EXISTS (SELECT 1 FROM houses WHERE house_id = 'house'
  AND online_status = 'online' AND last_seen > now() - interval '3 minutes')
UNION ALL
SELECT z.name, 'Пол ≥28 °C: ' || round((cs.value #>> '{{}}')::numeric, 1)::text || ' °C',
       '/grafana/d/cottage-climate/?var-climate_room=' || replace(z.room, ' ', '%20')
FROM (VALUES {floors}) z(name, ga, room)
JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = z.ga
WHERE CASE WHEN jsonb_typeof(cs.value) = 'number' THEN (cs.value #>> '{{}}')::numeric >= 28 ELSE false END
UNION ALL
SELECT b.name, CASE WHEN jsonb_typeof(cs.value) = 'number'
  THEN 'Заменить батарейку: ' || round((cs.value #>> '{{}}')::numeric)::text || ' %'
  ELSE 'Заряд батарейки неизвестен' END,
       '/grafana/d/cottage-batteries/?var-battery=' || b.ga
FROM (VALUES {batteries}) b(name, ga)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = b.ga
WHERE CASE WHEN jsonb_typeof(cs.value) = 'number' THEN (cs.value #>> '{{}}')::numeric < 20 ELSE true END
UNION ALL
SELECT 'Розетка AI-SRV', 'Нет свежих измерений: ' || string_agg(
  channel || ' (' || coalesce(to_char(last_ts AT TIME ZONE 'Europe/Moscow', 'DD.MM.YYYY HH24:MI') || ' МСК', 'нет измерений') || ')', ', ' ORDER BY ga),
  '/grafana/d/cottage-ai-srv/'
FROM ({AI_PLUG_FRESHNESS_SQL}) plug WHERE is_stale HAVING count(*) > 0
UNION ALL
SELECT 'Электроэнергия', coalesce(status, 'Нет данных') || CASE WHEN kwh IS NOT NULL AND rub IS NULL THEN ' · Тариф не задан' ELSE '' END,
       '/grafana/d/cottage-energy/'
FROM ({energy_current_month_sql()}) m
WHERE status IS NULL OR status NOT IN ('По сегодня', 'Полный месяц') OR (kwh IS NOT NULL AND rub IS NULL)
)
SELECT place AS "Место / устройство", issue AS "Что проверить", url AS "Подробнее" FROM issues
UNION ALL SELECT 'Дом', 'По проверенным показателям отклонений нет', '/grafana/d/cottage-climate/'
WHERE NOT EXISTS (SELECT 1 FROM issues)
ORDER BY 1"""


def overview():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(supplier_meter(y))
    panels.append(stat(
        "Мощность", 6, y, 4, 4,
        f"""SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/1/35'""".strip(),
        unit="suffix: Вт", decimals=0, color_mode="none", description="Активная мощность дома сейчас.",
    ))
    daily = stat(
        "Расход сегодня", 10, y, 7, 4,
        f'''SELECT today_kwh AS "Сегодня", yesterday_kwh AS "Вчера к этому времени",
       coalesce(quality, 'По показаниям') AS "Качество сравнения"
FROM ({energy_current_day_sql()}) AS totals''',
        unit="suffix: кВт·ч", decimals=1, no_value="нет данных", reduce_fields="/.*/",
        graph_mode="none", text_mode="value_and_name", color_mode="none",
        description="Расход сегодня и вчера до текущего времени МСК между последними показаниями перед границами. «≈ слабые границы»: показания отстают более 10 минут (максимум два часа); сравнение приблизительно. Пропуск или коррекция указаны отдельно.",
    )
    daily["options"].update({"orientation": "horizontal", "text": {"titleSize": 12, "valueSize": 18}})
    daily["fieldConfig"]["overrides"] = [{"matcher": {"id": "byName", "options": "Качество сравнения"},
        "properties": [{"id": "unit", "value": "string"}, {"id": "noValue", "value": ""}]}]
    panels.append(daily)
    month_sql = energy_current_month_sql()
    month = stat(
        "С начала месяца", 17, y, 7, 4,
        f'''SELECT kwh AS "Расход", rub AS "Стоимость",\n       CASE WHEN kwh IS NOT NULL AND rub IS NULL THEN 'Тариф не задан'\n            ELSE coalesce(status, 'Нет данных') END AS "Качество расчёта"\nFROM ({month_sql}) AS totals''',
        decimals=2, no_value="нет данных", graph_mode="none",
        text_mode="value_and_name", color_mode="none", reduce_fields="/.*/",
        description="Потребление за текущий месяц по МСК и оценка платы по тарифным диапазонам.",
    )
    month["options"].update({"orientation": "horizontal", "text": {"titleSize": 12, "valueSize": 18}})
    month["fieldConfig"]["overrides"] = [
        {"matcher": {"id": "byName", "options": label},
         "properties": [{"id": "unit", "value": unit}]}
        for label, unit in (("Расход", "suffix: кВт·ч"), ("Стоимость", "suffix: ₽"))
    ]
    panels.append(month)
    y += 4
    panels.append(row("Дом", y))
    y += 1
    panels.append(on_off_stat(
        "Дом", 0, y, 6, 4,
        """SELECT now() AS time,
  CASE WHEN online_status = 'online' AND last_seen > now() - interval '3 minutes'
  THEN 1 ELSE 0 END AS value
FROM houses WHERE house_id = 'house'""".strip(),
        description="ON, только если контроллер online и last_seen не старше 3 минут.",
    ))
    panels.append(on_off_stat(
        "Авто ТП", 6, y, 6, 4,
        f"""SELECT cs.ts AS time, {CS_BOOL} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '1/7/1'""".strip(),
        description="GA 1/7/1 — автобалансировка тёплых полов.",
    ))
    panels.append(stat(
        "Улица", 12, y, 6, 4,
        f"""SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '32/5/1'""".strip(),
        unit="celsius", decimals=1, color_mode="none",
    ))
    panels.append(stat(
        "Свет включён", 18, y, 6, 4,
        _overview_light_count_sql(),
        decimals=0, no_value="нет данных", reduce_fields="/.*/",
        graph_mode="none", text_mode="value_and_name", color_mode="none",
        description="Включённые и неизвестные состояния тех же 20 линий света, что в списке ниже. Ноль включённых при неизвестных состояниях не подтверждает, что весь свет выключен. Снимок не подтверждает текущую связь с датчиком.",
    ))
    y += 4

    panels.append(
        timeseries(
            "Мощность (Total P)",
            0,
            y,
            24,
            7,
            _wide_avg_sql([("Total P", "32/1/35")]),
            unit="watt", archive_series=[("Total P", "32/1/35")],
            description="Активная мощность дома во времени. Архив LM — средние за интервалы; исходные события показаны отдельно.",
        )
    )
    y += 7

    panels.append(_overview_linked_table(
        "Где включён свет", 0, y, 12, 8, _overview_lights_sql(),
        "Показаны включённые и неизвестные статусы 1/2/*. Пустой список подтверждён явно; снимок состояния не подтверждает связь с датчиком.",
    ))
    panels.append(_overview_linked_table(
        "Что требует внимания", 12, y, 12, 8, _overview_attention_sql(),
        "Проверки: доступность контроллера (3 мин), физическая температура пола ≥28 °C, батарейки <20% или без заряда, качество месячного расчёта, измерения розетки AI-SRV (10 мин). Давность KNX не доказывает отсутствие связи Zigbee.",
    ))
    y += 8

    panels.append(row("Тёплые полы", y))
    y += 1
    panels.append(heat_tiles("Реле зон", 0, y, 24, 5))
    y += 5

    result = dashboard(
        "Cottage — Overview",
        "cottage-overview",
        panels,
        ["cottage", "overview"],
    )
    result["timezone"] = "Europe/Moscow"
    return result


def reuse_panel_query(panel, source_id):
    dashboard_ds = {"type": "datasource", "uid": "-- Dashboard --"}
    panel["datasource"] = dashboard_ds
    panel["targets"] = [{"refId": "A", "datasource": dashboard_ds, "panelId": source_id}]


def calendar_chart(title, y, sql, description):
    panel = panel_common(title, "volkovlabs-echarts-panel", 0, y, 24, 9)
    panel["description"] = description
    panel["targets"] = [sql_target("A", sql.strip(), fmt="table")]
    panel["options"] = {
        "renderer": "svg", "editorMode": "code",
        "getOption": Path(__file__).with_name("energy_calendar.js").read_text(encoding="utf-8"),
    }
    return panel


def energy_timepicker():
    # Use the native picker, including in single-panel view. The rounded
    # presets include today; the rolling presets below keep their usual span.
    return {"quick_ranges": [
        {"display": label, "from": start, "to": stop}
        for label, start, stop in (
            ("1 час", "now-1h", "now"), ("6 часов", "now-6h", "now"),
            ("24 часа", "now-24h", "now"), ("7 дней", "now-6d/d", "now"),
            ("Последние 30 дней", "now-29d/d", "now"), ("Этот месяц", "now/M", "now"),
            ("12 месяцев", "now-11M/M", "now"),
            ("5 минут", "now-5m", "now"), ("15 минут", "now-15m", "now"),
            ("30 минут", "now-30m", "now"), ("3 часа", "now-3h", "now"),
            ("12 часов", "now-12h", "now"), ("48 часов", "now-2d", "now"),
            ("Последние 7 × 24 часа", "now-7d", "now"),
            ("Последние 30 × 24 часа", "now-30d", "now"),
            ("90 дней", "now-90d", "now"), ("6 месяцев", "now-6M", "now"),
            ("Последний год", "now-1y", "now"), ("2 года", "now-2y", "now"),
            ("5 лет", "now-5y", "now"),
            ("Вчера", "now-1d/d", "now-1d/d"), ("Позавчера", "now-2d/d", "now-2d/d"),
            ("Этот день неделю назад", "now-7d/d", "now-7d/d"),
            ("Прошлая неделя", "now-1w/w", "now-1w/w"),
            ("Прошлый месяц", "now-1M/M", "now-1M/M"),
            ("Прошлый год", "now-1y/y", "now-1y/y"),
            ("Прошлый финансовый квартал", "now-1Q/fQ", "now-1Q/fQ"),
            ("Прошлый финансовый год", "now-1y/fy", "now-1y/fy"),
            ("Сегодня до текущего момента", "now/d", "now"), ("Сегодня целиком", "now/d", "now/d"),
            ("С начала недели", "now/w", "now"), ("Эта неделя целиком", "now/w", "now/w"),
            ("Этот месяц целиком", "now/M", "now/M"),
            ("С начала года", "now/y", "now"), ("Этот год целиком", "now/y", "now/y"),
            ("С начала финансового квартала", "now/fQ", "now"),
            ("Финансовый квартал целиком", "now/fQ", "now/fQ"),
            ("С начала финансового года", "now/fy", "now"),
            ("Финансовый год целиком", "now/fy", "now/fy"),
        )
    ]}


def efficiency():
    """One frame for all panels. Keep live technical data on Electricity and Climate."""
    panels = []
    for i, (title, field, unit) in enumerate((
        ("Расход за период", "actual_total", "кВт·ч"),
        ("Оценка при 23 °C", "normal_total", "кВт·ч"),
        ("Экономия энергии", "saved", "кВт·ч"),
        ("Экономия в рублях", "saved_rub", "₽"),
    )):
        panel = stat(title, i*6, 0, 6, 4, efficiency_sql() if not i else None,
                     unit="suffix: " + unit, decimals=1 if i < 3 else 2,
                     reduce_fields=f"/^{field}$/", no_value="Нет данных",
                     color_mode="value" if i >= 2 else "none", graph_mode="none", text_mode="value",
                     description="Период задаёт верхний календарь (МСК). Факт по счётчику. "
                     "Оценка при 23 °C по последней проверенной модели за обычные дни отопления. "
                     "Диапазон температур указан внизу. Частичные дни учтены пропорционально времени. "
                     "Экономия — разность оценки и факта по всему дому. Минус означает перерасход. "
                     "Для каждого месяца учитываются уже потраченные кВт·ч и ступени тарифа.")
        panel["options"]["text"] = {"valueSize": 30}
        if i >= 2:
            panel["fieldConfig"]["defaults"]["thresholds"] = {"mode": "absolute", "steps": [
                {"color": "orange", "value": None}, {"color": "green", "value": 0}]}
        if i:
            reuse_panel_query(panel, 1)
        panels.append(panel)
    code = Path(__file__).with_name("efficiency.js").read_text(encoding="utf-8")
    for mode, title, x, y, width, description in (
        ("comparison", "Расход дома и оценка при той же погоде", 0, 4, 24,
         "Столбец — расход всего дома. Тёплые полы оценены по мощности зон контроллера, остаток включает другие приборы и погрешность. "
         "При покрытии ниже 98% или оценке выше показания счётчика разбивка скрыта. Пунктир — расход при 23 °C. "
         "Коралловая точка — превышение более чем на 15% и 15 кВт·ч за полные сутки, в том числе при прогреве."),
        ("scatter", "Расход и разница температур дома и улицы", 0, 13, 12,
         "Точка — полные сутки. По горизонтали разность температуры внутри и снаружи. "
         "Цвет обозначает среднюю температуру восьми комнат. Корреляция Пирсона по выбранным дням включает остывание и прогрев."),
        ("return", "Когда включить отопление к приезду", 12, 13, 12,
         "Расчёт от 11 °C по фактическому прогреву 11–12 декабря 2026. Только подсказка, отопление не переключается."),
    ):
        panel = panel_common(title, "volkovlabs-echarts-panel", x, y, width, 9, description=description)
        if mode == "return":
            js = Path(__file__).with_name("energy_return.js").read_text(encoding="utf-8")
            panel["targets"] = [sql_target("A", "SELECT 1 AS planner", fmt="table")]
        else:
            js = f"const mode = '{mode}';\n" + code
            reuse_panel_query(panel, 1)
        panel["options"] = {"renderer": "svg", "editorMode": "code", "getOption": js}
        panels.append(panel)
    zones = table("Тёплые полы · по командам за выбранный период", 0, 22, 16, 15, floor_energy_sql(),
                  description="Мощности из скрипта LogicMachine × время команды на нагрев. "
                  "Учитываются команды и снимки их состояния. После 5 минут без данных время считается неизвестным. "
                  "Учтены только известные интервалы. Сумма при пропусках не равна общему расходу отопления.",
                  field_config={"defaults": {"noValue": "—", "custom": {"align": "right", "minWidth": 100}},
                                "overrides": [
                      {"matcher": {"id": "byName", "options": "Зона"},
                       "properties": [{"id": "custom.align", "value": "left"}]},
                      {"matcher": {"id": "byName", "options": "Вт"},
                       "properties": [{"id": "custom.width", "value": 65}]},
                      {"matcher": {"id": "byName", "options": "Покрытие"},
                       "properties": [{"id": "unit", "value": "percent"}, {"id": "decimals", "value": 1},
                                      {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                                      {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                                          {"color": "red", "value": None}, {"color": "orange", "value": 75},
                                          {"color": "green", "value": 98}]}}]},
                  ]})
    zones["options"] = {"showHeader": True, "cellHeight": "sm"}
    panels.append(zones)
    model = table("Как рассчитана норма при 23 °C", 16, 22, 8, 15, efficiency_query("efficiency_info.sql"),
                  description="Линейная регрессия по закрытым суткам за последние 120 дней. "
                  "Ошибка — среднее абсолютное отклонение при исключении каждого дня по очереди. "
                  "Весь календарный период сравнивается с одной последней проверенной моделью.",
                  field_config={"defaults": {"custom": {"align": "left", "wrapText": True}}})
    model["options"] = {"showHeader": False, "cellHeight": "sm"}
    panels.append(model)
    result = dashboard("Cottage — Энергоэффективность", "cottage-efficiency", panels,
                       ["cottage", "energy", "climate"], refresh="15m")
    result["timezone"] = ENERGY_TIMEZONE
    result["time"] = {"from": "now-29d/d", "to": "now"}
    result["timepicker"] = energy_timepicker()
    return result


def energy():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = [supplier_meter(0)]
    summary_sql = f"""SELECT kwh, rub, remaining_kwh,
       CASE tier WHEN 1 THEN rate1 WHEN 2 THEN rate2 WHEN 3 THEN rate3 END AS rate,
       status AS consumption_quality,
       CASE WHEN kwh IS NULL THEN 'Нет данных'
            WHEN rate1 IS NULL OR rate2 IS NULL OR rate3 IS NULL THEN 'Тариф не задан'
            WHEN status IN ('Неполные показания', 'Скачок счётчика') THEN '≈ ' || status
            ELSE 'Оценка' END AS cost_quality,
       CASE WHEN kwh IS NULL THEN 'Нет данных'
            WHEN status IN ('Неполные показания', 'Скачок счётчика') THEN '≈ ' || status
            WHEN remaining_kwh IS NULL THEN 'Третий диапазон' ELSE 'По показаниям' END AS threshold_quality,
       CASE WHEN rate1 IS NULL OR rate2 IS NULL OR rate3 IS NULL THEN 'Тариф не задан'
            WHEN tier IS NULL THEN 'Нет данных о расходе'
            ELSE 'Диапазон ' || tier::text END AS rate_quality
FROM ({energy_current_month_sql()}) AS m"""
    summary_id = len(panels) + 1
    for x, width, title, field, unit, description in (
        (6, 5, "Расход за месяц", "kwh", "suffix: кВт·ч",
         "Расход с начала месяца по накопительному счётчику."),
        (16, 4, "До порога", "remaining_kwh", "suffix: кВт·ч",
         f"Пороги {ENERGY_LIMIT_1:,} и {ENERGY_LIMIT_2:,} кВт·ч в месяц.".replace(",", " ")),
        (11, 5, "Стоимость", "rub", "suffix: ₽",
         "Оценка по показаниям счётчика и ставкам каждого диапазона."),
        (20, 4, "Ставка", "rate", "suffix: ₽/кВт·ч",
         "Цена следующего кВт·ч по одноставочному сельскому тарифу Московской области."),
    ):
        panel = stat(
            title, x, 0, width, 4, summary_sql if field == "kwh" else None,
            unit=unit, decimals=2 if field in ("rub", "rate") else 1,
            graph_mode="none", text_mode="value", color_mode="none",
            no_value="Нет данных" if field in ("rate", "rub") else "—", description=description,
            reduce_fields="/^(" + field + "|" + {"kwh": "consumption_quality", "rub": "cost_quality",
                "remaining_kwh": "threshold_quality", "rate": "rate_quality"}[field] + ")$/",
        )
        panel["options"].update({"orientation": "horizontal", "text": {"valueSize": 24}})
        panel["fieldConfig"]["overrides"] = [{"matcher": {"id": "byRegexp", "options": ".*_quality"},
            "properties": [{"id": "unit", "value": "string"}]}]
        if field != "kwh":
            reuse_panel_query(panel, summary_id)
        if field == "rate":
            panel["fieldConfig"]["defaults"]["links"] = [{
                "title": "История ставок и порогов · № 396-Р", "url": ENERGY_TARIFF_SOURCE,
                "targetBlank": True,
            }]
        panels.append(panel)
    controls = panel_common("", "text", 0, 4, 24, 2)
    controls.pop("datasource", None)
    controls["transparent"] = True
    controls["options"] = {"mode": "markdown"}
    panels.append(controls)

    changes = ", ".join(f"date '{start}'" for start, *_ in ENERGY_TARIFFS[1:]) or "NULL::date"
    daily_sql = f"""
SELECT to_char(d.day, 'DD.MM.YYYY') AS "День", d.day_kwh AS "кВт·ч",
       round(d.day_rub, 2) AS "Оценка ₽", d.day_rub / nullif(d.day_kwh, 0) AS "₽/кВт·ч",
       d.day_tier1_rub AS "Диапазон 1", d.day_tier2_rub AS "Диапазон 2", d.day_tier3_rub AS "Диапазон 3",
       concat_ws('; ', CASE d.day_source WHEN 1 THEN 'Оценка по остатку за двое суток'
            WHEN 2 THEN 'Суточный итог контроллера' WHEN 3 THEN 'Разность крайних показаний'
            ELSE CASE WHEN d.day_kwh IS NULL THEN 'Нет данных'
                      WHEN d.day = (now() AT TIME ZONE '{ENERGY_TIMEZONE}')::date THEN 'По сегодня' END
       END, CASE WHEN d.day_kwh IS NOT NULL AND d.day_rub IS NULL
                 THEN 'Тариф не задан' END) AS "Показания", d.day IN ({changes}) AS "Смена тарифа"
FROM ({energy_selected_days_sql()}) AS d
ORDER BY d.day"""
    daily = calendar_chart(
        "Расход и стоимость по дням", 6, daily_sql,
        "Столбцы показывают стоимость по тарифным диапазонам, линия — расход. "
        "Сутки отсчитываются по МСК. Для части суток расход считается между выбранными границами. "
        "Подсказка показывает источник восстановленных значений.",
    )
    panels.append(daily)

    monthly_sql = f"""
SELECT to_char(m.month, 'MM.YYYY') AS "Месяц", month_kwh AS "кВт·ч", round(month_rub, 2) AS "Оценка ₽",
       average_rate AS "₽/кВт·ч",
       concat_ws('; ', status, CASE WHEN month_kwh IS NOT NULL AND month_rub IS NULL
                                   THEN 'Тариф не задан' END) AS "Показания",
       m.month IN ({changes}) AS "Смена тарифа",
       CASE WHEN m.month = date_trunc('month', now() AT TIME ZONE '{ENERGY_TIMEZONE}')::date
            THEN 'по ' || to_char(now() AT TIME ZONE '{ENERGY_TIMEZONE}', 'DD.MM') END AS "По дату",
       tier1_rub AS "Диапазон 1", tier2_rub AS "Диапазон 2", tier3_rub AS "Диапазон 3"
FROM ({energy_monthly_history_sql()}) m ORDER BY m.month DESC"""
    month_panel_id = len(panels) + 1
    month_chart = calendar_chart(
        "Расход и стоимость по месяцам", 15, monthly_sql,
        "Период над графиком задаёт месяцы для графика и таблицы. "
        "Каждый закрытый месяц показан целиком, текущий — по сегодня по МСК.",
    )
    month_picker = Path(__file__).with_name("energy_month_picker.js").read_text(encoding="utf-8")
    month_chart["options"]["getOption"] = month_picker + "\n" + month_chart["options"]["getOption"]
    panels.append(month_chart)
    monthly_table = table(
        "Месяцы · расход и оценка", 0, 24, 13, 11, None,
        description="Те же месячные значения, начиная с последнего месяца.",
        field_config={
            "defaults": {"noValue": "—"},
            "overrides": [
                {"matcher": {"id": "byName", "options": field},
                 "properties": [
                     {"id": "custom.width", "value": width},
                     *([{"id": "decimals", "value": decimals}] if decimals is not None else []),
                 ]}
                for field, width, decimals in (
                    ("Месяц", 86, None), ("кВт·ч", 78, 2),
                    ("Оценка ₽", 98, 2), ("₽/кВт·ч", 87, 2),
                )
            ],
        },
    )
    reuse_panel_query(monthly_table, month_panel_id)
    monthly_table["transformations"] = [{
        "id": "filterFieldsByName", "options": {"include": {"names": [
            "Месяц", "кВт·ч", "Оценка ₽", "₽/кВт·ч", "Показания",
        ]}},
    }]
    panels.append(monthly_table)

    compare = panel_common("Сегодня и вчера · завершённые часы МСК", "barchart", 13, 24, 11, 11)
    compare["targets"] = [sql_target("A", energy_hour_sql(today_comparison=True), fmt="table")]
    compare["description"] = "Сравнение привязано к сегодняшней и вчерашней датам по МСК. Текущий неполный час сегодня исключён; вчера показаны все завершённые часы. Источник виден в легенде; оценка по средней мощности LM приблизительна. Пустой час — нет пригодных данных. Границы счётчика могут отклоняться до 10 минут."
    compare["fieldConfig"] = {"defaults": {"unit": "suffix: кВт·ч", "min": 0, "decimals": 1}}
    compare["options"] = {
        "xField": "Час МСК", "stacking": "none", "groupWidth": 0.82, "xTickLabelRotation": -45,
        "legend": {"showLegend": True, "placement": "bottom", "displayMode": "list"},
        "tooltip": {"mode": "multi", "sort": "none"},
    }
    panels.append(compare)
    panels.append(row("Технические показатели · мощность, напряжение и ток по фазам", 35))
    hourly = timeseries(
        "Расход по часам", 0, 36, 24, 7, energy_hour_sql(),
        unit="suffix: кВт·ч", description=(
            "Разность показаний у границ часа либо часовой итог контроллера. Если доступна только средняя мощность за полный час, оценка показана отдельным рядом."
        ), span_nulls_ms=False,
    )
    hourly["fieldConfig"]["defaults"]["custom"].update(
        {"drawStyle": "bars", "fillOpacity": 75, "spanNulls": False, "lineWidth": 0}
    )
    panels.append(hourly)

    y = 43
    diagnostic = (
        ("Активная P", "32/1/35", "suffix: Вт", 0),
        ("Реактивная Q", "32/1/36", "suffix: вар", 0),
        ("Полная S", "32/1/37", "suffix: ВА", 0),
        ("Коэффициент PF", "32/1/38", None, 2),
        ("Частота", "32/1/7", "hertz", 1),
    )
    for x, (title, ga, unit, decimals) in zip((0, 5, 10, 15, 20), diagnostic):
        panels.append(stat(
            title, x, y, 4 if x == 20 else 5, 4,
            f"""SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'""",
            unit=unit, decimals=decimals, graph_mode="none", color_mode="none",
        ))
    y += 4

    panels.append(
        timeseries(
            "Total P",
            0,
            y,
            24,
            8,
            _wide_avg_sql([("Total P", "32/1/35")]),
            unit="watt", archive_series=[("Total P", "32/1/35")],
            description="Активная мощность дома, Вт. Архив LM — средние за интервалы; исходные события показаны отдельно.",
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
    controls["options"]["content"] = (
        f"[Мощность по фазам](/grafana/d/cottage-energy/?${{__url_time_range}}&viewPanel={len(panels)})"
    )
    y += 8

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
    for x, (title, ga) in enumerate((
        ("Часовой регистр", "32/1/57"),
        ("Суточный регистр", "32/1/58"),
        ("Total AP energy", "32/1/39"),
    )):
        panels.append(stat(
            title, x * 8, y + 7, 8, 3,
            f"""SELECT cs.ts AS time, {CS_NUM} AS value
FROM current_state cs WHERE cs.house_id = 'house' AND {CS_JOIN} = '{ga}'""",
            unit="suffix: кВт·ч", decimals=2, graph_mode="none", color_mode="none",
            description=f"Последнее значение технического регистра {ga}, кВт·ч.",
        ))

    result = dashboard(
        "Cottage — Electricity", "cottage-energy", panels, ["cottage", "energy", "electricity"],
        refresh="1m",
    )
    result["timezone"] = ENERGY_TIMEZONE
    result["time"] = {"from": "now-29d/d", "to": "now"}
    result["templating"] = {"list": [{
        "name": "month_period", "label": "Период по месяцам", "type": "textbox", "hide": 2,
        "query": "rolling12", "current": {"text": "rolling12", "value": "rolling12"},
        "options": [], "skipUrlSync": False,
    }]}
    result["timepicker"] = energy_timepicker()
    result["annotations"]["list"].append({
        "name": "Изменение сельского тарифа", "hide": True,
        "enable": True, "iconColor": "orange",
        "datasource": DS,
        "target": {
            "refId": "Tariff", "rawQuery": True, "format": "table",
            "rawSql": f"""WITH {energy_tariffs_cte()}
SELECT since::timestamp AT TIME ZONE '{ENERGY_TIMEZONE}' AS time,
       format('Сельский тариф: %s / %s / %s ₽/кВт·ч', rate1, rate2, rate3) AS text
FROM tariffs WHERE $__timeFilter(since::timestamp AT TIME ZONE '{ENERGY_TIMEZONE}')""",
        },
    })
    # Append with new IDs so links and shared-query references remain stable.
    for panel in result["panels"]:
        if panel["gridPos"]["y"] >= 4:
            panel["gridPos"]["y"] += 4
    period_id = max(p["id"] for p in result["panels"]) + 1
    for i, (title, field, unit, x, width) in enumerate((
        ("Расход за период", "kwh", "suffix: кВт·ч", 8, 6),
        ("Сумма за период", "rub", "suffix: ₽", 14, 6),
        ("Сверка", "quality", "string", 20, 4),
        ("На начало", "meter_start", "suffix: кВт·ч", 0, 4),
        ("На конец", "meter_end", "suffix: кВт·ч", 4, 4),
    )):
        panel = stat(title, x, 4, width, 4,
                     energy_bill_sql() if i == 0 else None,
                     unit=unit, decimals=2, graph_mode="none", text_mode="value",
                     color_mode="none", no_value="Нет данных",
                     reduce_fields="/^" + field + "$/",
                     description="Период задаётся календарём справа вверху, по МСК. "
                     "Стоимость — оценка без долгов, перерасчётов и платежей. "
                     "Учитываются ставки и накопленный расход каждого месяца. "
                     "При пропусках полный итог не показывается. Для целого месяца выбирайте "
                     "от 00:00 первого числа до 00:00 первого числа следующего месяца.")
        panel["id"] = period_id + i
        panel["options"]["text"] = {"valueSize": 16 if field == "quality" else 26}
        if field in ("meter_start", "meter_end"):
            panel["options"]["text"]["valueSize"] = 22
            panel["description"] = (
                "Накопительное показание на границе выбранного периода по МСК. "
                "Берём последний замер до выбранного времени включительно, в полночь — ближайший, "
                "на смене месяца — строго до полуночи. Допуск 10 минут. "
                "Если конец периода в будущем, берём показание на текущий момент."
            )
        if i:
            reuse_panel_query(panel, period_id)
        result["panels"].append(panel)
    result["panels"].sort(key=lambda p: (p["gridPos"]["y"], p["gridPos"]["x"]))
    return result


# Explicit controller mapping: manage-warm-floors v3; missing vestibule air is intentional.
_CLIMATE_ROOMS = [
    ("Тамбур", None), ("Холл 1эт", "33/1/28"), ("Спальня 1эт", "33/1/4"),
    ("Гостиная", "33/1/7"), ("Гостиная", "33/1/7"), ("Кухня", "33/1/13"),
    ("Ванная 1эт", "33/1/10"), ("Холл 2эт", "33/1/25"), ("Гостевая", "33/1/34"),
    ("Настя", "33/1/22"), ("Тим", "33/1/19"), ("Ванная 2эт", "33/1/31"),
    ("Кабинет", "33/1/16"),
]


def _climate_zone_values():
    rows = []
    for (zone, floor, relay), (room, air) in zip(HEAT_ZONES, _CLIMATE_ROOMS):
        air_sql = f"'{air}'" if air else "NULL"
        rows.append(f"('{zone}', '{room}', '{floor}', '{floor.replace('1/3/', '1/6/')}', '{relay}', {air_sql})")
    return ",\n  ".join(rows)


def _climate_ga_rooms():
    result = dict((ga, room) for room, ga in AIR_TEMP[1:])
    result.update((ga, room) for room, ga in AIR_HUMIDITY[1:])
    for (_, floor, relay), (room, _) in zip(HEAT_ZONES, _CLIMATE_ROOMS):
        result.update({floor: room, relay: room})
    result.update({"1/3/9": "Серверная", "1/3/16": "Бытовка", "32/5/3": "Улица"})
    return result


def _climate_history_sql(series):
    cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in series)
    gas = ",".join(f"'{ga}'" for _, ga in series)
    return f"""SELECT $__timeGroupAlias(e.ts, $__interval), avg({NUM}) AS value,
CASE e.ga {cases} END AS metric
FROM events e WHERE e.house_id = 'house' AND e.ga IN ({gas})
AND $__timeFilter(e.ts)
GROUP BY 1, 3 ORDER BY 1, 3"""


def climate():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("История температуры воздуха", y))
    y += 1
    panels.append(
        timeseries(
            "Воздух в комнатах",
            0,
            y,
            16,
            11,
            _climate_history_sql(AIR_TEMP[1:]),
            unit="celsius", archive_series=AIR_TEMP[1:],
            description=(
                "Все Zigbee-датчики воздуха 33/1/*. "
                "Тамбура отдельного воздуха нет (только пол). Архив LM — средние за интервалы, отдельно от событий."
            ),
        )
    )
    panels.append(timeseries(
        "Улица — отдельная шкала", 16, y, 8, 11,
        _climate_history_sql(AIR_TEMP[:1]), unit="celsius", archive_series=AIR_TEMP[:1],
    ))
    y += 11

    panels.append(row("История влажности воздуха", y))
    y += 1
    panels.append(
        timeseries(
            "Влажность воздуха",
            0,
            y,
            16,
            11,
            _climate_history_sql(AIR_HUMIDITY),
            unit="humidity", archive_series=AIR_HUMIDITY,
            description="Все Zigbee humidity 33/1/* + улица 32/5/3. Архив LM — средние за интервалы, отдельно от событий.",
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
    WHEN '32/5/1' THEN 'Температура, °C'
    WHEN '32/5/2' THEN 'Ощущается, °C'
    WHEN '32/5/3' THEN 'Влажность, %'
    WHEN '32/5/4' THEN 'Давление, мм рт. ст.'
    WHEN '32/5/5' THEN 'Направление ветра'
    WHEN '32/5/6' THEN 'Ветер м/с'
    WHEN '32/5/7' THEN 'Порывы м/с'
    WHEN '32/5/8' THEN 'Описание'
    ELSE o.name
  END AS "Показатель",
  cs.value #>> '{{}}' AS "Значение",
  cs.ts AS "Обновлено"
FROM objects o
LEFT JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
WHERE o.house_id = 'house'
  AND o.ga IN ('32/5/1','32/5/2','32/5/3','32/5/4','32/5/5','32/5/6','32/5/7','32/5/8')
ORDER BY o.ga
""".strip(),
        )
    )
    y += 11

    panels.append(row("Тёплые полы: воздух, цель воздуха и температура пола", y))
    y += 1
    panels.append(
        table(
            "Зоны ТП: воздух, цель и пол",
            0,
            y,
            14,
            10,
            f"""
WITH zones(zone, room, floor_ga, setpoint_ga, relay_ga, air_ga) AS (
  VALUES {_climate_zone_values()}
)
SELECT z.zone AS "Зона", round(air.value::numeric, 2) AS "Воздух, °C",
       round(sp.value::numeric, 1) AS "Цель воздуха, °C",
       round(fl.value::numeric, 2) AS "Пол, °C",
       CASE WHEN lower(rel.value) IN ('true','t','1') THEN 'ВКЛ'
            WHEN lower(rel.value) IN ('false','f','0') THEN 'выкл'
            ELSE 'Нет данных' END AS "Реле"
FROM zones z
LEFT JOIN LATERAL (SELECT cs.value #>> '{{}}' AS value FROM current_state cs
  WHERE cs.house_id = 'house' AND {CS_JOIN} = z.air_ga) air ON true
LEFT JOIN LATERAL (SELECT cs.value #>> '{{}}' AS value FROM current_state cs
  WHERE cs.house_id = 'house' AND {CS_JOIN} = z.floor_ga) fl ON true
LEFT JOIN LATERAL (SELECT cs.value #>> '{{}}' AS value FROM current_state cs
  WHERE cs.house_id = 'house' AND {CS_JOIN} = z.setpoint_ga) sp ON true
LEFT JOIN LATERAL (SELECT cs.value #>> '{{}}' AS value FROM current_state cs
  WHERE cs.house_id = 'house' AND {CS_JOIN} = z.relay_ga) rel ON true
WHERE z.room IN (${{climate_room:sqlstring}})
ORDER BY z.zone
""".strip(),
            description=(
                "ВКЛ/выкл — подтверждённое состояние реле; отсутствие данных не означает выключение. "
                "Пол — температура В ПЛЁНКЕ ПОЛА (1/3/*), не воздух в комнате. "
                "Цель воздуха — уставка (1/6/*). Контроллер умеет резервное регулирование по полу; режим отдельной зоны не публикуется."
            ),
        )
    )
    panels.append(
        timeseries(
            "Температура пола — история",
            14,
            y,
            10,
            10,
            _climate_history_sql([(name, ga) for name, ga, _ in HEAT_ZONES]),
            unit="celsius", archive_series=[(name, ga) for name, ga, _ in HEAT_ZONES],
            description=(
                "Все зоны ТП из manage_warm_floor (1/3/*), не только комнаты с картой. "
                "В т.ч. тамбур, холлы, ванные, кабинет, гостевая. "
                "Архив LM — средние за интервалы, отдельно от событий."
            ),
        )
    )
    floor_defaults = panels[-1]["fieldConfig"]["defaults"]
    floor_defaults["custom"]["thresholdsStyle"] = {"mode": "line"}
    floor_defaults["thresholds"] = {
        "mode": "absolute",
        "steps": [{"color": "transparent", "value": None},
                  {"color": "semi-dark-red", "value": 28}],
    }
    y += 10

    relay_rooms = ", ".join(
        f"('{relay}', '{room}')"
        for (_, _, relay), (room, _) in zip(HEAT_ZONES, _CLIMATE_ROOMS)
    )
    panels.append(heat_tiles(
        "Реле зон сейчас", 0, y, 24, 5,
        room_filter=f"AND o.ga IN (SELECT ga FROM (VALUES {relay_rooms}) rooms(ga, room) "
                    "WHERE room IN (${climate_room:sqlstring}))",
    ))
    y += 5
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
            selected_rooms=True,
        )
    )

    y += 12
    panels.append(table(
        "Места измерения без управляемого реле", 0, y, 12, 7,
        """SELECT v.room AS "Место", cs.value #>> '{}' AS "Пол, °C", cs.ts AS "Обновлено"
FROM (VALUES ('Серверная', '1/3/9'), ('Бытовка', '1/3/16')) v(room, ga)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND replace(cs.ga, '-', '/') = v.ga
WHERE v.room IN (${climate_room:sqlstring}) ORDER BY v.room""",
        description="Отдельные измерения пола: в карте контроллера нет управляемых зон для этих адресов.",
    ))
    panels.append(table(
        "Управление и диагностика контроллера", 12, y, 12, 7,
        """SELECT o.name AS "Показатель", cs.value #>> '{}' AS "Значение", cs.ts AS "Обновлено"
FROM objects o LEFT JOIN current_state cs
ON cs.house_id = o.house_id AND replace(cs.ga, '-', '/') = o.ga
WHERE o.house_id = 'house' AND o.ga IN ('1/7/1','34/1/1','34/1/2','34/1/3','34/1/4','34/1/5')
ORDER BY o.ga""",
        description="Режимы Zigbee/fallback публикуются суммарно, без привязки к зоне; по свежести снимка датчика режим не вычисляем.",
    ))
    # Apply room selection to raw and archive series, including relay history.
    ga_rooms = _climate_ga_rooms()
    allowed = "SELECT ga FROM (VALUES " + ",".join(
        f"('{ga}','{room}')" for ga, room in ga_rooms.items()
    ) + ") selected(ga, room) WHERE room IN (${climate_room:sqlstring})"
    for panel in panels:
        if panel.get("type") not in ("timeseries", "state-timeline") or panel["title"].startswith("Улица"):
            continue
        for target in panel.get("targets", []):
            sql = target["rawSql"]
            for alias in ("e", "a"):
                sql = sql.replace(f"{alias}.house_id = 'house'", f"{alias}.house_id = 'house' AND {alias}.ga IN ({allowed})")
            target["rawSql"] = sql

    result = dashboard(
        "Cottage — Climate",
        "cottage-climate",
        panels,
        ["cottage", "climate", "temperature"],
    )
    # dashboard() normalizes IDs; retain the original eleven panel URLs.
    stable_id = 0
    for panel in result["panels"]:
        if panel["title"] == "Улица — отдельная шкала":
            panel["id"] = 1001
        elif panel["title"] == "Реле зон сейчас":
            panel["id"] = 1002
        else:
            stable_id += 1
            panel["id"] = stable_id
    # Keep stable IDs while placing all current readings before the histories.
    current_titles = ["Зоны ТП: воздух, цель и пол", "Реле зон сейчас", "Погода сейчас",
                      "Места измерения без управляемого реле", "Управление и диагностика контроллера"]
    current_layout = {
        "Зоны ТП: воздух, цель и пол": (12, 0, 12, 15),
        "Реле зон сейчас": (0, 15, 24, 5),
        "Погода сейчас": (0, 20, 12, 10),
        "Управление и диагностика контроллера": (12, 20, 12, 10),
        "Места измерения без управляемого реле": (0, 30, 12, 4),
    }
    for title, (x, y, w, h) in current_layout.items():
        panel = next(p for p in result["panels"] if p["title"] == title)
        panel["gridPos"].update(x=x, y=y, w=w, h=h)
    current_y = 34
    result["panels"] = [p for p in result["panels"] if p["type"] != "text"]
    historical = [p for p in result["panels"] if p["title"] not in current_titles]
    groups = {}
    for panel in historical:
        groups.setdefault(panel["gridPos"]["y"], []).append(panel)
    for old_y, group in sorted(groups.items()):
        height = max(p["gridPos"]["h"] for p in group)
        for panel in group:
            panel["gridPos"]["y"] = current_y
        current_y += height
    readings = ",".join(
        f"('{room}', '{ga}', '{kind}')"
        for kind, series in (("Воздух, °C", AIR_TEMP[1:]), ("Влажность, %", AIR_HUMIDITY[1:]))
        for room, ga in series
    )
    result["panels"].append(table(
        "Воздух сейчас — все датчики", 0, 0, 12, 15,
        f"""SELECT v.room AS "Комната",
  max(CASE WHEN v.kind = 'Воздух, °C' AND jsonb_typeof(cs.value) = 'number'
      THEN (cs.value #>> '{{}}')::numeric END) AS "Воздух, °C",
  max(CASE WHEN v.kind = 'Влажность, %' AND jsonb_typeof(cs.value) = 'number'
      THEN (cs.value #>> '{{}}')::numeric END) AS "Влажность, %"
FROM (VALUES {readings}) v(room, ga, kind)
LEFT JOIN current_state cs ON cs.house_id = 'house' AND {CS_JOIN} = v.ga
WHERE v.room IN (${{climate_room:sqlstring}}) GROUP BY v.room ORDER BY v.room""",
        description="Последние значения всех комнат. Снимок сервера может обновляться опросом и не подтверждает связь с Zigbee. Пустое значение означает отсутствие показаний.",
        field_config={"defaults": {"noValue": "Нет данных", "decimals": 1}},
    ))
    result["panels"][-1]["id"] = 1003
    for panel in result["panels"]:
        if panel["type"] == "table":
            panel["options"] = {"cellHeight": "sm", "showHeader": True}
        if panel["title"] == "Зоны ТП: воздух, цель и пол":
            panel["fieldConfig"] = {"defaults": {"noValue": "—"}, "overrides": [
                {"matcher": {"id": "byName", "options": name},
                 "properties": [{"id": "custom.width", "value": width},
                                {"id": "displayName", "value": label}]}
                for name, label, width in (
                    ("Зона", "Зона", 100), ("Воздух, °C", "Воздух °C", 82),
                    ("Цель воздуха, °C", "Цель °C", 75), ("Пол, °C", "Пол °C", 75), ("Реле", "Реле", 65))
            ]}
        if panel["title"] in ("Погода сейчас", "Управление и диагностика контроллера",
                              "Места измерения без управляемого реле"):
            panel["transformations"] = [{"id": "organize", "options": {"excludeByName": {"Обновлено": True}}}]

    result["panels"].sort(key=lambda p: (p["gridPos"]["y"], p["gridPos"]["x"]))
    rooms = sorted(set(_climate_ga_rooms().values()))
    result["templating"] = {"list": [{
        "name": "climate_room", "label": "Комната", "type": "custom",
        "query": ",".join(rooms), "multi": True, "includeAll": True,
        "current": {"text": "All", "value": "$__all"},
        "options": [{"text": name, "value": name, "selected": False} for name in rooms],
    }]}
    return result


def _light_hours_sql(rooms: list[tuple[str, str]]) -> str:
    cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in rooms)
    return f"""WITH {_light_state_ctes(rooms)}, durations AS (
  SELECT ga, state, extract(epoch FROM (
    lead(ts, 1, (SELECT hi FROM bounds)) OVER (PARTITION BY ga ORDER BY ts) - ts
  )) AS seconds FROM states
)
SELECT CASE ga {cases} END AS room,
       CASE WHEN coalesce(sum(seconds) FILTER (WHERE state IS NULL), 0) = 0
            AND (SELECT hi > lo FROM bounds)
            THEN coalesce(sum(seconds) FILTER (WHERE state = 1), 0) END AS seconds,
       CASE WHEN coalesce(sum(seconds) FILTER (WHERE state IS NOT NULL), 0) > 0
            THEN coalesce(sum(seconds) FILTER (WHERE state = 1), 0) END AS known_on_seconds,
       coalesce(sum(seconds) FILTER (WHERE state IS NULL), 0) AS unknown_seconds
FROM durations GROUP BY ga ORDER BY seconds DESC NULLS LAST, room"""


def _light_duration_display_sql(rooms: list[tuple[str, str]]) -> str:
    # Explicit hours/minutes preserve the selected window even beyond one day.
    fields = ["seconds", "known_on_seconds", "unknown_seconds"]
    display = ",\n".join(
        f"CASE WHEN {field} IS NOT NULL THEN floor({field}/3600)::text || ' ч ' || "
        f"floor(mod({field},3600)/60)::text || ' мин' END AS {field}"
        for field in fields
    )
    return f"SELECT room, {display} FROM ({_light_hours_sql(rooms)}) totals ORDER BY totals.seconds DESC NULLS LAST, room"


def lights():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Сейчас", y))
    y += 1
    panels.append(light_tiles("1 этаж", 0, y, 12, 7, LIGHTS_1F, cols=5))
    panels.append(light_tiles("2 этаж", 12, y, 12, 7, LIGHTS_2F, cols=4))
    panels.append(light_tiles("Улица", 0, y + 7, 24, 4, LIGHTS_OUT, cols=3))
    y += 11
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
            "Время горения по комнатам",
            0,
            y,
            24,
            10,
            _light_duration_display_sql(LIGHTS_1F + LIGHTS_2F + LIGHTS_OUT),
            description=(
                "Суммарное время в состоянии ON за выбранный период. "
                "Считается по событиям 1/2/*, состояние на начало периода учитывается. "
                "Время показано в часах и минутах; пустой итог означает неполную историю. "
                "Подтверждённое время включения учитывает только участки с показаниями; "
                "«Без показаний» показывает длительность пробелов истории."
            ),
            field_config={
                "defaults": {"decimals": 0, "noValue": "Нет полной истории"},
                "overrides": [{"matcher": {"id": "byName", "options": field},
                               "properties": [{"id": "displayName", "value": label}]}
                              for field, label in [("room", "Комната"),
                                                   ("seconds", "Горело за период"),
                                                   ("known_on_seconds", "Подтверждено включение"),
                                                   ("unknown_seconds", "Без показаний")]],
            },
        )
    )
    # Native dashboard links provide navigation; preserve existing panel URLs.
    panels = panels[1:]
    for panel in panels:
        panel["gridPos"]["y"] -= 2
    result = dashboard(
        "Cottage — Lights",
        "cottage-lights",
        panels,
        ["cottage", "lights"],
    )

    # dashboard() renumbers sequentially; reserve the removed navigation ID.
    for panel in result["panels"]:
        panel["id"] += 1
    return result


def batteries():
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0
    panels.append(nav_panel(y))
    y += 2
    panels.append(row("Заряд батареек Zigbee", y))
    y += 1

    # Keep the sensor_N identifier from the MQTT topic, not the KNX GA suffix.
    mqtt_source = (Path(__file__).resolve().parents[3] / "cm-client/scripts/mqtt_listen.lua").read_text(encoding="utf-8")
    sensor_numbers = {ga: number for number, ga in re.findall(
        r"\['zigbee2mqtt/sensor_(\d+)_[^']+'\]\s*=\s*\{[^\n}]*\bbattery\s*=\s*\"([^\"]+)\"",
        mqtt_source,
    )}
    battery_names = [(f"{name} ({sensor_numbers[ga]})", ga) for name, ga in BATTERIES]
    battery_names.append(("Датчик движения (1)", "32/7/15"))
    name_cases = " ".join(f"WHEN '{ga}' THEN '{name}'" for name, ga in battery_names)
    battery_name = f"CASE o.ga {name_cases} ELSE replace(replace(o.name, 'zb_sensor_', ''), '_battery', '') END"

    # One colored table
    panels.append(
        table(
            "Батарейки",
            0,
            y,
            24,
            15,
            f"""
SELECT
  {battery_name} AS "Устройство",
  CASE WHEN jsonb_typeof(cs.value) = 'number'
       THEN round((cs.value #>> '{{}}')::numeric, 0) END AS "Заряд, %",
  CASE WHEN jsonb_typeof(cs.value) != 'number' OR cs.value IS NULL THEN 'red|Нет данных'
       ELSE CASE
         WHEN last_event.ts IS NULL OR last_event.ts < now() - interval '24 hours'
              OR last_event.ts > now() THEN 'red|'
         WHEN (cs.value #>> '{{}}')::numeric < 20 THEN 'red|'
         WHEN (cs.value #>> '{{}}')::numeric < 50 THEN 'yellow|'
         ELSE 'green|' END || round((cs.value #>> '{{}}')::numeric, 0)::text || ' %'
       END AS "Заряд",
  CASE WHEN last_event.ts >= now() - interval '24 hours' AND last_event.ts <= now()
       THEN 'Свежие данные' ELSE 'Нет свежих данных' END AS "Свежесть KNX",
  cs.ts AS "Снимок обновлён",
  round(extract(epoch FROM (now() - last_event.ts)) / 3600, 1) AS "Часов без события KNX",
  CASE WHEN last_event.ts IS NULL THEN 'red|Нет данных'
       ELSE CASE WHEN last_event.ts < now() - interval '24 hours' OR last_event.ts > now()
                 THEN 'red|' ELSE '' END
         || to_char(last_event.ts AT TIME ZONE 'Europe/Moscow', 'DD.MM.YYYY HH24:MI')
       END AS "Последнее событие KNX"
FROM objects o
LEFT JOIN current_state cs ON cs.house_id = o.house_id AND {CS_JOIN} = o.ga
LEFT JOIN LATERAL (
  SELECT e.ts FROM events e
  WHERE e.house_id = o.house_id AND e.ga = o.ga
    AND e.type IN ('knx.groupwrite', 'knx.groupresponse')
    AND jsonb_typeof(e.value) = 'number'
  ORDER BY e.ts DESC LIMIT 1
) last_event ON true
WHERE o.house_id = 'house'
  AND o.tags LIKE '%battery%'
ORDER BY "Заряд, %" ASC NULLS LAST, "Устройство"
""".strip(),
            description=(
                "🟢 ≥50% · 🟡 20–49% · 🔴 <20%. "
                "При отсутствии числового события KNX за последние 24 часа заряд и дата красные независимо от процента. Время — последнее числовое событие KNX от Logic Machine; "
                "«Часов без события KNX» показывает давность значения; снимок может обновляться опросом. Пустой заряд — нет данных, 0% — измеренный ноль. Событие не подтверждает связь с самим Zigbee-датчиком. Время указано по Москве."
            ),
            field_config={
                "defaults": {"noValue": "Нет данных", "color": {"mode": "fixed", "fixedColor": "#d8d9da"}},
                "overrides": [
                    {
                        "matcher": {"id": "byName", "options": name},
                        "properties": [
                            {"id": "displayName", "value": label},
                            {"id": "custom.width", "value": width},
                            {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                            # A per-cell prefix carries the SQL freshness decision;
                            # native regex mappings strip it and colour the value.
                            {"id": "mappings", "value": [
                                {"type": "regex", "options": {
                                    "pattern": "^" + color + r"\|(.*)$",
                                    "result": {"text": "$1", "color": color},
                                }} for color in ("red", "yellow", "green")
                            ]},
                        ],
                    }
                    for name, label, width in (
                        ("Заряд", "Заряд", 160),
                        ("Последнее событие KNX", "Последнее показание", 250),
                    )
                ],
            },
        )
    )

    y += 15
    panels.append(
        timeseries(
            "Заряд выбранного устройства",
            0,
            y,
            24,
            9,
            """SELECT e.ts AS time, (e.value #>> '{}')::numeric AS value
FROM events e
WHERE e.house_id = 'house' AND e.ga = ${battery:sqlstring}
  AND jsonb_typeof(e.value) = 'number' AND $__timeFilter(e.ts)
ORDER BY e.ts""",
            unit="percent",
            description="Числовые события выбранного устройства за выбранный период. Заряд меняется редко: отсутствие точек за короткий период не означает отсутствие текущего значения; оно показано в таблице выше.",
        )
    )

    result = dashboard(
        "Cottage — Batteries",
        "cottage-batteries",
        panels,
        ["cottage", "batteries"],
        refresh="1m",
    )
    battery_table = next(p for p in result["panels"] if p["type"] == "table")
    battery_table["options"] = {"cellHeight": "sm", "showHeader": True}
    battery_table["transformations"] = [{"id": "organize", "options": {
        "excludeByName": {"Часов без события KNX": True, "Снимок обновлён": True,
                          "Заряд, %": True, "Свежесть KNX": True},
    }}]
    battery_table["fieldConfig"]["overrides"].append({
        "matcher": {"id": "byName", "options": "Снимок обновлён"},
        "properties": [{"id": "unit", "value": "time:DD.MM.YYYY HH:mm"}],
    })
    result["time"] = {"from": "now-30d", "to": "now"}
    result["panels"][-1]["id"] = 5  # Preserve existing history panel links.
    result["panels"] = [p for p in result["panels"] if p["type"] != "text"]
    for panel in result["panels"]:
        panel["gridPos"]["y"] -= 2
    result["templating"] = {"list": [{
        "name": "battery", "label": "Устройство", "type": "query",
        "datasource": DS, "refresh": 1, "multi": False, "includeAll": False,
        "query": f"SELECT {battery_name} AS __text, o.ga AS __value FROM objects o "
                 "WHERE o.house_id = 'house' AND o.tags LIKE '%battery%' ORDER BY __text",
        "current": {"text": next(name for name, ga in battery_names if ga == "33/1/3"), "value": "33/1/3"},
        "options": [], "skipUrlSync": False,
    }]}
    return result


LOAD_THRESHOLDS = {
    "mode": "absolute",
    "steps": [
        {"color": "semi-dark-green", "value": None},
        {"color": "semi-dark-yellow", "value": 1.0},
        {"color": "orange", "value": 1.5},
        {"color": "semi-dark-red", "value": 2.0},
    ],
}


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

    for column, (name, ga) in enumerate((
        ("load1", "34/1/6"), ("load5", "34/1/7"), ("load15", "34/1/8"),
    )):
        description = ("Последнее измерение за 15 минут, независимо от выбранного периода. "
                       "Loadavg — среднее число задач, не процент загрузки CPU.")
        if name == "load15":
            description += " Предупреждение в Telegram при load15 > 2,0 в течение 10 минут."
        current = stat(
            "load15 · порог 2,0" if name == "load15" else name,
            column * 8, y, 8, 3,
            f"""SELECT (
  SELECT {NUM} FROM events e
  WHERE e.house_id = 'house' AND e.ga = '{ga}'
    AND jsonb_typeof(e.value) = 'number'
    AND e.ts BETWEEN now() - interval '15 minutes' AND now()
  ORDER BY e.ts DESC LIMIT 1
) AS value""",
            decimals=2, graph_mode="none", text_mode="value",
            no_value="Нет свежих измерений",
            mappings=[{"type": "special", "options": {"match": "null",
                       "result": {"text": "Нет свежих измерений", "color": "orange"}}}],
            description=description,
        )
        current["fieldConfig"]["defaults"]["thresholds"] = LOAD_THRESHOLDS
        current["options"]["text"] = {"valueSize": 80}
        panels.append(current)
    y += 3
    ts = timeseries(
        "Loadavg LM (1 / 5 / 15 мин)", 0, y, 24, 8,
        f"""
SELECT
  $__timeGroupAlias(e.ts, $__interval),
  avg({NUM}) FILTER (WHERE e.ga = '34/1/6') AS "load1",
  avg({NUM}) FILTER (WHERE e.ga = '34/1/7') AS "load5",
  avg({NUM}) FILTER (WHERE e.ga = '34/1/8') AS "load15"
FROM events e
WHERE e.house_id = 'house'
  AND e.ga IN ('34/1/6','34/1/7','34/1/8')
  AND jsonb_typeof(e.value) = 'number'
  AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip(),
        description="Три интервала усреднения за выбранный период. Линия 2,0 — порог предупреждения для load15.",
    )
    ts["fieldConfig"]["defaults"]["thresholds"] = {
        "mode": "absolute", "steps": [{"color": "transparent", "value": None}, {"color": "orange", "value": 2.0}]
    }
    ts["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "dashed"}
    ts["options"]["legend"]["calcs"] = ["lastNotNull"]
    panels.append(ts)
    y += 8

    panels.append(row("По дням (MSK)", y))
    y += 1
    panels.append(
        table(
            "Суточная нагрузка за последние 14 дней", 0, y, 24, 12,
            f"""
WITH bounds AS NOT MATERIALIZED (
  SELECT (now() AT TIME ZONE 'Europe/Moscow')::date AS today
), measurements AS (
  SELECT (e.ts AT TIME ZONE 'Europe/Moscow')::date AS day, e.ga, {NUM} AS v
  FROM events e CROSS JOIN bounds b
  WHERE e.house_id = 'house' AND e.ga IN ('34/1/6','34/1/7','34/1/8')
    AND jsonb_typeof(e.value) = 'number'
    AND e.ts >= (b.today - 13)::timestamp AT TIME ZONE 'Europe/Moscow'
    AND e.ts <= now()
), stats AS (
  SELECT day, ga, count(v) AS n, round(avg(v)::numeric, 3) AS avg,
         round(percentile_cont(0.5) WITHIN GROUP (ORDER BY v)::numeric, 3) AS p50,
         round(percentile_cont(0.95) WITHIN GROUP (ORDER BY v)::numeric, 3) AS p95,
         round(max(v)::numeric, 3) AS max
  FROM measurements GROUP BY day, ga
)
SELECT to_char(b.today - days.ago, 'DD.MM.YYYY') AS "Дата", metric.name AS "Метрика",
       coalesce(s.n, 0) AS "Замеров", s.avg AS "Средняя", s.p50, s.p95, s.max AS "Максимум",
       CASE WHEN s.n IS NULL THEN 'Нет данных' WHEN days.ago = 0 THEN 'Неполные сутки' END AS "Примечание"
FROM bounds b CROSS JOIN generate_series(0, 13) AS days(ago)
CROSS JOIN (VALUES ('34/1/6','load1',1),('34/1/7','load5',2),('34/1/8','load15',3)) metric(ga,name,pos)
LEFT JOIN stats s ON s.day = b.today - days.ago AND s.ga = metric.ga
ORDER BY days.ago, metric.pos
""".strip(),
            description="14 календарных дат по Москве, включая сегодня, независимо от выбранного периода. Средняя, медиана, 95-й процентиль и максимум по полученным измерениям; это loadavg, не проценты. Отсутствие замеров показано отдельно, полнота прошлых суток не гарантируется.",
            field_config={"defaults": {"noValue": "—"},
                          "overrides": _load_num_overrides(["Средняя", "p50", "p95", "Максимум"])},
        )
    )

    result = dashboard(
        "Cottage — LM Load",
        "cottage-lm-load",
        panels,
        ["cottage", "load", "logicmachine"],
        refresh="1m",
    )
    # Keep the original links to the three current readings, history and daily table.
    for panel, panel_id in zip(panels, (1, 2, 3, 4, 5, 8, 9, 10)):
        panel["id"] = panel_id
    result["panels"] = panels[1:]
    for panel in result["panels"]:
        panel["gridPos"]["y"] -= 2
    daily_table = next(p for p in panels if p["type"] == "table")
    daily_table["options"] = {"cellHeight": "sm", "showHeader": True}
    daily_table["fieldConfig"]["overrides"].extend(
        {"matcher": {"id": "byName", "options": name},
         "properties": [{"id": "custom.width", "value": width}]}
        for name, width in (("Дата", 110), ("Метрика", 80), ("Замеров", 90),
            ("Средняя", 90), ("p50", 75), ("p95", 75), ("Максимум", 100), ("Примечание", 170))
    )
    result["timezone"] = "Europe/Moscow"
    return result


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
    ("Мощность", "35/1/20", "suffix:Вт", 0),
    ("Ток", "35/1/21", "suffix:А", 2),
    ("Напряжение", "35/1/22", "suffix:В", 2),
    ("Энергия", "35/1/23", "suffix:кВт·ч", 2),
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
  SELECT max(m.ts) FROM unnest(ARRAY[{gas}]) g(ga)
  CROSS JOIN LATERAL (
    SELECT e.ts, e.value FROM events e
    WHERE e.house_id = 'house' AND e.ga = g.ga AND e.ts <= now()
    ORDER BY e.ts DESC LIMIT 1
  ) m
  WHERE CASE WHEN jsonb_typeof(m.value) = 'number'
             THEN (m.value #>> '{{}}')::double precision >= 0 ELSE false END
    AND NOT EXISTS (
      SELECT 1 FROM (
        SELECT e.ts, e.value FROM events e WHERE e.house_id = 'house'
          AND e.ga = '35/1/1' AND e.ts <= now() ORDER BY e.ts DESC LIMIT 1
      ) availability WHERE lower(availability.value #>> '{{}}') IN ('false','f','0')
        AND availability.ts >= m.ts
    )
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
      SELECT CASE WHEN {NUM} < 0 THEN NULL ELSE {value_expr} END
      FROM events e
      WHERE e.house_id = 'house' AND e.ga = '{ga}' AND e.ts <= now()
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
      WHERE e.house_id = 'house' AND e.ga = '35/1/9' AND e.ts <= now()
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
  WHERE e.house_id = 'house' AND e.ga = '{ga}' AND e.ts <= now()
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
    """Bounded per-GA scans; all host GAs use skip-unchanged publishing.

    A current snapshot never establishes earlier values. Boundary lookup includes
    its timestamp condition before LIMIT, so a future snapshot cannot seed history.
    """
    expr_by_ga = expr_by_ga or {}
    avgs = ",\n  ".join(
        f'CASE WHEN bool_or({NUM} < 0) FILTER (WHERE e.ga = \'{ga}\') THEN NULL ELSE avg(CASE WHEN {NUM} >= 0 THEN {expr_by_ga.get(ga, NUM)} END) FILTER (WHERE e.ga = \'{ga}\') END AS "{alias}"'
        for ga, alias in series
    )
    gas = ",".join(f"'{ga}'" for ga, _ in series)
    sparse = gas
    return f"""
WITH bounds AS NOT MATERIALIZED (
  SELECT $__timeFrom()::timestamptz AS t0, $__timeTo()::timestamptz AS t1
),
in_range AS (
  SELECT e.ts, g.ga, e.value FROM bounds b CROSS JOIN unnest(ARRAY[{gas}]) g(ga)
  CROSS JOIN LATERAL (
    SELECT e.ts,e.value FROM events e
    WHERE e.house_id = 'house' AND e.ga = g.ga AND e.ts >= b.t0 AND e.ts <= b.t1
  ) e
),
last_before AS (
  SELECT b.t0 AS ts,g.ga,z.value FROM bounds b CROSS JOIN unnest(ARRAY[{sparse}]) g(ga)
  CROSS JOIN LATERAL (
    SELECT v.ts,v.value FROM (
      (SELECT e.ts,e.value FROM events e WHERE e.house_id='house' AND e.ga=g.ga
       AND e.ts < b.t0 ORDER BY e.ts DESC LIMIT 1)
      UNION ALL
      (SELECT cs.ts,cs.value FROM current_state cs WHERE cs.house_id='house'
       AND replace(cs.ga,'-','/')=g.ga AND cs.ts < b.t0 ORDER BY cs.ts DESC LIMIT 1)
    ) v ORDER BY v.ts DESC LIMIT 1
  ) z WHERE EXISTS (
      SELECT 1 FROM unnest(ARRAY['35/1/2','35/1/3','35/1/4','35/1/8','35/1/10']) h(ga)
      CROSS JOIN LATERAL (SELECT e.ts,e.value FROM events e
        WHERE e.house_id='house' AND e.ga=h.ga AND e.ts <= b.t0
        ORDER BY e.ts DESC LIMIT 1) heartbeat
      WHERE heartbeat.ts > b.t0 - interval '3 minutes'
        AND (heartbeat.value #>> '{{}}')::double precision >= 0
    )
    AND NOT EXISTS (SELECT 1 FROM events offline WHERE offline.house_id='house'
      AND offline.ga='35/1/1' AND offline.ts > z.ts AND offline.ts <= b.t0
      AND lower(offline.value #>> '{{}}') IN ('false','f','0'))
),
last_at_end AS (
  SELECT b.t1 AS ts,g.ga,z.value FROM bounds b CROSS JOIN unnest(ARRAY[{sparse}]) g(ga)
  CROSS JOIN LATERAL (
    SELECT v.ts,v.value FROM (
      (SELECT e.ts,e.value FROM events e WHERE e.house_id='house' AND e.ga=g.ga
       AND e.ts <= b.t1 ORDER BY e.ts DESC LIMIT 1)
      UNION ALL
      (SELECT cs.ts,cs.value FROM current_state cs WHERE cs.house_id='house'
       AND replace(cs.ga,'-','/')=g.ga AND cs.ts <= b.t1 ORDER BY cs.ts DESC LIMIT 1)
    ) v ORDER BY v.ts DESC LIMIT 1
  ) z WHERE EXISTS (
      SELECT 1 FROM unnest(ARRAY['35/1/2','35/1/3','35/1/4','35/1/8','35/1/10']) h(ga)
      CROSS JOIN LATERAL (SELECT e.ts,e.value FROM events e
        WHERE e.house_id='house' AND e.ga=h.ga AND e.ts <= b.t1
        ORDER BY e.ts DESC LIMIT 1) heartbeat
      WHERE heartbeat.ts > b.t1 - interval '3 minutes'
        AND (heartbeat.value #>> '{{}}')::double precision >= 0
    )
    AND NOT EXISTS (SELECT 1 FROM events offline WHERE offline.house_id='house'
      AND offline.ga='35/1/1' AND offline.ts > z.ts AND offline.ts <= b.t1
      AND lower(offline.value #>> '{{}}') IN ('false','f','0'))
)
, measured AS (
  SELECT $__timeGroupAlias(e.ts, $__interval), e.ga,
    CASE WHEN bool_or({NUM} < 0) THEN -1
         ELSE (array_agg({NUM} ORDER BY e.ts DESC))[1] END AS value
  FROM (
  SELECT * FROM in_range UNION ALL SELECT * FROM last_before UNION ALL SELECT * FROM last_at_end
  UNION ALL
  SELECT offline.ts, g.ga, '-1'::jsonb FROM bounds b
  CROSS JOIN unnest(ARRAY[{sparse}]) g(ga)
  JOIN events offline ON offline.house_id='house' AND offline.ga='35/1/1'
    AND offline.ts >= b.t0 AND offline.ts <= b.t1
    AND lower(offline.value #>> '{{}}') IN ('false','f','0')
  ) e GROUP BY 1,2
), grid AS (
  SELECT t.time, g.ga, m.value
  FROM (SELECT DISTINCT time FROM measured) t
  CROSS JOIN unnest(ARRAY[{gas}]) g(ga)
  LEFT JOIN measured m ON m.time=t.time AND m.ga=g.ga
), segments AS (
  SELECT *, count(value) OVER (PARTITION BY ga ORDER BY time) AS segment
  FROM grid
), held AS (
  SELECT time, ga, to_jsonb(max(value) OVER (PARTITION BY ga,segment)) AS value
  FROM segments
)
SELECT e.time AS time,
  {avgs}
FROM held e GROUP BY e.time ORDER BY e.time
""".strip()


def _ai_plug_history_sql(series: list[tuple[str, str]]) -> str:
    """Only measured event timestamps: snapshots cannot establish past coverage."""
    gas = ",".join(f"'{ga}'" for ga, _ in series)
    fields = ",\n  ".join(
        f"avg({NUM}) FILTER (WHERE e.ga = '{ga}') AS \"{alias}\""
        for ga, alias in series
    )
    return f"""
SELECT $__timeGroupAlias(e.ts, $__interval),
  {fields}
FROM events e
WHERE e.house_id = 'house' AND e.ts <= now()
  AND ((e.device_id = 'lm-main' AND e.type IN ('knx.groupwrite', 'knx.groupresponse'))
    OR (e.device_id = 'zigbee2mqtt-archive' AND e.type = 'zigbee.report'
        AND e.raw_json->>'archive_source' = 'iot-gw-zigbee2mqtt-log'))
  AND CASE WHEN jsonb_typeof(e.value) = 'number'
           THEN (e.value #>> '{{}}')::numeric >= 0 ELSE false END AND e.ga IN ({gas}) AND $__timeFilter(e.ts)
GROUP BY 1 ORDER BY 1
""".strip()


def _ai_plug_latest_sql(ga: str) -> str:
    """Keep the reading numeric. The inspector also exposes the source value and time."""
    return f"""
SELECT CASE WHEN c.last_ts IS NULL THEN NULL
            WHEN c.is_stale THEN -1
            ELSE (c.last_value #>> '{{}}')::double precision END AS value,
       (c.last_value #>> '{{}}')::double precision AS "Последнее показание",
       c.last_ts AS "Время измерения"
FROM ({AI_PLUG_FRESHNESS_SQL}) c
WHERE c.ga = '{ga}'
""".strip()


def _ai_plug_daily_sql() -> str:
    """Observed positive counter deltas, never extrapolated to a complete day."""
    return f"""
WITH samples AS (
  SELECT e.ts, {NUM} AS val,
    lag({NUM}) OVER (ORDER BY e.ts) AS prev_v,
    lag(e.ts) OVER (ORDER BY e.ts) AS prev_ts
  FROM events e
  WHERE e.house_id = 'house' AND e.ts <= now()
  AND ((e.device_id = 'lm-main' AND e.type IN ('knx.groupwrite', 'knx.groupresponse'))
    OR (e.device_id = 'zigbee2mqtt-archive' AND e.type = 'zigbee.report'
        AND e.raw_json->>'archive_source' = 'iot-gw-zigbee2mqtt-log'))
  AND CASE WHEN jsonb_typeof(e.value) = 'number'
           THEN (e.value #>> '{{}}')::numeric >= 0 ELSE false END AND e.ga = '35/1/23'
    AND $__timeFilter(e.ts)
), deltas AS (
  SELECT *, date_trunc('day', ts AT TIME ZONE 'Europe/Moscow') AS day
  FROM samples
), daily AS (
SELECT day::date AS day,
  sum(val - prev_v) FILTER (WHERE val >= prev_v AND ts - prev_ts <= interval '2 hours'
    AND date_trunc('day', prev_ts AT TIME ZONE 'Europe/Moscow') = day) AS "Учтено, кВт·ч",
  sum(extract(epoch FROM ts - prev_ts)) FILTER (WHERE val >= prev_v
    AND ts - prev_ts <= interval '2 hours'
    AND date_trunc('day', prev_ts AT TIME ZONE 'Europe/Moscow') = day) / 3600.0 AS "Покрытие, ч"
FROM deltas GROUP BY day
), calendar AS (
  SELECT day::date FROM generate_series(
    ($__timeFrom()::timestamptz AT TIME ZONE 'Europe/Moscow')::date,
    (least($__timeTo()::timestamptz, now()) AT TIME ZONE 'Europe/Moscow')::date,
    interval '1 day') day
)
SELECT to_char(c.day, 'DD.MM.YYYY') AS "День",
       d."Учтено, кВт·ч", d."Покрытие, ч",
       CASE WHEN d."Учтено, кВт·ч" IS NULL THEN 'Нет измерений для расчёта'
            WHEN c.day = (now() AT TIME ZONE 'Europe/Moscow')::date THEN 'Сегодня · неполные сутки'
            WHEN d."Покрытие, ч" < 23 THEN 'Неполные данные'
            ELSE 'Учтённые интервалы суток' END AS "Полнота"
FROM calendar c LEFT JOIN daily d USING (day) ORDER BY c.day
""".strip()


def _ai_srv_status_sql():
    return f"""
WITH host AS ({_ai_srv_online_sql()}),
serial AS ({_ai_srv_text_sql("35/1/5")}),
protection AS ({_ai_srv_text_sql("35/1/6")}),
plug AS ({AI_PLUG_FRESHNESS_SQL})
SELECT label AS "Что проверяется", status AS "Состояние"
FROM (
  SELECT 1 AS pos, 'Связь с сервером' AS label,
    CASE WHEN value = 1 THEN 'На связи'
         ELSE 'Нет связи или измерений более 3 минут' END AS status FROM host
  UNION ALL
  SELECT 2, 'Охлаждение',
    CASE WHEN (SELECT value FROM host) = 0 THEN 'Нет связи с сервером'
         WHEN value = 'connected' THEN 'Подключён'
         WHEN value = 'error' THEN 'Ошибка подключения'
         WHEN value = 'offline' THEN 'Нет связи'
         ELSE 'Нет подтверждения подключения' END FROM serial
  UNION ALL
  SELECT 3, 'Защита от перегрева',
    CASE WHEN (SELECT value FROM host) = 0 THEN 'Нет связи с сервером'
         WHEN value = 'monitoring' THEN 'Активна'
         WHEN value = 'sensor_unavailable' THEN 'Датчик температуры недоступен'
         WHEN value = 'alarm' THEN 'Сработала защита'
         ELSE 'Нет подтверждения работы защиты' END FROM protection
  UNION ALL
  SELECT 4, 'Данные розетки',
    CASE WHEN bool_or(is_stale) THEN 'Нет измерений более 10 минут · ' ||
      string_agg(lower(channel), ', ' ORDER BY ga) FILTER (WHERE is_stale)
    ELSE 'Поступают' END FROM plug
) statuses ORDER BY pos
""".strip()


def ai_srv():
    """GPU host AI-SRV metrics from GA 35/1/1..19 plus plug 32/6/6 and 35/1/20–23."""
    global _PANEL_ID
    _PANEL_ID = 0
    panels = []
    y = 0

    panels.append(table(
        "Состояние AI-SRV", 0, y, 24, 5, _ai_srv_status_sql(),
        description="Связь с сервером подтверждают измерения за 3 минуты. "
                    "Для розетки проверяются все четыре канала за 10 минут.",
        field_config={"defaults": {"color": {"mode": "fixed", "fixedColor": "red"}},
                      "overrides": [{
                          "matcher": {"id": "byName", "options": "Состояние"},
                          "properties": [
                              {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                              {"id": "custom.wrapText", "value": True},
                              {"id": "mappings", "value": [{"type": "value", "options": {
                                  text: {"text": text, "color": "green"}
                                  for text in ("На связи", "Подключён", "Активна", "Поступают")
                              }}]},
                          ],
                      }, {
                          "matcher": {"id": "byName", "options": "Что проверяется"},
                          "properties": [{"id": "custom.width", "value": 170}],
                      }]},
    ))
    panels[-1]["options"] = {"cellHeight": "sm", "showHeader": False}
    y += 5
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
    for panel in panels:
        if panel.get("title") in ("Температура", "RPM", "PWM"):
            panel["gridPos"].update({"x": {"Температура": 0, "RPM": 8, "PWM": 16}[panel["title"]], "y": y, "w": 8, "h": 4})
    y += 4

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
            "−1 = нет данных: разрыв, не физическое измерение. "
            "Температура: <60 зелёный, 60–75 жёлтый, 75–80 оранжевый, >80 красный. "
            "Защита GPU 84 °C."
        ),
        span_nulls_ms=False,
    )
    ts_cool["fieldConfig"]["overrides"] = [
        {"matcher": {"id": "byName", "options": name}, "properties": [
            {"id": "unit", "value": unit},
            {"id": "color", "value": {"mode": "fixed", "fixedColor": color}},
            {"id": "custom.axisPlacement", "value": side},
            {"id": "custom.axisLabel", "value": label},
            {"id": "min", "value": 0},
            {"id": "custom.axisSoftMax", "value": maximum},
        ]} for name, unit, color, side, label, maximum in (
            ("Температура", "celsius", "orange", "left", "Температура, °C", 100),
            ("RPM", "rotrpm", "blue", "right", "Вентилятор, RPM", 4000),
            ("PWM %", "percent", "purple", "right", "Команда PWM, %", 100),
        )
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
            "GA 35/1/8…10. −1 = разрыв / offline. 0% GPU = idle. "
            "Неизменившиеся значения сохраняются при подтверждённой связи "
            "с сервером; отключения показаны разрывами."
        ),
        span_nulls_ms=False,
    )
    ts_gpu["fieldConfig"]["overrides"] = [
        {
            "matcher": {"id": "byName", "options": "GPU %"},
            "properties": [{"id": "unit", "value": "percent"}],
        },
        {
            "matcher": {"id": "byName", "options": "VRAM GiB"},
            "properties": [{"id": "unit", "value": "suffix:GiB"}, {"id": "custom.axisPlacement", "value": "right"}, {"id": "custom.axisLabel", "value": "VRAM, GiB"}],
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
        description="Загрузка CPU, занятая RAM и заполнение диска. Пропуски измерений показаны разрывами.",
        span_nulls_ms=False,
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
SELECT now() AS time, CASE
  WHEN lower(cs.value #>> '{{}}') IN ('true','t','1') THEN 1
  WHEN lower(cs.value #>> '{{}}') IN ('false','f','0') THEN 0 END AS value
FROM current_state cs
WHERE cs.house_id = 'house' AND {CS_JOIN} = '{AI_SRV_PLUG_STATUS_GA}'
""".strip(),
        )
    )
    for i, (title, ga, unit, decimals) in enumerate(AI_SRV_PLUG_METRICS):
        panel = stat(
            title, 4 + i * 5, y, 5, 4, _ai_plug_latest_sql(ga),
            unit=unit, decimals=decimals, text_mode="value", graph_mode="none",
            reduce_fields="/^value$/", no_value="Нет данных",
            mappings=[
                {"type": "value", "options": {"-1": {"text": "Устарело", "color": "red"}}},
                {"type": "special", "options": {"match": "null", "result": {"text": "Нет данных", "color": "red"}}},
            ],
            description=(
                f"GA {ga}. Показание розетки за последние 10 минут. "
                "Последнее полученное значение и его время доступны в инспекторе данных."
            ),
        )
        panel["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": "green"}
        panels.append(panel)
    y += 4
    # Мощность/ток/напряжение и энергия — разные масштабы (Вт vs кВт·ч vs В),
    # на одной оси энергия и ток были нечитаемы. Два графика + столбики по дням.
    ts_plug_power = timeseries(
        "Розетка: мощность / ток / напряжение",
        0,
        y,
        12,
        8,
        _ai_plug_history_sql(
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
        span_nulls_ms=False,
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
    ts_plug_power["fieldConfig"]["defaults"]["custom"]["insertNulls"] = 2 * 60 * 60 * 1000
    panels.append(ts_plug_power)
    y += 8
    daily = panel_common("Энергия розетки по дням", "volkovlabs-echarts-panel", 0, y, 12, 8)
    daily["targets"] = [sql_target("A", _ai_plug_daily_sql(), fmt="table")]
    daily["description"] = (
        "Учтённый расход по календарным дням МСК. Светлые столбцы — неполные дни. "
        "Подсказка показывает часы, вошедшие в расчёт. Пропуски более 2 часов, "
        "сбросы счётчика и интервалы через полночь исключены."
    )
    daily["options"] = {
        "renderer": "svg", "editorMode": "code",
        "getOption": Path(__file__).with_name("plug_daily.js").read_text(encoding="utf-8"),
    }
    panels.append(daily)
    y += 8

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
    accident_raw = "SELECT " + ",\n".join(
        f'(SELECT value FROM ({sql}) field) AS "{title}"' for title, sql, _ in accident
    )
    accident_sql = f"""
WITH event AS ({accident_raw})
SELECT item.label AS "Событие", item.value AS "Значение"
FROM event CROSS JOIN LATERAL (VALUES
  (1, 'Дата', "Время"::text),
  (2, 'Тип записи', CASE WHEN "ID" LIKE '%synthetic%' THEN 'Тестовая запись'
                        WHEN "ID" IS NULL OR "ID" = '—' THEN 'Нет записей'
                        ELSE 'Событие защиты' END),
  (3, 'Причина', CASE "Причина" WHEN 'sensor_loss' THEN 'Потеря температурных данных GPU'
                 WHEN 'overheat' THEN 'Перегрев GPU' WHEN 'нет' THEN 'Нет записей'
                 ELSE "Причина" END),
  (4, 'Результат', CASE "Статус" WHEN 'request_accepted' THEN 'Запрос на отключение принят'
                  WHEN '—' THEN '—' ELSE "Статус" END),
  (5, 'Температура', CASE WHEN "°C аварии" >= 0 THEN "°C аварии"::text || ' °C' ELSE '—' END)
) item(pos, label, value) ORDER BY item.pos
""".strip()
    panels.append(table("Последняя авария", 0, y, 12, 8, accident_sql,
        description="Последняя сохранённая запись защиты. synthetic в идентификаторе отмечен как тестовая запись. "
                    "Принятие запроса на отключение не подтверждает фактическое отключение.",
        field_config={"defaults": {"noValue": "—", "custom": {"wrapText": True}}, "overrides": [{
            "matcher": {"id": "byName", "options": "Событие"},
            "properties": [{"id": "custom.width", "value": 130}],
        }]}))
    panels[-1]["options"] = {"showHeader": False, "cellHeight": "sm"}

    panels.extend([
        stat("Загрузка GPU", 9, 0, 5, 3, _ai_srv_latest_num_sql("35/1/8"),
             unit="percent", decimals=0, graph_mode="none", no_value="Нет данных",
             description="Занятость GPU сейчас. Ноль означает простой."),
        stat("Мощность GPU", 19, 3, 5, 3, _ai_srv_latest_num_sql("35/1/10"),
             unit="suffix:Вт", decimals=0, graph_mode="none", no_value="Нет данных",
             description="Потребление самой видеокарты. Общее потребление сервера измеряет розетка."),
    ])
    # Explicit layout keeps existing panel IDs stable while grouping current readings.
    layout = {
        "Состояние AI-SRV": (3, 0, 0, 8, 6),
        "Температура": (4, 8, 0, 5, 3),
        "Загрузка GPU": (28, 13, 0, 5, 3),
        "VRAM свободно": (11, 18, 0, 6, 3),
        "RPM": (5, 8, 3, 5, 3),
        "PWM": (6, 13, 3, 5, 3),
        "Мощность GPU": (29, 18, 3, 6, 3),
        "Розетка AI-SRV_Switcher": (16, 0, 6, 24, 1),
        "Розетка": (17, 0, 7, 4, 3),
        "Мощность": (18, 4, 7, 5, 3),
        "Ток": (19, 9, 7, 5, 3),
        "Напряжение": (20, 14, 7, 5, 3),
        "Энергия": (21, 19, 7, 5, 3),
        "История": (12, 0, 10, 24, 1),
        "Температура / RPM / PWM": (13, 0, 11, 12, 9),
        "GPU % / VRAM / мощность": (14, 12, 11, 12, 9),
        "CPU / RAM / диск": (15, 0, 20, 12, 8),
        "Розетка: мощность / ток / напряжение": (22, 12, 20, 12, 8),
        "Энергия розетки по дням": (24, 0, 28, 12, 8),
        "Последняя авария": (26, 12, 28, 12, 8),
    }
    panels = [p for p in panels if p["title"] in layout]
    panels.sort(key=lambda p: (layout[p["title"]][2], layout[p["title"]][1]))
    result = dashboard("Cottage — AI-SRV", "cottage-ai-srv", panels,
                       ["cottage", "gpu", "ai-srv"], refresh="30s")
    for panel in panels:
        panel_id, x, y, w, h = layout[panel["title"]]
        panel["id"] = panel_id
        panel["gridPos"] = {"x": x, "y": y, "w": w, "h": h}
        if panel["title"] in ("Загрузка GPU", "Мощность GPU"):
            panel["fieldConfig"]["defaults"]["color"] = {"mode": "fixed", "fixedColor": "blue"}
        if panel["title"] in ("Температура", "RPM", "PWM", "VRAM свободно", "Загрузка GPU", "Мощность GPU"):
            defaults = panel["fieldConfig"]["defaults"]
            defaults["noValue"] = "Нет данных"
            defaults["mappings"] = [{"type": "special", "options": {
                "match": "null", "result": {"text": "Нет данных", "color": "red"},
            }}]
    result["timezone"] = "Europe/Moscow"
    result["time"] = {"from": "now-29d/d", "to": "now"}
    result["timepicker"] = {"quick_ranges": [
        {"display": label, "from": start, "to": "now"}
        for label, start in (("1 час", "now-1h"), ("6 часов", "now-6h"),
                             ("24 часа", "now-24h"), ("7 дней", "now-6d/d"),
                             ("Последние 30 дней", "now-29d/d"),
                             ("Этот месяц", "now/M"), ("Последний год", "now-1y"))
    ]}
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (Path(__file__).resolve().parents[2] / "alembic/sql/energy_monthly_uncached.sql").write_text(
        energy_monthly_uncached_function_sql(), encoding="utf-8"
    )
    for name, fn in [
        ("cottage_overview.json", overview),
        ("cottage_energy.json", energy),
        ("cottage_efficiency.json", efficiency),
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

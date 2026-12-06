#!/usr/bin/env python3
"""Provision Cottage telemetry freshness alerts on elion.

Run on elion: sudo python3 deploy_event_freshness.py
The existing Grafana token and cottage-telegram contact point are reused.
"""
import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:3000/api/v1/provisioning"
TOKEN_PATH = Path("/etc/cottage-monitoring/grafana-mcp.token")


def request(method, path, value=None):
    data = None if value is None else json.dumps(value).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={
        "Authorization": "Bearer " + TOKEN_PATH.read_text().strip(), "Content-Type": "application/json",
        "X-Disable-Provenance": "true",
    })
    with urllib.request.urlopen(req, timeout=15) as response:
        body = response.read()
        return json.loads(body) if body else None


def freshness_rule(uid, title, sql, annotations, *, pending, severity):
    return {
        "uid": uid, "title": title,
        "ruleGroup": "cottage-reliability", "folderUID": "ffsa6lrlntse8b",
        "condition": "C", "noDataState": "NoData", "execErrState": "Error", "for": pending,
        "annotations": annotations,
        "labels": {"team": "cottage", "severity": severity, "house_id": "house"},
        "data": [
            {"refId": "A", "relativeTimeRange": {"from": 900, "to": 0},
             "datasourceUid": "cottage-monitoring-pg", "model": {
                 "editorMode": "code", "format": "table", "rawQuery": True,
                 "rawSql": sql,
                 "refId": "A"}},
            {"refId": "B", "relativeTimeRange": {"from": 900, "to": 0},
             "datasourceUid": "__expr__", "model": {"type": "reduce", "expression": "A", "reducer": "last", "refId": "B"}},
            {"refId": "C", "relativeTimeRange": {"from": 900, "to": 0},
             "datasourceUid": "__expr__", "model": {"type": "threshold", "expression": "B", "refId": "C",
                 "conditions": [{"evaluator": {"type": "gt", "params": [0]}, "operator": {"type": "and"},
                                 "query": {"params": ["C"]}, "reducer": {"type": "last", "params": []}, "type": "query"}]}},
        ],
    }


def upsert(rule):
    try:
        request("GET", "/alert-rules/" + rule["uid"])
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        request("POST", "/alert-rules", rule)
    else:
        request("PUT", "/alert-rules/" + rule["uid"], rule)
    print("Configured", rule["uid"])


def ensure_error_route():
    # DatasourceError/NoData are separate Grafana alert instances and must also
    # reach Telegram even if they do not inherit the rule's team label.
    policy = request("GET", "/policies")
    routes = policy.setdefault("routes", [])
    matcher = [["alertname", "=~", "DatasourceError|DatasourceNoData"],
               ["datasource_uid", "=", "cottage-monitoring-pg"]]
    if not any(route.get("object_matchers") == matcher for route in routes):
        routes.insert(0, {"receiver": "cottage-telegram", "object_matchers": matcher,
                          "group_by": ["alertname", "rulename"], "group_wait": "30s",
                          "group_interval": "5m", "repeat_interval": "4h"})
        request("PUT", "/policies", policy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plug-sql", type=Path, help="update the AI-SRV outlet alert using the dashboard SQL")
    args = parser.parse_args()
    if args.plug_sql:
        channels = args.plug_sql.read_text(encoding="utf-8").strip()
        upsert(freshness_rule(
            "cottage-ai-plug-stale", "Розетка AI-SRV — телеметрия",
            f"SELECT channel, is_stale::integer AS value FROM ({channels}) AS channels",
            {"summary": "{{ $labels.channel }} · последнее измерение старше 10 минут или ещё не поступало",
             "description": "Предупреждение срабатывает через 10 минут без измерения канала. Подробности на дашборде AI-SRV.",
             "__dashboardUid__": "cottage-ai-srv", "__panelId__": "27"},
            pending="0s", severity="warning",
        ))
    else:
        ensure_error_route()
        upsert(freshness_rule(
            "cottage-events-stale", "Cottage events stale",
            "SELECT CASE WHEN EXISTS (SELECT 1 FROM events WHERE house_id = 'house' AND server_received_ts > now() - interval '15 minutes' AND ts > now() - interval '15 minutes' AND ts < now() + interval '5 minutes') THEN 0 ELSE 1 END AS value",
            {"summary": "No house events received for more than 15 minutes",
                    "description": "Checks fresh source timestamps and server_received_ts of house events, independent of retained status."},
            pending="5m", severity="critical",
        ))


if __name__ == "__main__":
    main()

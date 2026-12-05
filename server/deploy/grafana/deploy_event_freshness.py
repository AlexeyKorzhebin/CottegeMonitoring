#!/usr/bin/env python3
"""Update only the event freshness alert and its Grafana error route on elion.

Run on elion: sudo python3 deploy_event_freshness.py
The existing Grafana token and cottage-telegram contact point are reused.
"""
import json
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:3000/api/v1/provisioning"
TOKEN = Path("/etc/cottage-monitoring/grafana-mcp.token").read_text().strip()


def request(method, path, value=None):
    data = None if value is None else json.dumps(value).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={
        "Authorization": "Bearer " + TOKEN, "Content-Type": "application/json",
        "X-Disable-Provenance": "true",
    })
    with urllib.request.urlopen(req, timeout=15) as response:
        body = response.read()
        return json.loads(body) if body else None


rule = {
    "uid": "cottage-events-stale", "title": "Cottage events stale",
    "ruleGroup": "cottage-reliability", "folderUID": "ffsa6lrlntse8b",
    "condition": "C", "noDataState": "NoData", "execErrState": "Error", "for": "5m",
    "annotations": {"summary": "No house events received for more than 15 minutes",
                    "description": "Checks fresh source timestamps and server_received_ts of house events, independent of retained status."},
    "labels": {"team": "cottage", "severity": "critical", "house_id": "house"},
    "data": [
        {"refId": "A", "relativeTimeRange": {"from": 900, "to": 0},
         "datasourceUid": "cottage-monitoring-pg", "model": {
             "editorMode": "code", "format": "table", "rawQuery": True,
             "rawSql": "SELECT CASE WHEN EXISTS (SELECT 1 FROM events WHERE house_id = 'house' AND server_received_ts > now() - interval '15 minutes' AND ts > now() - interval '15 minutes' AND ts < now() + interval '5 minutes') THEN 0 ELSE 1 END AS value",
             "refId": "A"}},
        {"refId": "B", "relativeTimeRange": {"from": 900, "to": 0},
         "datasourceUid": "__expr__", "model": {"type": "reduce", "expression": "A", "reducer": "last", "refId": "B"}},
        {"refId": "C", "relativeTimeRange": {"from": 900, "to": 0},
         "datasourceUid": "__expr__", "model": {"type": "threshold", "expression": "B", "refId": "C",
             "conditions": [{"evaluator": {"type": "gt", "params": [0]}, "operator": {"type": "and"},
                             "query": {"params": ["C"]}, "reducer": {"type": "last", "params": []}, "type": "query"}]}},
    ],
}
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
try:
    request("GET", "/alert-rules/" + rule["uid"])
except urllib.error.HTTPError as error:
    if error.code != 404:
        raise
    request("POST", "/alert-rules", rule)
else:
    request("PUT", "/alert-rules/" + rule["uid"], rule)
print("Event freshness rule and datasource error route configured")

#!/usr/bin/env python3
"""Emit additive PostgreSQL import for LM's 2026-11-28/29 RRD archive.

Input is a bundle with metadata, response, start, end, timezone and request.
Only measured, finite buckets are imported. This never writes events/state.
"""

import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def build_sql(bundle):
    if bundle["timezone"] != "Europe/Moscow":
        raise ValueError("The archive calendar timezone must be Europe/Moscow")
    if any(datetime.fromisoformat(bundle[key]).tzinfo for key in ("start", "end")):
        raise ValueError("Export calendar dates must not contain a timezone offset")
    start = datetime.fromisoformat(bundle["start"]).replace(tzinfo=ZoneInfo(bundle["timezone"]))
    end = datetime.fromisoformat(bundle["end"]).replace(tzinfo=ZoneInfo(bundle["timezone"]))
    if (
        start.isoformat() != "2026-11-28T00:00:00+03:00"
        or end.isoformat() != "2026-11-30T00:00:00+03:00"
    ):
        raise ValueError("Only the approved November 28–29 Moscow export is supported")
    metadata = {v["id"]: v for v in bundle["metadata"]}
    if len(metadata) != len(bundle["metadata"]):
        raise ValueError("Duplicate trend metadata")
    response_ids = [series["id"] for series in bundle["response"]]
    if len(response_ids) != len(set(response_ids)):
        raise ValueError("Duplicate response series")
    gap_start = datetime.fromisoformat("2026-11-28T23:18:49+03:00")
    gap_end = datetime.fromisoformat("2026-11-29T20:06:07+03:00")
    raw = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    sql = [
        "BEGIN;",
        # Serialize this recovery so concurrent equivalent JSONB exports reuse
        # the same provenance row even if their key order and hashes differ.
        "SELECT pg_advisory_xact_lock(6011872026112829);",
        "INSERT INTO public.lm_trend_archive_sources (sha256, source, payload) "
        f"SELECT {literal(digest)},'logicmachine_rrd',{literal(raw)}::jsonb "
        "WHERE NOT EXISTS (SELECT 1 FROM public.lm_trend_archive_sources "
        f"WHERE source='logicmachine_rrd' AND payload={literal(raw)}::jsonb) "
        "ON CONFLICT DO NOTHING;",
    ]
    sql.append(
        "SELECT set_config('cottage.recovery_source_sha256', "
        "(SELECT sha256 FROM public.lm_trend_archive_sources "
        f"WHERE source='logicmachine_rrd' AND payload={literal(raw)}::jsonb "
        "ORDER BY imported_at,sha256 LIMIT 1), true);"
    )
    rows = []
    for series in bundle["response"]:
        if type(series["id"]) is not int or series["id"] not in metadata:
            raise ValueError("Unknown or invalid trend ID")
        meta = metadata[series["id"]]
        if type(meta["resolution"]) is not int or meta["resolution"] <= 0:
            raise ValueError("Resolution must be a positive integer number of minutes")
        if type(meta["object"]) is not int or meta["object"] < 0:
            raise ValueError("Invalid LM object address")
        step = meta["resolution"] * 60
        if series["aggregation"] != "AVERAGE" or meta["aggregation"] != "AVERAGE":
            raise ValueError("Only measured AVERAGE aggregates are supported")
        if series.get("counter"):
            raise ValueError("Counter series are not supported")
        if step <= 0 or len(series["data"]) * step != int((end - start).total_seconds()):
            raise ValueError("Archive length does not match the declared resolution")
        oid = meta["object"]
        ga = f"{oid >> 11}/{(oid >> 8) & 7}/{oid & 255}"
        for index, value in enumerate(series["data"]):
            if value is None:
                continue
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
            ):
                raise ValueError(f"Invalid measured value at trend {series['id']} index {index}")
            begin = start + timedelta(seconds=index * step)
            finish = begin + timedelta(seconds=step)
            if begin < gap_start or finish > gap_end:
                continue
            fields = [
                literal("house"),
                str(series["id"]),
                literal(ga),
                str(oid),
                literal(begin.isoformat()),
                literal(finish.isoformat()),
                literal(meta["aggregation"]),
                repr(value),
                literal(meta.get("units", "")),
                str(step),
                "current_setting('cottage.recovery_source_sha256')",
                literal(json.dumps({"index": index, "value": value})) + "::jsonb",
            ]
            rows.append("(" + ",".join(fields) + ")")
    if rows:
        sql.append(
            "INSERT INTO public.lm_trend_archive_samples "
            "(house_id,trend_id,ga,object_id,bucket_start,bucket_end,aggregation,"
            "value,units,resolution_seconds,source_sha256,raw_sample) VALUES\n"
            + ",\n".join(rows)
            + "\nON CONFLICT DO NOTHING;"
        )
    sql += [
        "COMMIT;",
        "SELECT trend_id,ga,count(*),min(bucket_start),max(bucket_end) "
        "FROM public.lm_trend_archive_samples GROUP BY 1,2 ORDER BY 1;",
    ]
    return "\n".join(sql)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    args = parser.parse_args()
    with open(args.bundle) as stream:
        print(build_sql(json.load(stream)))

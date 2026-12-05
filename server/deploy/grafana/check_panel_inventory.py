"""Compare proposed dashboard files with their provisioned counterparts before publishing."""

import argparse
from collections import Counter
import json
from pathlib import Path


def panel_inventory(dashboard):
    def walk(panels):
        for panel in panels:
            if panel["type"] != "row":
                yield panel["title"], panel["type"]
            yield from walk(panel.get("panels", []))

    return Counter(walk(dashboard["panels"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("published", type=Path)
    parser.add_argument("proposed", nargs="+", type=Path)
    parser.add_argument("--accept-redesign", action="append", default=[], metavar="UID",
                        help="allow the listed dashboard's reviewed panel removals or replacements")
    args = parser.parse_args()
    failed = False
    for source in args.proposed:
        after = json.loads(source.read_text())
        previous = args.published / source.name
        if not previous.exists():
            print(f"{after['uid']}: new dashboard")
            continue
        before = json.loads(previous.read_text())
        if before["uid"] != after["uid"]:
            raise SystemExit(f"{previous}: dashboard UID mismatch")
        removed = panel_inventory(before) - panel_inventory(after)
        if removed:
            print(f"{after['uid']}: removed or replaced panels: {list(removed.elements())}")
            if after["uid"] not in args.accept_redesign:
                failed = True
        else:
            print(f"{after['uid']}: all previous panels present")
    if failed:
        raise SystemExit("Review the changes and pass --accept-redesign UID for each intended redesign.")


if __name__ == "__main__":
    main()

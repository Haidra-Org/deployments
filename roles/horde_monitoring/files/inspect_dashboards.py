#!/usr/bin/env python3
"""Report the dashboard uid and referenced datasource uids of Grafana dashboard files.

The dashboard provisioning tasks use this report for two checks that need the
JSON content:

- Two dashboards with one uid in the same provider make Grafana refuse the
  duplicates, so the tasks fail before copying.
- A dashboard that references an admin-only datasource uid is kept out of the
  public org.

Datasource references are collected from ``datasource`` objects (their
``uid``), legacy string ``datasource`` values, and ``datasourceUid`` keys (used
by Tempo and Loki links between datasources). Values are reported as written,
so template variables such as ``${datasource}`` and the built-in
``-- Grafana --`` source appear in the output too.

Usage:
    inspect_dashboards.py <dashboard.json> [<dashboard.json> ...]

Prints one JSON object to stdout, keyed by the given path:
``{"<path>": {"uid": "<uid or null>", "datasource_uids": ["...", ...]}}``.
"""

import json
import sys
from pathlib import Path


def dashboard_uid(data):
    """Return the dashboard uid of a classic or v2 resource export."""
    if not isinstance(data, dict):
        return None
    uid = data.get("uid")
    if isinstance(uid, str) and uid:
        return uid
    # v2 resource exports keep the dashboard uid in metadata.name.
    metadata = data.get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("name"), str):
        return metadata["name"]
    return None


def datasource_uids(obj, found=None):
    """Return the set of datasource uids referenced anywhere in obj."""
    if found is None:
        found = set()
    if isinstance(obj, dict):
        datasource = obj.get("datasource")
        if isinstance(datasource, dict) and isinstance(datasource.get("uid"), str):
            found.add(datasource["uid"])
        elif isinstance(datasource, str):
            found.add(datasource)
        if isinstance(obj.get("datasourceUid"), str):
            found.add(obj["datasourceUid"])
        for value in obj.values():
            datasource_uids(value, found)
    elif isinstance(obj, list):
        for value in obj:
            datasource_uids(value, found)
    return found


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <dashboard.json> [<dashboard.json> ...]", file=sys.stderr)
        sys.exit(1)

    report = {}
    for arg in sys.argv[1:]:
        data = json.loads(Path(arg).read_text())
        report[arg] = {
            "uid": dashboard_uid(data),
            "datasource_uids": sorted(datasource_uids(data)),
        }
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()

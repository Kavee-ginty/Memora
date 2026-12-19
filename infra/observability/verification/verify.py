"""Collect only synthetic test identifiers and aggregate counts inside the test hub."""

import json
from datetime import UTC, datetime
from urllib.parse import urlencode
from urllib.request import urlopen


def get(port, path):
    with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        return json.load(response)


def verify():
    uid = get(3000, "/api/search")[0]["uid"]
    dashboard = get(3000, "/api/dashboards/uid/" + uid)["dashboard"]
    counts = {}
    for panel in dashboard["panels"]:
        query = urlencode({"query": panel["targets"][0]["expr"]})
        result = get(3000, "/api/datasources/proxy/uid/t23/api/v1/query?" + query)
        counts[panel["title"]] = len(result["data"]["result"])
    targets = {
        row["labels"]["job"]: row["health"]
        for row in get(9090, "/api/v1/targets")["data"]["activeTargets"]
    }
    assert targets["memora-api"] == targets["memora-worker"] == "up"
    assert all(
        counts[panel["title"]]
        for panel in dashboard["panels"]
        if panel["id"] in {1, 2, 3, 4, 5, 6, 9, 10, 11, 12, 13}
    )
    for trace in get(16686, "/api/traces?service=memora-worker&limit=20")["data"]:
        detail = get(16686, "/api/traces/" + trace["traceID"])["data"][0]
        services = {p["serviceName"] for p in detail["processes"].values()}
        if services == {"memora-api", "memora-worker"}:
            return {
                "collected_utc": datetime.now(UTC).isoformat(),
                "targets": targets,
                "grafana_instant_series_counts": counts,
                "jaeger_trace_id": trace["traceID"],
                "services": sorted(services),
                "operations": sorted(span["operationName"] for span in detail["spans"]),
            }
    raise AssertionError("No shared test correlation found")


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))

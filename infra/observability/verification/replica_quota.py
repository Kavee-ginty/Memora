"""Verify shared ingress quotas from an isolated Docker network."""

import json
from collections import Counter
from http.client import HTTPConnection
from time import monotonic


def run():
    connection = HTTPConnection("t23v-gateway", 8080, timeout=3)
    try:
        for method, route, requests in (
            ("POST", "/v1/privacy/exports", 9),
            ("GET", "/v1/profile", 96),
        ):
            statuses = Counter()
            started = monotonic()
            for index in range(requests):
                connection.request(
                    method, route, headers={"X-Forwarded-For": f"203.0.113.{index + 1}"}
                )
                response = connection.getresponse()
                body = response.read()
                statuses[response.status] += 1
                if response.status == 429:
                    assert response.getheader("X-RateLimit-Category") == "ingress_ip"
                    assert response.getheader("Retry-After") == "60"
                    assert json.loads(body)["error"]["code"] == "rate_limited"
            print(route, dict(statuses))
            assert set(statuses) == {401, 429}
            if method == "POST":
                assert statuses[401] == 8
            else:
                # The leaky bucket can refill while the burst is in flight.
                assert statuses[401] <= 90 + 1.5 * (monotonic() - started)
    finally:
        connection.close()


if __name__ == "__main__":
    run()

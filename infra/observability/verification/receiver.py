"""Local-only Alertmanager receiver. Store only the test rule and state."""

import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        for alert in payload["alerts"]:
            if alert["labels"].get("alertname") == "MemoraTelemetryUnavailable":
                print(
                    datetime.now(UTC).isoformat(),
                    "MemoraTelemetryUnavailable",
                    alert["labels"].get("job"),
                    alert["status"],
                    flush=True,
                )
        self.send_response(200)
        self.end_headers()


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 9099), Receiver).serve_forever()

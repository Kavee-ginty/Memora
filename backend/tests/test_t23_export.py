import json
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from memora.core.export import monitoring
from memora.core.telemetry import REGISTRY, telemetry_span


def test_private_scrape_and_trace_delivery(monkeypatch):
    received = []

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Collector) as collector:
        collector.timeout = 3
        thread = Thread(target=collector.handle_request)
        thread.start()
        monkeypatch.setenv("MEMORA_MONITORING", "1")
        monkeypatch.setenv("MEMORA_METRICS_PORT", "0")
        monkeypatch.setenv("MEMORA_OTLP_PORT", str(collector.server_port))
        with monitoring("worker") as port:
            with telemetry_span("worker.job", answer_text="PRIVATE_CANARY", attempt=1):
                REGISTRY.inc_counter("memora_export_test_total", {})
            client = HTTPConnection("127.0.0.1", port, timeout=2)
            client.request("GET", "/metrics")
            assert b"memora_export_test_total" in client.getresponse().read()
            client.close()
            thread.join(4)
        assert "worker.job" in str(received)
        assert "PRIVATE_CANARY" not in str(received)

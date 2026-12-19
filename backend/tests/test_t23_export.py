import json
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from uuid import uuid4

from memora.core.export import monitoring
from memora.core.logging import log_context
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
        corr = uuid4()
        with monitoring("worker") as port, log_context(correlation_id=str(corr)):
            with telemetry_span("worker.job", answer_text="PRIVATE_CANARY", attempt=1):
                REGISTRY.inc_counter("memora_export_test_total", {})
            client = HTTPConnection("127.0.0.1", port, timeout=2)
            client.request("GET", "/metrics")
            assert b"memora_export_test_total" in client.getresponse().read()
            client.close()
            thread.join(4)
        assert "worker.job" in str(received)
        assert corr.hex in str(received)
        assert "PRIVATE_CANARY" not in str(received)


def test_database_samples_contain_only_aggregate_values():
    from unittest.mock import Mock

    from memora.core.export import sample_postgres

    connection = Mock()
    connection.execute.return_value.one.return_value = (3, 1, 5)
    sample_postgres(connection)
    output = REGISTRY.render_prometheus_text()
    assert "memora_db_waiting_locks 3.0" in output
    assert "memora_db_streaming_replicas 1.0" in output
    assert "memora_db_connections 5.0" in output

"""Loopback-only monitoring sidecar interfaces. No public API routes."""

import json
import os
import threading
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import Empty, Full, Queue
from typing import Any
from uuid import UUID, uuid4

from memora.core.logging import current_log_context

_pending: Queue[bytes] = Queue(maxsize=512)
_service = ""


class MetricsHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(3)
        super().setup()

    def log_message(self, *args):
        pass

    def do_GET(self):
        from memora.core.telemetry import REGISTRY

        if self.path != "/metrics":
            self.send_error(404)
            return
        data = REGISTRY.render_prometheus_text().encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def publish_span(name: str, start: int, end: int, failed: bool, attrs: dict[str, Any]):
    if not _service:
        return
    from memora.core.telemetry import REGISTRY

    corr = current_log_context().get("correlation_id", "")
    try:
        trace_id = UUID(str(corr))
    except ValueError:
        trace_id = uuid4()
    span = {
        "traceId": trace_id.hex if trace_id.int else uuid4().hex,
        "spanId": uuid4().hex[:16],
        "name": name,
        "startTimeUnixNano": str(start),
        "endTimeUnixNano": str(end),
        "status": {"code": 2 if failed else 1},
        "attributes": [
            {"key": k, "value": {"stringValue": str(v)}}
            for k, v in {**attrs, "correlation_id": corr}.items()
            if k in {"correlation_id", "method", "job_type", "attempt", "request_id"}
        ],
    }
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": _service}}]}
    data = {"resourceSpans": [{"resource": resource, "scopeSpans": [{"spans": [span]}]}]}
    try:
        _pending.put_nowait(json.dumps(data).encode())
    except Full:
        REGISTRY.inc_counter("memora_trace_drops_total", {"reason": "full"})


def _send(stop: threading.Event, port: int):
    from memora.core.telemetry import REGISTRY

    while not stop.is_set():
        try:
            data = _pending.get(timeout=0.25)
        except Empty:
            continue
        conn = HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("POST", "/v1/traces", data, {"Content-Type": "application/json"})
            if conn.getresponse().status != 200:
                raise OSError
        except (OSError, HTTPException):
            REGISTRY.inc_counter("memora_trace_drops_total", {"reason": "collector"})
        finally:
            conn.close()


def sample_postgres(connection):
    """Read aggregate operations only. No query text, replica names or user data."""
    from sqlalchemy import text

    from memora.core.telemetry import REGISTRY

    values = connection.execute(
        text("""
        SELECT (SELECT count(*) FROM pg_catalog.pg_locks
                 WHERE NOT granted AND database=(SELECT oid FROM pg_catalog.pg_database
                                                  WHERE datname=current_database())),
               (SELECT count(*) FROM pg_catalog.pg_stat_replication WHERE state='streaming'),
               (SELECT count(*) FROM pg_catalog.pg_stat_activity WHERE datname=current_database())
    """)
    ).one()
    for name, value in zip(
        ("waiting_locks", "streaming_replicas", "connections"), values, strict=True
    ):
        REGISTRY.set_gauge("memora_db_" + name, {}, float(value))


def _database_signals(stop: threading.Event):
    from sqlalchemy.exc import SQLAlchemyError

    from memora.api.health import readiness_engine
    from memora.core.config import get_settings
    from memora.core.telemetry import REGISTRY

    url = get_settings().database_url
    if not url:
        return
    while not stop.is_set():
        try:
            with readiness_engine(url).connect() as conn:
                conn.exec_driver_sql("SET LOCAL statement_timeout = '2s'")
                sample_postgres(conn)
            REGISTRY.set_gauge("memora_db_sample_success", {}, 1)
        except SQLAlchemyError:
            REGISTRY.set_gauge("memora_db_sample_success", {}, 0)
        stop.wait(30)


@contextmanager
def monitoring(service: str):
    global _service
    if os.getenv("MEMORA_MONITORING") != "1":
        yield
        return
    port = int(os.getenv("MEMORA_METRICS_PORT", "9464" if service == "api" else "9465"))
    server = HTTPServer(("127.0.0.1", port), MetricsHandler)
    stop = threading.Event()
    sender = threading.Thread(
        target=_send, args=(stop, int(os.getenv("MEMORA_OTLP_PORT", "4318"))), daemon=True
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    db_thread = threading.Thread(target=_database_signals, args=(stop,), daemon=True)
    if service == "api":
        db_thread.start()
    thread.start()
    sender.start()
    _service = "memora-" + service
    try:
        yield server.server_port
    finally:
        _service = ""
        stop.set()
        server.shutdown()
        server.server_close()
        thread.join()
        sender.join(3)
        if db_thread.is_alive():
            db_thread.join(3)

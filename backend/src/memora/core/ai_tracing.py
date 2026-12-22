"""Export only operational AI metadata to a pre-approved LangSmith project."""

import http.client
import json
import logging
import re
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from functools import cache
from queue import Full, Queue
from threading import Thread
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID, uuid4

from pydantic import SecretStr

from memora.core.config import Environment, LangSmithTraceSettings, Settings

_HOSTS = {"us": "api.smith.langchain.com", "eu": "eu.api.smith.langchain.com"}
_STEPS = frozenset(
    {"extraction", "mapping", "generation", "short_answer", "grading_validation", "explanation"}
)
_ERRORS = {
    "ok": None,
    "budget_exhausted": "budget",
    "circuit_open": "availability",
    "invalid_response": "response",
    "schema_rejected": "validation",
    "unavailable": "availability",
    "internal": "internal",
}
_MODEL = re.compile(r"[a-z0-9_-]+/[a-zA-Z0-9_.-]+")
_PROMPT = re.compile(r"[a-z][a-z0-9_-]*-v[0-9]+")
_LOG = logging.getLogger(__name__)


class LangSmithExporter:
    def __init__(
        self, environment: Environment, config: LangSmithTraceSettings, api_key: SecretStr
    ) -> None:
        self.environment = environment
        self.config = config
        self._key = api_key
        self._queue: Queue[dict] = Queue(maxsize=128)
        self._verified_until = 0.0
        self._retry_after = 0.0

    def start(self) -> None:
        Thread(target=self._export, name="ai-trace-export", daemon=True).start()

    def record(
        self,
        *,
        step: str,
        model: str,
        prompt_version: str,
        tokens_in: int | None,
        tokens_out: int | None,
        latency_ms: float,
        outcome: str,
        correlation_id: UUID | None = None,
    ) -> None:
        if step not in _STEPS or outcome not in _ERRORS:
            return
        if not 0 <= latency_ms <= 3_600_000 or not all(
            count is None or (type(count) is int and 0 <= count <= 2**31 - 1)
            for count in (tokens_in, tokens_out)
        ):
            return
        if model != "unverified" and (len(model) > 64 or not _MODEL.fullmatch(model)):
            return
        if len(prompt_version) > 64 or not _PROMPT.fullmatch(prompt_version):
            return
        if correlation_id is not None and not isinstance(correlation_id, UUID):
            return
        ended = datetime.now(UTC)
        started = ended - timedelta(milliseconds=latency_ms)
        run_id = str(uuid4())
        run = {
            "id": run_id,
            "trace_id": run_id,
            "dotted_order": started.strftime("%Y%m%dT%H%M%S%fZ") + run_id,
            "session_id": str(self.config.project_id),
            "name": step,
            "run_type": "chain",
            "start_time": started.isoformat(),
            "end_time": ended.isoformat(),
            "inputs": {},
            "outputs": {},
            "error": _ERRORS[outcome],
            "extra": {
                "metadata": {
                    "environment": self.environment,
                    "correlation_id": str(correlation_id or uuid4()),
                    "model": model,
                    "prompt_version": prompt_version,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                    "latency_ms": round(latency_ms, 3),
                    "validation_outcome": outcome,
                }
            },
        }
        # Telemetry backpressure must never delay grading or ingestion.
        with suppress(Full):
            self._queue.put_nowait(run)

    def _request(
        self, method: Literal["GET", "POST"], path: str, body: dict | None = None
    ) -> bytes:
        conn = http.client.HTTPSConnection(_HOSTS[self.config.region], timeout=2)
        try:
            conn.request(
                method,
                path,
                body=json.dumps(body).encode() if body is not None else None,
                headers={
                    "x-api-key": self._key.get_secret_value(),
                    "X-Tenant-Id": str(self.config.workspace_id),
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise ValueError("LangSmith request failed")
            return response.read(16385) if method == "GET" else b""
        finally:
            conn.close()

    def _read_project_metadata(self, path: str) -> dict:
        response = self._request("GET", path)
        if len(response) > 16384:
            raise ValueError("LangSmith project response exceeds limit")
        data = json.loads(response)
        if not isinstance(data, dict):
            raise ValueError("LangSmith project could not be verified")
        return data

    def _verify_project(self) -> None:
        project_id = str(self.config.project_id)
        if self.config.agent_id:
            address = urlencode(
                {
                    "kind": "AGENT",
                    "id": self.config.agent_id,
                    "environment": self.environment.upper(),
                }
            )
            resolution = self._read_project_metadata(f"/api/v1/sessions/resolutions?{address}")
            if resolution.get("session_id") != project_id:
                raise ValueError("LangSmith agent does not address the reviewed project")
            project = self._read_project_metadata(f"/api/v2/sessions/{project_id}")
            retention_matches = (
                project.get("type") == "AGENT" and project.get("trace_tier") == "SHORT_LIVED"
            )
        else:
            page = self._read_project_metadata(f"/api/v2/sessions?id={project_id}")
            items = page.get("items")
            if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
                raise ValueError("LangSmith project could not be verified")
            project = items[0]
            retention_matches = (
                project.get("type") == "PROJECT"
                and project.get("name") == f"memora-{self.environment}"
                and project.get("trace_tier") == "LONG_LIVED"
                and type(project.get("longlived_ttl_days")) is int
                and project["longlived_ttl_days"] == self.config.retention_days
            )
        if (
            project.get("id") != project_id
            or project.get("tenant_id") != str(self.config.workspace_id)
            or not retention_matches
        ):
            raise ValueError("LangSmith project does not match reviewed settings")

    def _send(self, run: dict) -> None:
        if time.monotonic() < self._retry_after:
            return
        if time.monotonic() >= self._verified_until:
            self._verify_project()
            self._verified_until = time.monotonic() + 60
        self._request("POST", "/api/v1/runs", run)

    def _export(self) -> None:
        while True:
            run = self._queue.get()
            try:
                self._send(run)
            except (OSError, ValueError, http.client.HTTPException, RecursionError):
                self._verified_until = 0
                self._retry_after = time.monotonic() + 60
                _LOG.warning("LangSmith AI trace export paused")


@cache
def _exporter(
    environment: Environment, config: LangSmithTraceSettings, api_key: SecretStr
) -> LangSmithExporter:
    exporter = LangSmithExporter(environment, config, api_key)
    exporter.start()
    return exporter


def trace_exporter(settings: Settings) -> LangSmithExporter | None:
    if settings.langsmith_trace and settings.langsmith_api_key:
        return _exporter(settings.environment, settings.langsmith_trace, settings.langsmith_api_key)
    return None

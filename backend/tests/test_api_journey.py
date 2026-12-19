"""T25 provider contract and T26A replay reconciliation with FastAPI and PostgreSQL."""

import hashlib
import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Engine, text

from journey_events import reconcile
from memora.api.security import AuthenticatedRequest, get_authenticated_request
from memora.core.config import Settings, get_settings
from memora.main import create_app
from memora.modules.ingestion.service import get_ingestion_service
from memora.worker.ingestion import IngestionWorker
from memora.worker.main import (
    ENGAGEMENT_JOB_TYPE,
    JOB_TYPE_MEMORY_PROCESS_EVENT,
    enqueue_engagement_backlog,
    enqueue_outbox_backlog,
    process_next_job,
)
from test_ingestion_integration import INGESTION_KEY, PDF, FakeFileProvider
from test_missions_integration import SUBJECT_ID, auth, prepare_due_work, seed_mission_reward
from test_missions_integration import database as database

SPEC = json.loads(
    (Path(__file__).parents[2] / "contracts/openapi/memora-v1.json").read_text(encoding="utf8")
)


class Student:
    def __init__(self, client: TestClient, identity: AuthenticatedRequest | None = None):
        self.operations: set[str] = set()
        self.client = client
        now = datetime.now(UTC)
        self.identity = identity or AuthenticatedRequest(
            replace(auth(str(uuid4())), authenticated_at=now, expires_at=now + timedelta(hours=1)),
            SecretStr("synthetic"),
        )
        self.id = self.call("GET", "/session/bootstrap")["profile_summary"]["user_id"]

    def call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        key: str | None = None,
        expect: int | None = None,
        **ids: str,
    ) -> dict[str, Any]:
        self.client.app.dependency_overrides[get_authenticated_request] = lambda: self.identity
        template = "/v1" + path
        response = self.client.request(
            method,
            template.format(**ids),
            json=body,
            headers={
                "X-Correlation-ID": str(uuid4()),
                "X-Client-Version": "1.0.0",
                "X-Platform": "android",
                "Idempotency-Key": key or str(uuid4()),
            },
        )
        operation = SPEC["paths"][template.split("?")[0]][method.lower()]
        self.operations.add(operation["operationId"])
        status = response.status_code
        expected = status == expect if expect else 200 <= status < 300
        if not expected:
            code = response.json().get("error", {}).get("code") if response.content else None
            pytest.fail(
                f"{operation['operationId']} returned {status} ({code}), "
                f"expected {expect or 'success'}"
            )
        contract = operation["responses"][str(status)]
        if status == 204:
            assert not response.content
            return {}
        data = response.json()
        schema = contract["content"]["application/json"]["schema"]
        validator = Draft202012Validator({"components": SPEC["components"], **schema})
        for error in validator.iter_errors(data):
            pytest.fail(f"{operation['operationId']} response {error.json_path}: {error.validator}")
        if status >= 400:
            assert data["error"]["request_id"] == response.headers["X-Request-ID"]
        return data

    def grant_consent(self) -> None:
        for policy in ("terms", "privacy", "material_processing", "model_processing"):
            self.call(
                "POST",
                "/consent/acceptances",
                dict(policy_id=policy, policy_version="1.0", accepted_scopes=[policy]),
            )


def test_learning_journey(
    database: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEMORA_EXPORT_STORAGE_DIR", str(tmp_path))
    settings = Settings(
        _env_file=None,
        database_url=os.environ["MEMORA_TEST_DATABASE_URL"],
        object_storage_provider="memory",
        extraction_provider="deterministic",
        ingestion_encryption_key=SecretStr(INGESTION_KEY),
        device_encryption_key=SecretStr(INGESTION_KEY),
        device_fingerprint_key=SecretStr(INGESTION_KEY),
        consent_terms_version="1.0",
        consent_privacy_version="1.0",
        consent_material_processing_version="1.0",
        consent_model_processing_version="1.0",
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        owner, other = Student(client), Student(client)
        assert owner.id != other.id

        assert other.call("GET", "/profile")["user_id"] == other.id
        device = owner.call(
            "POST",
            "/devices",
            dict(
                installation_id=str(uuid4()),
                platform="android",
                push_token=str(uuid4()),
                locale="en",
                timezone="Asia/Colombo",
                app_version="1.0.0",
            ),
        )
        other.call("DELETE", "/devices/{device_id}", device_id=device["id"], expect=204)
        with database.connect() as conn:
            assert (
                conn.scalar(
                    text(
                        "SELECT count(*) FROM device_registrations "
                        "WHERE id=:id AND revoked_at IS NULL"
                    ),
                    {"id": device["id"]},
                )
                == 1
            )
        file = dict(
            declared_name="notes.pdf",
            declared_media_type="application/pdf",
            byte_size=len(PDF),
            content_sha256=hashlib.sha256(PDF).hexdigest(),
        )
        body = dict(
            subject_id=str(SUBJECT_ID),
            input_type="pdf",
            learned_at=datetime.now(UTC).isoformat(),
            client_operation_id=str(uuid4()),
            files=[file],
        )
        key = str(uuid4())
        denied = owner.call("POST", "/learning-updates", body, expect=403)
        assert denied["error"]["code"] == "consent_required"
        owner.grant_consent()
        other.grant_consent()
        owner.call("POST", "/learning-updates", {**body, "user_id": other.id}, expect=422)
        update = owner.call("POST", "/learning-updates", body, key=key)
        assert owner.call("POST", "/learning-updates", body, key=key)["id"] == update["id"]
        mismatch = owner.call(
            "POST",
            "/learning-updates",
            {**body, "client_operation_id": str(uuid4())},
            key=key,
            expect=409,
        )
        assert mismatch["error"]["code"] == "idempotency_key_reused"
        path = "/learning-updates/{update_id}"
        uid = update["id"]
        grant = owner.call("POST", path + "/uploads", file, update_id=uid)
        upload_id = grant["upload_id"]
        service = get_ingestion_service(settings)
        upload = service.repository.get_upload(owner.identity.context, UUID(uid), UUID(upload_id))
        service.storage.put_object(upload["object_key"], PDF, "application/pdf")
        finalize = dict(
            observed_size=len(PDF),
            content_sha256=file["content_sha256"],
            client_operation_id=str(uuid4()),
        )
        finish = path + "/uploads/{upload_id}/finalize"
        for method, suffix, payload in [
            ("GET", "", None),
            ("PATCH", "", {"version": 1, "manual_text": "Synthetic"}),
            ("DELETE", "", None),
            ("POST", "/uploads", file),
            ("POST", "/retry", {"stage": "extraction"}),
            ("GET", "/candidates", None),
            ("GET", "/preview", None),
            ("POST", "/commit", None),
        ]:
            other.call(method, path + suffix, payload, update_id=uid, expect=404)
        other.call("POST", finish, finalize, update_id=uid, upload_id=upload_id, expect=404)
        key = str(uuid4())
        for _ in range(2):
            owner.call("POST", finish, finalize, update_id=uid, upload_id=upload_id, key=key)
        worker = IngestionWorker(
            database,
            settings,
            storage=service.storage,
            protector=None,
            extractor=FakeFileProvider(),
            worker_id=f"contract-{uuid4()}",
        )
        assert worker.run_once()
        assert owner.call("GET", path, update_id=uid)["status"] == "verification_required"
        candidate = owner.call("GET", path + "/candidates", update_id=uid)["items"][0]
        decisions = {
            "decisions": [
                dict(
                    candidate_id=candidate["id"],
                    candidate_version=candidate["candidate_version"],
                    decision="accept",
                )
            ]
        }
        for student, status in [(other, 404), (owner, None)]:
            student.call(
                "POST", path + "/verification-decisions", decisions, update_id=uid, expect=status
            )
        commit = owner.call("POST", path + "/commit", update_id=uid)
        assert owner.call("GET", path, update_id=uid)["status"] == "committed"
        assert worker.run_once()
        concept, _ = prepare_due_work(database, UUID(owner.id))
        mission = owner.call("GET", "/missions/today")["mission"]
        assert mission

        route = "/missions/{mission_id}"
        mid = mission["id"]
        for method, suffix in [
            ("GET", ""),
            ("POST", "/start"),
            ("POST", "/pause"),
            ("POST", "/complete"),
            ("GET", "/results"),
        ]:
            other.call(method, route + suffix, mission_id=mid, expect=404)
        key = str(uuid4())
        start = owner.call("POST", route + "/start", key=key, mission_id=mid)
        assert owner.call("POST", route + "/start", key=key, mission_id=mid) == start
        item_path = route + "/items/{item_id}"
        ids = dict(mission_id=mid, item_id=start["mission"]["current_item_id"])
        item = owner.call("GET", item_path, **ids)
        assert item["result"] is None
        assert not {"expected_answer", "rubric", "correct_answer"} & item["question"].keys()
        assert all("is_correct" not in option for option in item["question"]["options"])
        version = item["question"]["question_version_id"]
        answer = dict(
            client_operation_id=str(uuid4()),
            question_version_id=version,
            answered_at=datetime.now(UTC).isoformat(),
            offline_submission=True,
            response=dict(type="single_choice", option_keys=["b"]),
        )
        for method, suffix, payload in [
            ("GET", "", None),
            ("POST", "/skip", None),
            ("POST", "/attempts", answer),
        ]:
            other.call(method, item_path + suffix, payload, expect=404, **ids)
        attempt = owner.call("POST", item_path + "/attempts", answer, **ids)
        # Recover a lost response through a new application instance and session bootstrap.
        restarted = create_app()
        restarted.dependency_overrides[get_settings] = lambda: settings
        with TestClient(restarted) as fresh_client:
            resumed = Student(fresh_client, owner.identity)
            assert resumed.id == owner.id
            replay = resumed.call("POST", item_path + "/attempts", answer, **ids)
        assert replay["attempt_id"] == attempt["attempt_id"]
        changed = {**answer, "response": dict(type="single_choice", option_keys=["a"])}
        assert (
            owner.call("POST", item_path + "/attempts", changed, expect=409, **ids)["error"]["code"]
            == "idempotency_key_reused"
        )
        seed_mission_reward(database)
        key = str(uuid4())
        completed = owner.call("POST", route + "/complete", key=key, mission_id=mid)
        assert owner.call("POST", route + "/complete", key=key, mission_id=mid) == completed
        with database.begin() as conn:
            conn.execute(text("SET LOCAL ROLE memora_worker"))
            enqueue_outbox_backlog(conn, now=datetime.now(UTC))
            enqueue_engagement_backlog(conn, now=datetime.now(UTC))
        run_jobs(database, JOB_TYPE_MEMORY_PROCESS_EVENT)
        run_jobs(database, ENGAGEMENT_JOB_TYPE)
        # This question maps to one concept. Follow the original operation through
        # the durable worker boundary to its scheduling decision.
        with database.connect() as conn:
            rows = conn.execute(
                text("""
                    SELECT a.id, d.concept_id
                    FROM attempts a
                    JOIN outbox_events o ON o.aggregate_id=a.id
                        AND o.event_type='mission.attempt_graded'
                    JOIN memory_events e ON e.source_id=a.id AND e.user_id=a.user_id
                    JOIN memory_decisions d ON d.trigger_event_id=e.id AND d.user_id=e.user_id
                    WHERE a.client_operation_id=:operation AND a.user_id=:owner
                """),
                {"operation": answer["client_operation_id"], "owner": owner.id},
            ).all()
            assert rows == [(UUID(attempt["attempt_id"]), concept)]
        with database.connect() as conn:
            assert (
                conn.scalar(
                    text("""SELECT count(*) FROM xp_ledger x JOIN outbox_events e
                ON x.source_event_id=e.id WHERE e.event_type='mission.completed'
                AND e.aggregate_id=:mid AND x.user_id=:owner"""),
                    {"mid": mid, "owner": owner.id},
                )
                == 1
            )
        assert (
            owner.call("GET", route + "/results", mission_id=mid)["engagement_status"] == "applied"
        )
        assert owner.call("GET", "/home")["xp_balance"] > 0
        assert other.call("GET", "/home")["xp_balance"] == 0
        assert owner.call("GET", "/seabed")["reefs"]
        reef = "/seabed/reefs/{subject_id}"
        assert owner.call("GET", reef, subject_id=str(SUBJECT_ID))["rewards"]
        assert not other.call("GET", reef, subject_id=str(SUBJECT_ID))["rewards"]
        reward = owner.call("GET", "/rewards")["items"][0]
        assert not other.call("GET", "/rewards")["items"]
        other.call(
            "PATCH",
            "/rewards/{reward_grant_id}",
            {
                "version": reward["version"],
                "subject_id": str(SUBJECT_ID),
                "placement_slot": "slot-1",
            },
            reward_grant_id=reward["grant_id"],
            expect=404,
        )
        report_path = "/questions/{question_version_id}/reports"
        report_body = {"report_type": "question_error", "attempt_id": attempt["attempt_id"]}
        other.call("POST", report_path, report_body, question_version_id=version, expect=404)
        report = owner.call("POST", report_path, report_body, question_version_id=version)
        other.call("GET", "/question-reports/{report_id}", report_id=report["id"], expect=404)
        assert not other.call("GET", "/question-reports")["items"]
        assert (
            owner.call("GET", "/question-reports/{report_id}", report_id=report["id"])["id"]
            == report["id"]
        )
        second = owner.call(
            "POST", "/learning-updates", {**body, "client_operation_id": str(uuid4())}
        )
        check_page(owner, other, "/learning-updates", second["id"], uid)
        events = [
            f"v1 {name} " + hashlib.sha256(f"v1/{name}/{resource}".encode()).hexdigest()
            for name, resource in [
                ("material_submitted", uid),
                ("material_submitted", second["id"]),
                ("path_committed", commit["knowledge_commit_id"]),
                ("mission_started", mid),
                ("answer_acknowledged", attempt["attempt_id"]),
                ("mission_completed", mid),
                ("report_submitted", report["id"]),
            ]
        ]
        assert reconcile(database, UUID(owner.id), events)["answer_acknowledged"] == 1
        for invalid in (events[:-1], events + events[:1]):
            with pytest.raises(ValueError, match="Event mismatch"):
                reconcile(database, UUID(owner.id), invalid)
        another = owner.call(
            "POST", report_path, {"report_type": "accessibility"}, question_version_id=version
        )
        check_page(owner, other, "/question-reports", another["id"], report["id"])
        progress = "/subjects/{subject_id}/concept-progress?limit=1&horizon_days=30"
        subject = str(SUBJECT_ID)
        first = owner.call("GET", progress, subject_id=subject)
        assert first["has_more"]
        next_page = progress + "&cursor=" + first["next_cursor"]
        assert owner.call("GET", next_page, subject_id=subject)["items"] != first["items"]
        assert (
            other.call("GET", next_page, subject_id=subject, expect=400)["error"]["code"]
            == "invalid_cursor"
        )
        history = "/concepts/{concept_id}/history"
        owner.call("GET", history, concept_id=str(concept))
        other.call("GET", history, concept_id=str(concept), expect=404)
        for user in (owner, other):
            home = user.call("GET", "/home")
            date = home["local_date"]
            user.call("GET", f"/progress/statistics?start={date}&end={date}&timezone=Asia/Colombo")
            user.call("GET", "/profile/preferences")
            user.call("GET", "/consent")
        owner.call(
            "PATCH",
            "/rewards/{reward_grant_id}",
            {"version": reward["version"], "subject_id": subject, "placement_slot": "foreground"},
            reward_grant_id=reward["grant_id"],
        )
        fresh = owner.identity
        owner.identity = replace(fresh, context=replace(fresh.context, authenticated_at=None))
        export = "/privacy/exports"
        for protected in ("/session/revoke", "/privacy/deletions"):
            assert (
                owner.call("POST", protected, {}, expect=403)["error"]["code"]
                == "recent_authentication_required"
            )
        denied = owner.call("POST", export, {}, expect=403)
        assert denied["error"]["code"] == "recent_authentication_required"
        owner.identity = fresh
        request = owner.call("POST", export, {})
        run_jobs(database, "privacy.export")
        other.call("GET", export + "/{request_id}", request_id=request["id"], expect=404)
        for _ in range(2):
            assert (
                owner.call("GET", export + "/{request_id}", request_id=request["id"])["status"]
                == "completed"
            )
        other.call("PATCH", "/profile", {"version": 1, "display_name": "Synthetic learner"})
        other.call(
            "PATCH",
            "/profile/preferences",
            {"version": 1, "accessibility": {"reduced_motion": True}},
        )
        assert owner.call("GET", "/profile")["display_name"] != "Synthetic learner"
        assert not owner.call("GET", "/profile/preferences")["accessibility"]["reduced_motion"]
        check_rls(database, owner, other)
        deletion = "/privacy/deletions"
        delete = owner.call("POST", deletion, {"confirmed": True})
        other.call("GET", deletion + "/{request_id}", request_id=delete["id"], expect=404)
        other.call(
            "POST", deletion + "/{request_id}/cancel", {}, request_id=delete["id"], expect=404
        )

        private = {
            operation["operationId"]
            for path, methods in SPEC["paths"].items()
            if path.startswith("/v1/")
            for operation in methods.values()
            if "operationId" in operation
        }
        assert owner.operations | other.operations == private

        # This synthetic archive otherwise remains eligible for the next
        # test's global expiry sweep. Clean only the journey's own request.
        from memora.modules.privacy.storage import delete_export_archive, export_archive_exists

        export_id = UUID(request["id"])
        delete_export_archive(export_id)
        assert not export_archive_exists(export_id)
        with database.begin() as conn:
            conn.execute(text("SET LOCAL ROLE memora_worker"))
            conn.execute(
                text("SELECT memora_mark_export_archives_deleted(ARRAY[:id]::uuid[], now())"),
                {"id": export_id},
            )


def run_jobs(engine: Engine, kind: str) -> None:
    for _ in range(20):
        result = process_next_job(
            engine, now=datetime.now(UTC), lease_owner="contract", job_types=(kind,)
        )
        if result == "idle":
            return
        assert result == "succeeded"
    pytest.fail("Worker backlog did not drain")


def check_page(owner: Student, other: Student, path: str, latest: str, previous: str) -> None:
    first = owner.call("GET", path + "?limit=1")
    assert [row["id"] for row in first["items"]] == [latest]
    assert first["has_more"] and first["next_cursor"]
    page = path + "?limit=1&cursor=" + first["next_cursor"]
    last = owner.call("GET", page)
    assert [row["id"] for row in last["items"]] == [previous]
    assert not last["has_more"] and last["next_cursor"] is None
    assert other.call("GET", page, expect=400)["error"]["code"] == "invalid_cursor"
    assert (
        owner.call("GET", path + "?cursor=invalid", expect=400)["error"]["code"] == "invalid_cursor"
    )


def check_rls(database: Engine, owner: Student, other: Student) -> None:
    # Use populated rows and a positive control for each table. A table with
    # no test data or a role that cannot read any row must not pass by default.
    tables = (
        "user_profiles",
        "consent_records",
        "notification_preferences",
        "device_registrations",
        "learning_updates",
        "source_uploads",
        "extraction_candidates",
        "verification_requests",
        "verification_decisions",
        "knowledge_commits",
        "learner_concept_states",
        "memory_events",
        "memory_decisions",
        "missions",
        "mission_items",
        "attempts",
        "question_reports",
        "xp_ledger",
        "streak_days",
        "reward_grants",
        "reward_placements",
        "reef_projections",
        "privacy_requests",
        "idempotency_records",
    )
    with database.begin() as conn:
        conn.execute(text("SET LOCAL ROLE memora_api"))
        for principal, visible in [(owner, True), (other, False)]:
            conn.execute(
                text("SELECT set_config('memora.user_id', :id, true)"), {"id": principal.id}
            )
            for table in tables:
                count = conn.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE user_id=:id"), {"id": owner.id}
                )
                assert bool(count) == visible, table
        assert (
            conn.execute(
                text("UPDATE user_profiles SET display_name='Synthetic' WHERE user_id=:id"),
                {"id": owner.id},
            ).rowcount
            == 0
        )

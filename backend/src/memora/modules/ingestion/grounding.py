"""T37 independent deterministic grounding checks for mapped candidates.

Mapping produces candidate evidence. Grounding independently re-checks every
claimed curriculum pair against the authorized catalog snapshot before the
student sees it, and fails closed to review on any doubt. Model output never
sets authoritative state directly.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from memora.modules.curriculum.retrieval import Catalog, Status, normalize
from memora.modules.ingestion.extraction import ExtractedCandidate

GROUNDING_SCHEMA_VERSION = "1"
GROUNDING_POLICY = "physics-grounding-v1"
_APPROVED_MAPPING_REASONS = frozenset({"exact", "semantic", "graph_supported_alias"})
_ID_FIELDS = ("concept_id", "concept_version_id")


def _grounding(status: str, reason: str) -> dict[str, str]:
    return {
        "schema_version": GROUNDING_SCHEMA_VERSION,
        "policy": GROUNDING_POLICY,
        "status": status,
        "reason": reason,
    }


def _extract_pair(payload: dict[str, Any]) -> tuple[tuple[UUID, UUID] | None, bool]:
    raw_concept = payload.get("concept_id")
    raw_version = payload.get("concept_version_id")
    has_any = any(value not in (None, "") for value in (raw_concept, raw_version))
    if not isinstance(raw_concept, str) or not isinstance(raw_version, str):
        return None, has_any
    if not raw_concept.strip() or not raw_version.strip():
        return None, has_any
    try:
        return (UUID(raw_concept), UUID(raw_version)), True
    except (TypeError, ValueError):
        return None, True


def _mapping_version_matches(mapping: dict[str, Any], version_id: UUID) -> bool:
    raw = mapping.get("version_id")
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        return UUID(raw) == version_id
    except (TypeError, ValueError):
        return False


def _objective_mismatch(
    payload: dict[str, Any], mapping: dict[str, Any], catalog_row: dict[str, Any]
) -> bool:
    expected = str(catalog_row["objective_id"])
    checks = (
        (payload, ("objective_id", "learning_objective_id")),
        (mapping, ("objective", "objective_id")),
    )
    for container, keys in checks:
        for key in keys:
            value = container.get(key)
            if value not in (None, "") and str(value) != expected:
                return True
    return False


def _unique_exact_phrase(payload: dict[str, Any], catalog: Catalog, version_id: UUID) -> bool:
    phrase = payload.get("matched_alias") or payload.get("title")
    if not isinstance(phrase, str) or len(normalize(phrase)) <= 1:
        return False
    exact = catalog.exact(phrase)
    return len(exact) == 1 and version_id in exact


def _fail_candidate(
    candidate: ExtractedCandidate,
    payload: dict[str, Any],
    locator: dict[str, Any],
    mapping: dict[str, Any] | None,
    reason: str,
) -> ExtractedCandidate:
    for key in _ID_FIELDS:
        payload.pop(key, None)
    if mapping is None:
        updated_mapping: dict[str, Any] = {
            "status": Status.VERIFY.value,
            "reason": "missing_mapping",
        }
    else:
        updated_mapping = dict(mapping)
        updated_mapping["status"] = Status.VERIFY.value
        if not updated_mapping.get("reason") or not isinstance(updated_mapping.get("reason"), str):
            updated_mapping["reason"] = reason
        updated_mapping.pop("version_id", None)
    locator["mapping"] = updated_mapping
    locator["grounding"] = _grounding(Status.VERIFY.value, reason)
    return replace(candidate, payload=payload, source_locator=locator)


def _collect_conflicts(candidates: Sequence[ExtractedCandidate], catalog: Catalog) -> set[UUID]:
    versions: set[UUID] = set()
    for candidate in candidates:
        if candidate.candidate_type != "concept" or not isinstance(candidate.payload, dict):
            continue
        pair, _ = _extract_pair(candidate.payload)
        if pair is not None and catalog.valid_pair(*pair):
            versions.add(pair[1])
    return catalog.conflicting_versions(versions)


def ground_candidates(
    candidates: Sequence[ExtractedCandidate], catalog: Catalog
) -> list[ExtractedCandidate]:
    """Independently verify candidate mappings against the catalog snapshot."""
    conflicts = _collect_conflicts(candidates, catalog)
    grounded: list[ExtractedCandidate] = []
    for candidate in candidates:
        payload = dict(candidate.payload) if isinstance(candidate.payload, dict) else {}
        locator = (
            dict(candidate.source_locator) if isinstance(candidate.source_locator, dict) else {}
        )

        if candidate.candidate_type != "concept":
            stripped = any(key in payload for key in _ID_FIELDS)
            for key in _ID_FIELDS:
                payload.pop(key, None)
            if "mapping" in locator:
                locator.pop("mapping", None)
                stripped = True
            if stripped:
                locator["uncertain"] = True
            locator["grounding"] = _grounding("not_applicable", "non_concept")
            grounded.append(replace(candidate, payload=payload, source_locator=locator))
            continue

        mapping_raw = locator.get("mapping")
        mapping = dict(mapping_raw) if isinstance(mapping_raw, dict) else None
        mapping_status = (
            str(mapping.get("status"))
            if mapping is not None and mapping.get("status") is not None
            else None
        )
        raw_reason = mapping.get("reason") if mapping is not None else None
        mapping_reason = (
            str(raw_reason) if isinstance(raw_reason, str) and raw_reason.strip() else None
        )

        if mapping is None:
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "missing_mapping")
            )
            continue
        if mapping_reason == "contradiction":
            grounded.append(_fail_candidate(candidate, payload, locator, mapping, "contradiction"))
            continue

        pair, has_any_ids = _extract_pair(payload)

        if mapping_status == Status.VERIFY.value and mapping_reason == "uncertain_source":
            if pair is None:
                reason = "missing_ids" if not has_any_ids else "unapproved_pair"
                grounded.append(_fail_candidate(candidate, payload, locator, mapping, reason))
                continue
            if pair[1] in conflicts:
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "contradiction")
                )
                continue
            if not catalog.valid_pair(*pair):
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "unapproved_pair")
                )
                continue
            if not _mapping_version_matches(mapping, pair[1]):
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "version_mismatch")
                )
                continue
            row = catalog.versions.get(pair[1])
            if row is None:
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "unapproved_pair")
                )
                continue
            if _objective_mismatch(payload, mapping, row):
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "objective_mismatch")
                )
                continue
            if not _unique_exact_phrase(payload, catalog, pair[1]):
                grounded.append(
                    _fail_candidate(candidate, payload, locator, mapping, "uncertain_source")
                )
                continue
            locator["grounding"] = _grounding(
                Status.VERIFY.value,
                "uncertain_source",
            )
            grounded.append(replace(candidate, payload=payload, source_locator=locator))
            continue

        if mapping_status != Status.RESOLVED.value:
            grounded.append(
                _fail_candidate(
                    candidate, payload, locator, mapping, mapping_reason or "unverified_mapping"
                )
            )
            continue
        if mapping_reason not in _APPROVED_MAPPING_REASONS:
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "unapproved_mapping")
            )
            continue
        if not has_any_ids:
            grounded.append(_fail_candidate(candidate, payload, locator, mapping, "missing_ids"))
            continue
        if pair is None:
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "unapproved_pair")
            )
            continue
        if pair[1] in conflicts:
            grounded.append(_fail_candidate(candidate, payload, locator, mapping, "contradiction"))
            continue
        if not catalog.valid_pair(*pair):
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "unapproved_pair")
            )
            continue
        row = catalog.versions.get(pair[1])
        if row is None:
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "unapproved_pair")
            )
            continue
        if not _mapping_version_matches(mapping, pair[1]):
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "version_mismatch")
            )
            continue
        if _objective_mismatch(payload, mapping, row):
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "objective_mismatch")
            )
            continue
        if locator.get("uncertain") is True or locator.get("uncertain_reasons"):
            grounded.append(
                _fail_candidate(candidate, payload, locator, mapping, "uncertain_source")
            )
            continue
        locator["grounding"] = _grounding("confirmed", "verified")
        grounded.append(replace(candidate, payload=payload, source_locator=locator))

    return grounded


__all__ = ["GROUNDING_POLICY", "GROUNDING_SCHEMA_VERSION", "ground_candidates"]

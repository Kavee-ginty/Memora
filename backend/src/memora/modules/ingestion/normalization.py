"""T37 deterministic normalization of extracted candidate evidence.

Normalization turns untrusted provider output into bounded, JSON-safe candidate
evidence before mapping. It never invents curriculum identifiers and never
upgrades uncertain evidence to accepted state.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from memora.modules.ingestion.constants import (
    CANDIDATE_SCHEMA_VERSION,
    CANDIDATE_TYPES,
    MAX_CANDIDATE_TITLE_CHARS,
    MAX_MANUAL_TEXT_CHARS,
    MAX_SOURCE_LOCATOR_BYTES,
)
from memora.modules.ingestion.extraction import ExtractedCandidate

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TYPE_ALIASES: dict[str, str] = {
    "concept": "concept",
    "idea": "concept",
    "principle": "concept",
    "definition": "concept",
    "claim": "claim",
    "statement": "claim",
    "fact": "claim",
    "proposition": "claim",
    "edge": "edge",
    "relationship": "edge",
    "relation": "edge",
    "link": "edge",
    "formula": "formula",
    "equation": "formula",
    "variable": "variable",
    "symbol": "variable",
    "quantity": "variable",
    "unit": "unit",
    "measurement_unit": "unit",
    "diagram": "diagram",
    "figure": "diagram",
    "graph": "diagram",
    "example": "example",
    "worked_example": "example",
    "sample": "example",
}
_TEXT_FIELDS = frozenset(
    {
        "title",
        "matched_alias",
        "statement",
        "text",
        "definition",
        "summary",
        "explanation",
        "condition",
        "conditions",
        "units",
        "example",
    }
)
_ID_FIELDS = ("concept_id", "concept_version_id")
_LOCATOR_KINDS = frozenset({"page", "text_range", "region"})
_LOCATOR_CORE_FIELDS = (
    "schema_version",
    "kind",
    "page",
    "region_id",
    "region_type",
    "derivative_id",
    "char_start",
    "char_end",
    "bbox",
    "start",
    "end",
    "uncertain",
    "uncertain_reasons",
)
_MAX_PAYLOAD_DEPTH = 6
_MAX_PAYLOAD_KEYS = 64
_MAX_LIST_ITEMS = 64
_MAX_LOCATOR_KEYS = 24
_MAX_LOCATOR_LIST_ITEMS = 8
_MAX_LOCATOR_DEPTH = 3
_MAX_LOCATOR_STRING = 240
_MAX_REASONS = 12


def _clean_text(value: str, max_chars: int) -> tuple[str, bool]:
    cleaned = _CONTROL_CHAR_RE.sub("", value).strip()
    if len(cleaned) > max_chars:
        return cleaned[:max_chars].strip(), True
    return cleaned, False


def _clean_value(
    value: Any,
    *,
    depth: int,
    max_strings: int,
    max_list_items: int,
    max_keys: int,
    budget: list[int] | None = None,
) -> tuple[Any, bool]:
    if value is None or isinstance(value, bool):
        return value, False
    if isinstance(value, int):
        return value, False
    if isinstance(value, float):
        if not math.isfinite(value):
            return None, True
        return value, False
    if isinstance(value, str):
        limit = max_strings
        if budget is not None:
            if budget[0] <= 0:
                return "", True
            limit = min(limit, budget[0])
        cleaned, truncated = _clean_text(value, limit)
        if budget is not None:
            budget[0] -= len(cleaned)
        return cleaned, truncated or (budget is not None and truncated)
    if isinstance(value, Mapping):
        if depth >= _MAX_PAYLOAD_DEPTH:
            return None, True
        result: dict[str, Any] = {}
        changed = False
        for index, (raw_key, raw_value) in enumerate(value.items()):
            if index >= max_keys:
                changed = True
                break
            if not isinstance(raw_key, str):
                changed = True
                continue
            key, key_truncated = _clean_text(raw_key, 120)
            if not key:
                changed = True
                continue
            changed = changed or key_truncated
            cleaned, value_changed = _clean_value(
                raw_value,
                depth=depth + 1,
                max_strings=max_strings,
                max_list_items=max_list_items,
                max_keys=max_keys,
                budget=budget,
            )
            if cleaned is None and raw_value is not None:
                changed = True
                continue
            if value_changed:
                changed = True
            result[key] = cleaned
        return result, changed
    if isinstance(value, (list, tuple)):
        if depth >= _MAX_PAYLOAD_DEPTH:
            return None, True
        result_list: list[Any] = []
        changed = len(value) > max_list_items
        for raw_item in list(value)[:max_list_items]:
            cleaned, item_changed = _clean_value(
                raw_item,
                depth=depth + 1,
                max_strings=max_strings,
                max_list_items=max_list_items,
                max_keys=max_keys,
                budget=budget,
            )
            if item_changed:
                changed = True
            result_list.append(cleaned)
        return result_list, changed
    if isinstance(value, UUID):
        return str(value), False
    return None, True


def _clean_identifier(value: Any) -> str | None:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return str(value)
    if not isinstance(value, str):
        return None
    cleaned, _ = _clean_text(value, 120)
    return cleaned or None


def _normalize_candidate_type(raw_type: Any, reasons: list[str]) -> str:
    raw = raw_type if isinstance(raw_type, str) else ""
    key = re.sub(r"[\s-]+", "_", raw.strip().casefold())
    normalized = _TYPE_ALIASES.get(key)
    if normalized is None and key in CANDIDATE_TYPES:
        normalized = key
    if normalized is None:
        reasons.append("unknown_candidate_type")
        return "claim"
    return normalized


def _normalize_confidence(raw_confidence: Any, reasons: list[str]) -> float:
    if isinstance(raw_confidence, bool) or not isinstance(raw_confidence, (int, float)):
        reasons.append("invalid_confidence")
        return 0.0
    number = float(raw_confidence)
    if not math.isfinite(number):
        reasons.append("invalid_confidence")
        return 0.0
    if number < 0.0:
        reasons.append("confidence_clamped")
        return 0.0
    if number > 1.0:
        reasons.append("confidence_clamped")
        return 1.0
    return number


def _normalize_payload(raw_payload: Any, reasons: list[str]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if not isinstance(raw_payload, Mapping):
        reasons.append("invalid_payload")
        payload["schema_version"] = CANDIDATE_SCHEMA_VERSION
        return payload

    budget = [MAX_MANUAL_TEXT_CHARS * 4]
    for key in _ID_FIELDS:
        if key not in raw_payload:
            continue
        identifier = _clean_identifier(raw_payload[key])
        if identifier is None:
            reasons.append("invalid_identifier")
        else:
            payload[key] = identifier

    for index, (raw_key, raw_value) in enumerate(raw_payload.items()):
        if index >= _MAX_PAYLOAD_KEYS:
            reasons.append("payload_truncated")
            break
        if not isinstance(raw_key, str) or raw_key in _ID_FIELDS:
            continue
        key, key_truncated = _clean_text(raw_key, 120)
        if not key:
            reasons.append("invalid_payload_key")
            continue
        if key == "schema_version":
            continue
        if key_truncated:
            reasons.append("payload_truncated")
        if key in _TEXT_FIELDS and not isinstance(raw_value, str):
            reasons.append("invalid_payload_field")
            continue
        string_limit = (
            MAX_CANDIDATE_TITLE_CHARS
            if key in {"title", "matched_alias"}
            else MAX_MANUAL_TEXT_CHARS
        )
        cleaned, changed = _clean_value(
            raw_value,
            depth=0,
            max_strings=string_limit,
            max_list_items=_MAX_LIST_ITEMS,
            max_keys=_MAX_PAYLOAD_KEYS,
            budget=budget,
        )
        if cleaned is None and raw_value is not None:
            reasons.append("invalid_payload_value")
            continue
        if changed:
            truncation_reason = (
                "title_truncated" if key in {"title", "matched_alias"} else "payload_truncated"
            )
            reasons.append(truncation_reason)
        payload[key] = cleaned

    payload["schema_version"] = CANDIDATE_SCHEMA_VERSION
    return payload


def _coerce_int(value: Any, *, minimum: int) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            return None
        number = int(value)
    elif isinstance(value, str):
        cleaned, _ = _clean_text(value, 30)
        if not cleaned.lstrip("+-").isdigit():
            return None
        number = int(cleaned)
    else:
        return None
    if number < minimum:
        return None
    return number


def _clean_locator_string(value: Any, reasons: list[str], reason: str) -> str | None:
    if not isinstance(value, str):
        reasons.append(reason)
        return None
    cleaned, truncated = _clean_text(value, _MAX_LOCATOR_STRING)
    if not cleaned:
        reasons.append(reason)
        return None
    if truncated:
        reasons.append("locator_truncated")
    return cleaned


def _encode_locator(locator: dict[str, Any]) -> bytes:
    return json.dumps(locator, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _merge_reasons(existing: Any, added: list[str]) -> list[str]:
    merged: list[str] = []
    if isinstance(existing, (list, tuple)):
        for value in existing:
            if isinstance(value, str):
                cleaned, _ = _clean_text(value, 64)
                if cleaned and cleaned not in merged:
                    merged.append(cleaned)
    elif isinstance(existing, str):
        cleaned, _ = _clean_text(existing, 64)
        if cleaned:
            merged.append(cleaned)
    for value in added:
        if value not in merged:
            merged.append(value)
    return merged[:_MAX_REASONS]


def _normalize_locator(raw_locator: Any) -> dict[str, Any]:
    reasons: list[str] = []
    locator: dict[str, Any] = {}
    if not isinstance(raw_locator, Mapping):
        reasons.append("invalid_locator")
        raw_locator = {}

    existing_uncertain = raw_locator.get("uncertain")
    existing_reasons = raw_locator.get("uncertain_reasons")
    if existing_uncertain is not None and not isinstance(existing_uncertain, bool):
        reasons.append("invalid_uncertain_flag")
        existing_uncertain = True
    if not isinstance(existing_reasons, (list, tuple, str)) and existing_reasons is not None:
        reasons.append("invalid_uncertain_reasons")

    for index, (raw_key, raw_value) in enumerate(raw_locator.items()):
        if index >= _MAX_LOCATOR_KEYS:
            reasons.append("locator_truncated")
            break
        if not isinstance(raw_key, str):
            reasons.append("invalid_locator_key")
            continue
        key, key_truncated = _clean_text(raw_key, 64)
        if not key:
            reasons.append("invalid_locator_key")
            continue
        if key_truncated:
            reasons.append("locator_truncated")
        if key in {"uncertain", "uncertain_reasons"}:
            continue
        cleaned, changed = _clean_value(
            raw_value,
            depth=0,
            max_strings=_MAX_LOCATOR_STRING,
            max_list_items=_MAX_LOCATOR_LIST_ITEMS,
            max_keys=_MAX_LOCATOR_KEYS,
        )
        if cleaned is None and raw_value is not None:
            reasons.append("invalid_locator_value")
            continue
        if changed:
            reasons.append("locator_truncated")
        locator[key] = cleaned

    schema_version = locator.get("schema_version")
    if schema_version is not None and schema_version != CANDIDATE_SCHEMA_VERSION:
        reasons.append("unsupported_locator_schema")
    locator["schema_version"] = CANDIDATE_SCHEMA_VERSION

    if "kind" in locator:
        raw_kind = locator["kind"]
        if isinstance(raw_kind, str):
            cleaned_kind, _ = _clean_text(raw_kind, 40)
            kind = cleaned_kind.casefold()
            if kind in _LOCATOR_KINDS:
                locator["kind"] = kind
            else:
                locator.pop("kind")
                reasons.append("unknown_locator_kind")
        else:
            locator.pop("kind")
            reasons.append("unknown_locator_kind")

    for field, minimum, reason in (
        ("page", 1, "invalid_locator_page"),
        ("start", 0, "invalid_locator_bounds"),
        ("end", 0, "invalid_locator_bounds"),
        ("char_start", 0, "invalid_locator_bounds"),
        ("char_end", 0, "invalid_locator_bounds"),
    ):
        if field not in locator:
            continue
        number = _coerce_int(locator[field], minimum=minimum)
        if number is None:
            locator.pop(field)
            reasons.append(reason)
        else:
            locator[field] = number

    if ("start" in raw_locator or "end" in raw_locator) and (
        "start" not in locator or "end" not in locator or locator["end"] <= locator["start"]
    ):
        reasons.append("invalid_text_range")
        locator.pop("start", None)
        locator.pop("end", None)
    if (
        "char_start" in locator
        and "char_end" in locator
        and locator["char_end"] < locator["char_start"]
    ):
        reasons.append("invalid_char_range")
        locator.pop("char_start", None)
        locator.pop("char_end", None)

    if "bbox" in locator:
        bbox = locator["bbox"]
        valid_bbox = (
            isinstance(bbox, list)
            and len(bbox) == 4
            and all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                for value in bbox
            )
        )
        if valid_bbox:
            locator["bbox"] = [float(value) for value in bbox]
        else:
            locator.pop("bbox")
            reasons.append("invalid_bbox")

    for field in ("region_id", "region_type", "derivative_id"):
        if field in locator:
            cleaned = _clean_locator_string(locator[field], reasons, f"invalid_{field}")
            if cleaned is None:
                locator.pop(field)
            else:
                locator[field] = cleaned

    if "kind" not in locator:
        if any(key in locator for key in ("region_id", "region_type", "derivative_id")):
            locator["kind"] = "region"
        elif "page" in locator:
            locator["kind"] = "page"
        elif "start" in locator and "end" in locator:
            locator["kind"] = "text_range"
        else:
            reasons.append("malformed_locator")

    if locator.get("kind") == "text_range" and ("start" not in locator or "end" not in locator):
        reasons.append("malformed_locator")
    if locator.get("kind") == "page" and "page" not in locator:
        reasons.append("malformed_locator")

    merged_reasons = _merge_reasons(existing_reasons, reasons)
    uncertain = existing_uncertain is True or bool(reasons) or bool(merged_reasons)
    if uncertain:
        locator["uncertain"] = True
    if merged_reasons:
        locator["uncertain_reasons"] = merged_reasons

    if len(_encode_locator(locator)) > MAX_SOURCE_LOCATOR_BYTES:
        fallback_reasons = _merge_reasons(merged_reasons, ["locator_oversized"])
        compact = {
            key: locator[key]
            for key in _LOCATOR_CORE_FIELDS
            if key in locator and key not in {"uncertain_reasons"}
        }
        compact["uncertain"] = True
        compact["uncertain_reasons"] = fallback_reasons
        locator = compact
        while (
            len(_encode_locator(locator)) > MAX_SOURCE_LOCATOR_BYTES
            and len(locator["uncertain_reasons"]) > 1
        ):
            locator["uncertain_reasons"] = locator["uncertain_reasons"][-1:]
        for field in ("bbox", "char_end", "char_start", "derivative_id", "region_id", "page"):
            if len(_encode_locator(locator)) <= MAX_SOURCE_LOCATOR_BYTES:
                break
            locator.pop(field, None)
    return locator


def normalize_candidate(candidate: ExtractedCandidate) -> ExtractedCandidate:
    """Return a bounded, JSON-safe candidate without granting new authority."""
    reasons: list[str] = []
    candidate_type = _normalize_candidate_type(candidate.candidate_type, reasons)
    confidence = _normalize_confidence(candidate.confidence, reasons)
    payload = _normalize_payload(candidate.payload, reasons)
    locator = _normalize_locator(candidate.source_locator)
    if reasons:
        locator["uncertain"] = True
        locator["uncertain_reasons"] = _merge_reasons(locator.get("uncertain_reasons"), reasons)
        if len(_encode_locator(locator)) > MAX_SOURCE_LOCATOR_BYTES:
            locator["uncertain_reasons"] = locator["uncertain_reasons"][-1:]
    return replace(
        candidate,
        candidate_type=candidate_type,
        payload=payload,
        source_locator=locator,
        confidence=confidence,
    )


def normalize_candidates(
    candidates: Sequence[ExtractedCandidate],
) -> list[ExtractedCandidate]:
    return [normalize_candidate(candidate) for candidate in candidates]


__all__ = ["normalize_candidate", "normalize_candidates"]

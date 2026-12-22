"""Validation and malicious-payload inspection for declared and observed uploads."""

from __future__ import annotations

import hashlib
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import PurePath

from memora.api.errors import ApiError
from memora.modules.ingestion.constants import (
    ALLOWED_EXTENSIONS,
    ALLOWED_MEDIA_TYPES,
    MAGIC_PREFIXES,
    MAX_FILENAME_CHARS,
)

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ ()\[\]-]+")

MAX_PDF_PAGES = 100
MAX_IMAGE_DIMENSION = 12_000
MAX_IMAGE_PIXELS = 40_000_000
MAX_DECOMPRESSED_STREAM_BYTES = 50 * 1024 * 1024

_DANGEROUS_PDF_TOKENS: tuple[bytes, ...] = (
    b"/JavaScript",
    b"/JS",
    b"/Launch",
    b"/OpenAction",
    b"/AA",
    b"/RichMedia",
    b"/EmbeddedFile",
    b"/EmbeddedFiles",
    b"/XFA",
    b"/Encrypt",
)
_POLYGLOT_PATTERNS: tuple[bytes, ...] = (
    b"<script",
    b"<?php",
    b"#!/bin/",
)
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b(?!s)")
_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)


@dataclass(frozen=True, slots=True)
class FileEvidence:
    declared_name: str
    declared_media_type: str
    detected_media_type: str
    byte_size: int
    content_sha256: str


def sanitize_filename(value: str) -> str:
    """Return a display-safe basename without path components or controls."""

    name = PurePath(value.replace("\\", "/")).name
    name = _CONTROL_CHARACTERS.sub("", name).strip().strip(".")
    name = _SAFE_NAME.sub("_", name)[:MAX_FILENAME_CHARS].strip()
    if not name:
        raise ApiError(
            422, "validation_failed", "Choose a file with a readable name.", "correct_input"
        )
    return name


def media_type_for_filename(name: str) -> str | None:
    suffix = PurePath(name).suffix.lower().lstrip(".")
    return ALLOWED_EXTENSIONS.get(suffix)


def detect_media_type(payload: bytes) -> str | None:
    for prefix, media_type in MAGIC_PREFIXES:
        if not payload.startswith(prefix):
            continue
        return media_type


def validate_declared_media_type(*, declared_name: str, declared_media_type: str) -> str:
    normalized = declared_media_type.split(";", 1)[0].strip().lower()
    if normalized not in ALLOWED_MEDIA_TYPES:
        raise ApiError(
            415, "unsupported_media_type", "Use a PDF, PNG or JPEG file.", "correct_input"
        )
    extension_type = media_type_for_filename(declared_name)
    if extension_type is not None and extension_type != normalized:
        raise ApiError(
            422,
            "validation_failed",
            "The file name does not match the declared file type.",
            "correct_input",
        )
    return normalized


def validate_byte_size(byte_size: int, maximum: int) -> None:
    if byte_size <= 0:
        raise ApiError(422, "validation_failed", "The selected file is empty.", "correct_input")
    if byte_size > maximum:
        raise ApiError(
            413,
            "payload_too_large",
            "The selected file is larger than the allowed limit.",
            "correct_input",
        )


def _reject_malicious_payload(message: str) -> None:
    raise ApiError(422, "validation_failed", message, "correct_input")


def inspect_pdf_safety(payload: bytes) -> None:
    """Reject PDFs with active scripts, encryption, bombs, or excessive pages."""
    lowered = payload.lower()
    for polyglot in _POLYGLOT_PATTERNS:
        if polyglot in lowered:
            _reject_malicious_payload("The uploaded PDF contains unsupported active content.")

    for token in _DANGEROUS_PDF_TOKENS:
        if re.search(rb"(?i)" + re.escape(token) + rb"(?![A-Za-z])", payload):
            _reject_malicious_payload(
                "The uploaded PDF contains active, encrypted, or embedded content."
            )

    pages = len(_PDF_PAGE_RE.findall(payload))
    if pages > MAX_PDF_PAGES:
        _reject_malicious_payload("The uploaded PDF exceeds the maximum allowed page count.")

    total_decompressed = 0
    for match in _PDF_STREAM_RE.finditer(payload):
        stream_bytes = match.group(1)
        if not stream_bytes or not stream_bytes.startswith(b"\x78"):
            continue
        decompressor = zlib.decompressobj()
        try:
            chunk = decompressor.decompress(stream_bytes, MAX_DECOMPRESSED_STREAM_BYTES + 1)
        except zlib.error:
            continue
        total_decompressed += len(chunk)
        if (
            len(chunk) > MAX_DECOMPRESSED_STREAM_BYTES
            or total_decompressed > MAX_DECOMPRESSED_STREAM_BYTES
        ):
            _reject_malicious_payload("The uploaded PDF exceeds safe decompression limits.")


def _validate_image_dimensions(width: int, height: int) -> None:
    if (
        width <= 0
        or height <= 0
        or width > MAX_IMAGE_DIMENSION
        or height > MAX_IMAGE_DIMENSION
        or (width * height) > MAX_IMAGE_PIXELS
    ):
        _reject_malicious_payload("The uploaded image dimensions exceed safe limits.")


def inspect_image_safety(payload: bytes, media_type: str, *, strict: bool = False) -> None:
    """Check PNG/JPEG frame dimensions when present and reject decompression bombs."""
    lowered = payload.lower()
    for polyglot in _POLYGLOT_PATTERNS:
        if polyglot in lowered:
            _reject_malicious_payload("The uploaded image contains unsupported content.")

    if media_type == "image/png" and len(payload) >= 24 and payload[12:16] == b"IHDR":
        width, height = struct.unpack(">II", payload[16:24])
        _validate_image_dimensions(width, height)
    elif media_type == "image/jpeg":
        idx = 2
        length = len(payload)
        while idx + 4 < length:
            if payload[idx] != 0xFF:
                break
            marker = payload[idx + 1]
            idx += 2
            if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                continue
            if idx + 2 > length:
                break
            seg_len = struct.unpack(">H", payload[idx : idx + 2])[0]
            if seg_len < 2 or idx + seg_len > length:
                break
            if marker in {0xC0, 0xC1, 0xC2} and seg_len >= 7:
                height, width = struct.unpack(">HH", payload[idx + 3 : idx + 7])
                _validate_image_dimensions(width, height)
                return
            idx += seg_len
        if strict:
            _reject_malicious_payload("Missing image dimensions.")


def validate_upload_envelope(
    *,
    payload: bytes,
    declared_name: str,
    declared_media_type: str,
    maximum: int,
    expected_sha256: str,
) -> FileEvidence:
    validate_byte_size(len(payload), maximum)
    normalized_declared = validate_declared_media_type(
        declared_name=declared_name, declared_media_type=declared_media_type
    )
    detected = detect_media_type(payload)
    if detected is None:
        raise ApiError(
            415,
            "unsupported_media_type",
            "The file content is not a supported PDF, PNG or JPEG.",
            "correct_input",
        )
    if detected != normalized_declared:
        raise ApiError(
            422,
            "validation_failed",
            "The file content does not match the declared file type.",
            "correct_input",
        )
    digest = hashlib.sha256(payload).hexdigest()
    if digest != expected_sha256.lower():
        raise ApiError(
            422,
            "validation_failed",
            "The uploaded file does not match its checksum.",
            "correct_input",
        )
    return FileEvidence(
        declared_name=sanitize_filename(declared_name),
        declared_media_type=normalized_declared,
        detected_media_type=detected,
        byte_size=len(payload),
        content_sha256=digest,
    )


def validate_upload_bytes(
    *,
    payload: bytes,
    declared_name: str,
    declared_media_type: str,
    maximum: int,
    expected_sha256: str,
    require_screening: bool = False,
) -> FileEvidence:
    evidence = validate_upload_envelope(
        payload=payload,
        declared_name=declared_name,
        declared_media_type=declared_media_type,
        maximum=maximum,
        expected_sha256=expected_sha256,
    )
    detected = evidence.detected_media_type
    if require_screening:
        from memora.modules.ingestion.screen import screen

        screen(payload, detected)
    elif detected == "application/pdf":
        inspect_pdf_safety(payload)
    else:
        inspect_image_safety(payload, detected)

    return evidence


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()

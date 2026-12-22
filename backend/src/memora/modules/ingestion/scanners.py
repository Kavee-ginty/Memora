"""ClamAV (clamd) malware scanner adapter using the INSTREAM protocol (T34)."""

from __future__ import annotations

import os
import socket
import struct

from memora.modules.ingestion.parsing import DocumentParsingError, ScannerUnavailableError

DEFAULT_CLAMAV_PORT = 3310
_CHUNK_SIZE = 64 * 1024


class ClamAvScanner:
    """Fail-closed malware scanner backed by a private clamd TCP service."""

    def __init__(self, host: str, port: int = DEFAULT_CLAMAV_PORT, *, timeout: float = 10.0):
        self.host = host
        self.port = port
        self.timeout = timeout

    def __call__(self, payload: bytes, media_type: str) -> None:
        del media_type
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.settimeout(self.timeout)
                sock.sendall(b"zINSTREAM\0")
                offset = 0
                length = len(payload)
                while offset < length:
                    chunk = payload[offset : offset + _CHUNK_SIZE]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                    offset += len(chunk)
                sock.sendall(struct.pack("!I", 0))
                response = sock.recv(4096).decode("utf-8", errors="ignore").strip("\x00 \r\n")
        except OSError as exc:
            raise ScannerUnavailableError(
                503,
                "temporarily_unavailable",
                "Malware scanner is temporarily unavailable.",
                "retry",
                retryable=True,
                retry_after_seconds=30,
            ) from exc

        if response.endswith("OK"):
            return
        if "FOUND" in response:
            raise DocumentParsingError(
                422,
                "validation_failed",
                "The uploaded file was rejected by malware screening.",
                "correct_input",
            )
        raise ScannerUnavailableError(
            503,
            "temporarily_unavailable",
            "Malware scanner returned an unexpected response.",
            "retry",
            retryable=True,
            retry_after_seconds=30,
        )


def build_scanner_from_env() -> ClamAvScanner | None:
    """Return a ClamAvScanner when MEMORA_CLAMAV_HOST is configured."""
    host = os.environ.get("MEMORA_CLAMAV_HOST", "").strip()
    if not host:
        return None
    raw_port = os.environ.get("MEMORA_CLAMAV_PORT", str(DEFAULT_CLAMAV_PORT)).strip()
    try:
        port = int(raw_port)
    except ValueError:
        port = DEFAULT_CLAMAV_PORT
    return ClamAvScanner(host=host, port=port)

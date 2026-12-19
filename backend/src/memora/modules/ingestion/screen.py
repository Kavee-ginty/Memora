"""Bounded subprocess for deployed upload inspection. No temporary files."""

import socket
import struct
import subprocess
import sys

from memora.api.errors import ApiError


def screen(payload: bytes, media_type: str) -> None:
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-m", "memora.modules.ingestion.screen", media_type],
            input=payload,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={},
            timeout=15,
            check=False,
        )
        if result.returncode == 0:
            return
        if result.returncode == 2:
            raise ApiError(
                422, "validation_failed", "This file failed safety checks.", "correct_input"
            )
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise ApiError(
        503,
        "temporarily_unavailable",
        "File screening is unavailable.",
        "retry",
        retryable=True,
        retry_after_seconds=30,
    )


def scan(stream: socket.socket, payload: bytes) -> bool:
    """ClamAV INSTREAM, accepting only a complete clean response."""
    stream.sendall(b"zINSTREAM\0")
    for i in range(0, len(payload), 65536):
        chunk = payload[i : i + 65536]
        stream.sendall(struct.pack("!I", len(chunk)) + chunk)
    stream.sendall(bytes(4))
    response = b""
    while not response.endswith(b"\0") and len(response) < 512:
        part = stream.recv(512)
        if not part:
            raise OSError
        response += part
    if response.endswith(b" FOUND\0"):
        return False
    if response != b"stream: OK\0":
        raise OSError
    return True


def inspect(payload: bytes, media_type: str) -> None:
    from memora.modules.ingestion.validation import (
        _PDF_PAGE_RE,
        inspect_image_safety,
        inspect_pdf_safety,
    )

    if media_type == "application/pdf":
        if not payload.rstrip().endswith(b"%%EOF") or not _PDF_PAGE_RE.search(payload):
            raise ValueError
        inspect_pdf_safety(payload)
    else:
        if media_type == "image/png" and (
            payload[12:16] != b"IHDR" or not payload.endswith(b"IEND\xaeB`\x82")
        ):
            raise ValueError
        if media_type == "image/jpeg" and not payload.endswith(b"\xff\xd9"):
            raise ValueError
        inspect_image_safety(payload, media_type, strict=True)


def main() -> int:
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    data = sys.stdin.buffer.read()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
        stream.settimeout(5)
        stream.connect("/run/clamav/clamd.ctl")
        if not scan(stream, data):
            return 2
    try:
        inspect(data, sys.argv[1])
    except (ValueError, ApiError):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

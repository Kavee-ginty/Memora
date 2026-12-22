"""OCR provider adapters for T34 document parsing."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from contextlib import suppress

from memora.modules.ingestion.parsing import OcrProvider, OcrResult, UnavailableOcrProvider


def bounded_command(args, payload, timeout, limit, *, env=None):
    """Drain at most limit + 1 bytes while feeding stdin. Kill on timeout or overflow."""
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=os.name == "posix" and env is not None,
    ) as proc:

        def stop():
            with suppress(ProcessLookupError):
                if os.name == "posix" and env is not None:
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()

        def send():
            with suppress(BrokenPipeError, OSError), proc.stdin:
                proc.stdin.write(payload)

        timer = threading.Timer(timeout, stop)
        writer = threading.Thread(target=send)
        timer.start()
        writer.start()
        try:
            output = proc.stdout.read(limit + 1)
            if len(output) > limit:
                raise ValueError("Decoder output limit exceeded")
            if proc.wait() != 0:
                raise ValueError("Decoder process failed")
            return output
        finally:
            timer.cancel()
            if proc.poll() is None:
                stop()
            writer.join()


class TesseractOcrProvider:
    """Local private OCR adapter backed by the tesseract CLI binary."""

    provider_key = "tesseract-cli-v1"

    def __init__(self, *, timeout_seconds: float = 20.0) -> None:
        self.timeout_seconds = timeout_seconds

    def extract_text(
        self,
        *,
        payload: bytes,
        media_type: str,
        page_number: int,
    ) -> OcrResult:
        from memora.modules.ingestion.parsing import DocumentParsingError

        try:
            if media_type == "application/pdf":
                payload = bounded_command(
                    [
                        "pdftoppm",
                        "-png",
                        "-scale-to",
                        "2400",
                        "-f",
                        str(page_number),
                        "-l",
                        str(page_number),
                        "-singlefile",
                        "-",
                    ],
                    payload,
                    self.timeout_seconds,
                    20 * 1024 * 1024,
                )
            text = (
                bounded_command(
                    ["tesseract", "stdin", "stdout", "--oem", "1"],
                    payload,
                    self.timeout_seconds,
                    128 * 1024,
                )
                .decode("utf-8")
                .strip()
            )
        except (OSError, ValueError) as exc:
            raise DocumentParsingError(
                422, "validation_failed", "OCR failed safely.", "correct_input"
            ) from exc
        return OcrResult(
            text=text,
            confidence=0.72 if text else 0.0,
            is_handwritten=False,
            diagram_detected=False,
        )


def build_ocr_provider_from_env() -> OcrProvider:
    """Return TesseractOcrProvider when MEMORA_OCR_PROVIDER=tesseract."""
    configured = os.environ.get("MEMORA_OCR_PROVIDER", "").strip().lower()
    if configured == "tesseract":
        return TesseractOcrProvider()
    return UnavailableOcrProvider()

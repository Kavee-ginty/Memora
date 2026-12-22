"""OCR provider adapters for T34 document parsing."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

from memora.modules.ingestion.parsing import OcrProvider, OcrResult, UnavailableOcrProvider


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
        if not shutil.which("tesseract"):
            return OcrResult(text="", confidence=0.0, is_handwritten=False, diagram_detected=False)
        suffix = ".png" if media_type == "image/png" else ".jpg"
        image_bytes = payload
        if media_type == "application/pdf":
            if not shutil.which("pdftoppm"):
                return OcrResult(
                    text="", confidence=0.0, is_handwritten=False, diagram_detected=False
                )
            with tempfile.TemporaryDirectory() as tmpdir:
                pdf_path = os.path.join(tmpdir, "page.pdf")
                out_prefix = os.path.join(tmpdir, "page")
                with open(pdf_path, "wb") as pdf_file:
                    pdf_file.write(payload)
                try:
                    render = subprocess.run(
                        [
                            "pdftoppm",
                            "-png",
                            "-r",
                            "150",
                            "-f",
                            str(page_number),
                            "-l",
                            str(page_number),
                            "-singlefile",
                            pdf_path,
                            out_prefix,
                        ],
                        capture_output=True,
                        timeout=self.timeout_seconds,
                        check=False,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    return OcrResult(
                        text="", confidence=0.0, is_handwritten=False, diagram_detected=False
                    )
                png_path = f"{out_prefix}.png"
                if render.returncode != 0 or not os.path.exists(png_path):
                    return OcrResult(
                        text="", confidence=0.0, is_handwritten=False, diagram_detected=False
                    )
                with open(png_path, "rb") as img_file:
                    image_bytes = img_file.read()
                suffix = ".png"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(image_bytes)
            tmp.flush()
            try:
                proc = subprocess.run(
                    ["tesseract", tmp.name, "stdout", "--oem", "1"],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                return OcrResult(
                    text="", confidence=0.0, is_handwritten=False, diagram_detected=False
                )
        if proc.returncode != 0:
            return OcrResult(text="", confidence=0.0, is_handwritten=False, diagram_detected=False)
        text = proc.stdout.strip()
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

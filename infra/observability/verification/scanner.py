"""Use a harmless custom ClamAV signature with two otherwise identical PNGs."""

import base64
import hashlib
import struct
import zlib

from memora.api.errors import ApiError
from memora.modules.ingestion.validation import validate_upload_bytes

png = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
for verdict, marker in [(200, b"CLEAN"), (422, b"MEMORA_T23_SYNTHETIC_FLAG")]:
    chunk = b"tEXtComment\0" + marker
    data = (
        struct.pack(">I", len(chunk) - 4) + chunk + struct.pack(">I", zlib.crc32(chunk))
    )
    payload = png[:-12] + data + png[-12:]
    try:
        validate_upload_bytes(
            payload=payload,
            declared_name="test.png",
            declared_media_type="image/png",
            maximum=4096,
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            require_screening=True,
        )
        status = 200
    except ApiError as error:
        status = error.status_code
    print("Upload validation", status, flush=True)
    assert status == verdict

"""Single-use parser. Input and output only travel over anonymous pipes."""

import json
import os
import sys
from dataclasses import asdict


def main():
    memory, strict, timeout = sys.argv[1:]
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (int(memory), int(memory)))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    from memora.modules.ingestion.ocr import TesseractOcrProvider
    from memora.modules.ingestion.parsing import DocumentParsingError, parse_document

    try:
        doc = parse_document(
            payload=sys.stdin.buffer.read(),
            strict_eof=bool(int(strict)),
            ocr_provider=TesseractOcrProvider(timeout_seconds=float(timeout))
            if float(timeout) > 0
            else None,
        )
        print(
            json.dumps(
                {
                    "pages": [asdict(page) for page in doc.pages],
                    "derivative_ids": doc.derivative_ids,
                }
            )
        )
    except DocumentParsingError as exc:
        print(json.dumps({"error": [exc.status_code, exc.code, exc.message, exc.action]}))


if __name__ == "__main__":
    main()

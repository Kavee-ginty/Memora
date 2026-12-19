"""Run only inside the isolated verification stack."""

import json
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from memora.core.config import get_settings
from memora.db.runtime import database_engine
from sqlalchemy import text


def main():
    url = get_settings().database_url
    if url != "postgresql+psycopg://postgres@127.0.0.1/memora_t23_verify_test":
        raise RuntimeError("Expected the isolated loopback test database")
    engine = database_engine(url)
    for cycle in range(240):
        correlation = str(uuid4())
        try:
            for route in ["/health/live", "/v1/profile"]:
                request = Request(
                    "http://127.0.0.1:8000" + route,
                    headers={"X-Correlation-ID": correlation},
                )
                try:
                    with urlopen(request, timeout=3) as response:
                        assert response.headers["X-Correlation-ID"] == correlation
                except HTTPError as error:
                    assert error.code == 401
            with engine.begin() as conn:
                conn.execute(
                    text("""
                    INSERT INTO background_jobs(job_type,resource_type,resource_id,
                        dedupe_key,status,max_attempts,available_at,payload)
                    VALUES ('ingestion.reconcile','learning_update',gen_random_uuid(),
                        :key,'queued',3,now(),CAST(:payload AS jsonb))
                """),
                    {
                        "key": "verify:" + correlation,
                        "payload": json.dumps(
                            {"schema_version": "1", "correlation_id": correlation}
                        ),
                    },
                )
            print(correlation, flush=True)
        except OSError:
            pass
        time.sleep(5)


if __name__ == "__main__":
    main()

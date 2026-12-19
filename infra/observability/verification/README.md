# T23 operational verification fixtures

These checks use disposable Docker services with synthetic inputs only. Do not
point the traffic generator at a development, staging or production database.

## Setup used for the evidence run

1. Build the backend with `docker build -t memora-t23v:90fc9c8 backend`.
   Mount this directory read-only as `/verify`. Use a temporary network namespace
   shared by the test containers so loopback ports work. Run `python /verify/receiver.py`
   in Python 3.12. Keep all listeners private. Only Grafana needs a host mapping
   for the capture, bound to 127.0.0.1.
2. Start a fresh pgvector PostgreSQL 16 instance on loopback with a disposable
   database named `memora_t23_verify_test`. Set `MEMORA_DATABASE_URL` in the
   test backend containers using the loopback address and psycopg driver.
   Apply `python -m alembic upgrade head` to the empty database.
3. Start Alertmanager v0.28.1 with `--config.file=/verify/alertmanager.yml`.
   Use Prometheus v3.5.0 with a copy of the parent `prometheus.yml` beside
   `alerts.yml`. Append the following to the copy for local delivery.

```yaml
alerting:
  alertmanagers:
    - static_configs:
        - targets: ["127.0.0.1:9093"]
```

4. Provision Grafana 12.1.1 with `source.yml` in its provisioning/datasources
   directory and `provider.yml` in provisioning/dashboards. Mount the parent
   `dashboard.json` as `/dashboards/t23.json`. Enable anonymous Viewer only
   within this isolated test. Use Jaeger all-in-one 1.68.0 with OTLP enabled.
5. Set `MEMORA_MONITORING=1` on the API and worker. Start the API and run
   `python /verify/traffic.py` in a separate backend container. This emits
   health checks, anonymous profile requests and synthetic ingestion jobs with a
   common UUID. The producer inserts jobs directly to exercise worker telemetry.
6. Leave the worker stopped until the receiver prints a firing event, then start
   `python -m memora.worker.main` and wait for resolution. To exercise queue age,
   insert four synthetic `engagement.process_event` jobs ten seconds apart using
   fresh missing outbox event UUIDs, one attempt each, and available times 5,
   10, 15 and 20 seconds in the past. Confirm all four dead-letter.
7. Run `python /verify/verify.py` in the receiver container to query Grafana,
   Prometheus and Jaeger. Inspect the dashboard over the last ten minutes.
   Preserve only aggregate counts, synthetic trace IDs and receiver timestamps.

## Upload and quota checks

- Use a separate offline ClamAV 1.5.5 container with its packaged databases.
  Add a test-only NDB entry in the scanner database directory before launching
  clamd. The entry matches the harmless string in `scanner.py`.

```text
MemoraSynthetic:0:*:4d454d4f52415f5432335f53594e5448455449435f464c4147
```

- Share the Unix socket `/run/clamav/clamd.ctl` only with the test backend.
  Run `python /verify/scanner.py` there. Check for a clean result, a rejection,
  and a corresponding `MemoraSynthetic.UNOFFICIAL FOUND` event in clamd.
- Start two fresh isolated API processes with the default limiter. In each
  namespace send 91 unauthenticated GETs to `/v1/profile` from loopback within
  60 seconds. Compare response counts and retry headers across the processes.
  This measures application counters without a gateway.
- Stop and remove the temporary test containers, network and socket volume.

## Follow-up checks

- Run two API containers under the same Docker DNS alias `api` and place
  `infra/development/replica-ingress.conf` in the Nginx configuration directory.
  Send a burst of privacy export and profile requests through port 8080 from
  one client. Verify that 429 responses use the ingress retry and category
  headers, and that backend logs show admitted requests on both replicas.
  Rotate the client-supplied forwarding header to check that it cannot split
  the socket IP bucket. The development configuration separately trusts only
  the Caddy address for client IP forwarding.
- Run `dashboard_traffic.py` with monitoring enabled on port 9466 and add this
  temporary scrape target to Prometheus. The AI data is deterministic extraction.
  The learning data consists of synthetic calls to the telemetry recorder
  for verified and generated source classes. No model credentials are needed.
  Confirm both queries return series through Grafana.

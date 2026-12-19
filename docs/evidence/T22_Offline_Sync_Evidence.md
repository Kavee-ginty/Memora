# T22 offline sync verification

Branch `task/T22-offline-idempotency` started at `ed0d88c` with T07, T09 and T13 Done.
Scope follows TRD 5.2 and 16, Flow 14-16, UIX-022 and API 7 and 18.

The project owner approved T22 after the hosted Android follow-up and the 768-test Flutter run.

## Offline capability matrix

| Capability | Verified behavior | Coverage and gaps |
| --- | --- | --- |
| Manual draft | Protected draft restoration and account isolation pass. Concurrent operation-key requests converge across store instances in one isolate. | Android restored the draft after force-stop and submitted it once (HTTP 201). |
| Active mission | Only the current ungraded question and manifest are cached. The encrypted record is capped at 256 KiB, expires with the mission and excludes media grants. The offline notice is tested at 320 px with 200% text. | Hosted session restored and live bootstrap passed before disconnect |
| Submit or skip | The account has one pending slot. A concurrent writer cannot replace a different operation. The generated client preserves the original operation ID, timestamp, offline flag and response. Legacy unversioned envelopes retain their original wire format. | Lost acknowledgement recovered by reading the saved result. Concurrent duplicates tested at repository level. |
| Resume and grade | On foreground recovery after transport failure, the controller checks authoritative mission and item state. A recorded result resolves the pending operation without another POST. Otherwise it retries the same current answer. A repair is fetched only after acknowledgement. | Automatic foreground sync passed on Android |
| Completion | Server confirmation controls results. The mission UUID scopes the single completion operation across restarts. | Live HTTP 503 after commit and retry passed |
| Home and Progress | Existing tests cover stale labels after refresh failure and unchanged confirmed counts while an answer is pending. | Encrypted Home and seabed snapshots survive restart for up to 24 hours. Android confirmed the stale label and refresh. |
| Upload, extraction, accessibility settings and privacy actions | Automated checks cover offline add-material controls, disabled preview, privacy actions and reduced-motion rollback. | Android restored and synced a queued reduced-motion change (HTTP 200). |

The backend rejects access to unanswered items beyond its current pointer. Replaying a speculative list of future questions could skip server-selected repairs. An incompatible answer is retained and the app explains that it cannot restore it.

## Automated checks

- `flutter analyze --no-pub` passed.
- `flutter test --no-pub -r expanded` passed 768 tests, including 22 mission tests. A focused rerun of 51 recovery and offline tests passed.
- From `backend`, `pytest -o addopts= -q --tb=short tests/test_missions_integration.py tests/test_mission_ranking.py` passed 10 tests against disposable local PostgreSQL with pgvector. Concurrent online and offline delivery each produced one attempt, one grading event and one completion event. The stored offline flag matched the request. The test container was removed.
- Ruff check and format checks on `test_missions_integration.py` and `git diff --check` passed.

Mission tests use the generated Dart API client and synthetic Dio responses. They do not verify a live backend or hosted sign-in.

## Android process recreation

A separate debug package on the Galaxy S24 Ultra used the production mission controller, Flutter secure storage and generated API client. A synthetic Dio interceptor simulated timeouts without changing device network settings.

1. Start a synthetic mission, persist the question and force-stop the package.
2. Launch offline, restore the question, submit an answer, confirm it is pending and force-stop again.
3. Launch offline, confirm the pending answer is isolated from another account, restore connectivity in the fixture and call the foreground recovery handler. Verify exactly one replay in this process with the saved operation ID and confirm both records are cleared after acknowledgement.

All three stages passed in separate Android processes. The temporary test package was uninstalled. The harness bypassed the sign-in UI and app bootstrap. The subsequent hosted run is recorded below.

## Hosted Supabase and live Android verification

A separate ARM64 debug package on the Galaxy S24 Ultra used the existing synthetic Auth account. A one-use private file supplied the password to the Flutter Auth repository. The sign-in form was outside this test. Supabase handled authentication. The standard session bootstrap, generated client and real FastAPI endpoints ran against disposable local PostgreSQL with pgvector. USB forwarding let the test disconnect only the API.

- Hosted sign-in and bootstrap returned HTTP 200. After force-stop the phone restored its protected session and fetched Home. Invalid tokens returned HTTP 401 for mission, item and results.
- After disconnecting the API, Continue Daily Mission restored the saved question and announced offline status through a live region. Pending sync appeared while the database still had zero attempts. Reconnecting without a tap created one offline attempt and presented the server-selected repair. Foreground retries are bounded to three checks after 3, 6 and 12 seconds.
- The test server replaced the successful repair response with HTTP 503 after commit. After force-stop and restart the phone recovered the recorded result without another answer POST. PostgreSQL showed two attempts, two distinct operation IDs and one offline attempt.
- The same post-commit interruption on completion showed Retry. A second completion request left one completion event. Three worker jobs succeeded, one repair was recorded and XP was applied. Refresh returned confirmed results.
- After another restart, opening Progress with the API disconnected displayed the cached reef and last-sync label. Retry refreshed Home and seabed with HTTP 200.
- TalkBack stayed off by request. Widget tests verify live-region semantics for offline, pending and recovered feedback. Spoken output was not tested.
- Global sign-out returned HTTP 204. The temporary password was retired after verifying no active test sessions. The isolated package, USB forwarding and disposable database were removed.

The device bootstrapped online before disconnecting. Offline sign-in was outside this test.

## Follow-up on drafts and local accessibility settings

Flow 12, 14.1 and 16 distinguish a saved local setting from a failed save. On transport loss the app keeps an encrypted account-scoped record with the backend owner, preference version, values and operation key. On reconnect or restart it checks server state before repeating the write. Matching values require no PATCH. A version conflict requires review. The user can revert a queued setting before sync.

The Galaxy S24 Ultra used a separate debug package with the production Flutter controllers, secure storage, hosted Supabase authentication and a local FastAPI service backed by a disposable PostgreSQL database. The harness drove the controllers directly using a synthetic account and draft. It did not exercise typing into the UI or spoken feedback.

1. Sign in, bootstrap and read preferences. Disconnect the API tunnel. Save a manual draft and enable reduced motion. The phone reported a local draft and an applied setting awaiting sync. The database showed neither a learning update nor a reduced-motion change.
2. Force-stop the Android package. Restore the tunnel and relaunch. The hosted session was restored and the draft matched the original subject and synthetic content.
3. Request extraction explicitly. The API returned HTTP 201. PostgreSQL held one learning update in processing and the phone cleared the acknowledged draft. The test ended at submission. It did not run AI extraction.
4. The preference read and single PATCH returned HTTP 200. PostgreSQL confirmed reduced motion enabled. The device confirmed the setting and cleared its pending record.
5. Global sign-out returned HTTP 204. The temporary credential, isolated app, API tunnel and test database were retired. TalkBack settings were unchanged.

Controller regression tests cover restart with the same operation key and cancellation before replay. After the device run, automated checks verified cancellation and recovery after a lost PATCH acknowledgement. The latter checks that the device keeps reduced motion active, reads the confirmed value, cancels the scheduled retry and sends no duplicate mutation.

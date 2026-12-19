# T26 integration evidence

## T26A local regression

The first check covers replay and persistence from PRD §12.1, Flow §20.1 and API §22.3.
Run the following from the backend virtual environment with MEMORA_TEST_DATABASE_URL
pointing to a disposable PostgreSQL 16 database with pgvector and a test suffix.

```sh
python -m pytest tests/test_api_journey.py tests/test_missions_integration.py --tb=short -q
```

Seven tests passed locally. The journey submitted an offline answer, bootstrapped
the same synthetic identity in a fresh FastAPI instance and replayed the operation.
Both responses identified the same attempt. The operation joined to one graded
outbox event and one memory decision for the expected concept. Repeated mission
completion produced one XP ledger entry linked to the completion event.

This initial run used injected authentication, in-memory storage, synthetic extraction
and a fixture for due work. It simulated a lost response.

## T26A Android and hosted service results

The branch was current with develop at `d1d9598`. Two runs used one designated
synthetic Supabase Auth account, separate disposable PostgreSQL 16 databases,
the eight reviewed T24 questions, a local FastAPI server and durable worker,
hosted private storage, OpenRouter and an isolated Android debug package.
Each database started with a fresh learner. Neither run inserted due work.
The device harness used the Flutter Auth repository and sent API requests
from Android. The app UI used the same secure session between builds.

### First run

1. The phone signed in, bootstrapped, recorded four consent decisions and
   submitted overlapping synthetic Physics text and PDF material. The signed
   upload returned 200. Both finalizations returned 202 with the same key.
   A force-stop during processing preserved the hosted session and owner.
2. The example model returned 404. Using `openai/gpt-4.1-mini` exposed an
   adapter mismatch with string payloads. The updated adapter requests JSON
   objects, discards model-supplied concept IDs and resolves unique approved
   aliases. The worker retried both original updates and committed five
   exposures across three distinct concept states. The upload deletion job
   succeeded and a separate storage check confirmed absence.
3. Both sources produced high-confidence candidates. An additional ambiguous
   text update exercised a versioned edit and rejection, preview and commit.
   A supplemental longer input reached verification on its fifth attempt.
   Its final retry time was advanced in the isolated database. It was left
   uncommitted and excluded from mission counts.
4. Mission discovery initially returned 503 while only uncovered concepts
   were scheduled. After the second memory job, the API selected a pilot
   question automatically. On the phone, open Home, preview and start.
   Remove only the app API tunnel, submit, check zero stored attempts,
   force-stop, relaunch offline, restore the tunnel and retry the connection.
   Resume the mission and wait for acknowledgement. The Retry screen cleared.
   The server recorded one attempt and one graded event. The client had
   last seen online state when the tunnel dropped, so the persisted offline
   flag was false. The second run separately tested explicit offline flags.
5. Report an explanation, finish and open Progress. The database held one
   report, one completion event, one 16 XP ledger entry and one reef projection.
   The app showed 16 XP and a fresh API read confirmed applied engagement.
   No reward unlocked below the first 100 XP threshold. The positive grant
   and placement checks used the separate synthetic threshold regression.
   Three commits and one attempt reconciled to eight exposure events, two
   mapped attempt events, ten decisions and five scheduled concept states.
6. Quiet hours persisted from 22:00 to 06:00. With a 60-second test window,
   export rejected stale authentication with 403. After fresh sign-in the
   request returned 202 and completed. The archive passed ZIP integrity checks.

### Second run

The app displayed all three onboarding pages and reached the existing-account
login form. Sign-in used the repository harness. A new committed update produced
two mission items. Replaying start returned the same mission. The Android
harness sent each explicitly offline answer twice and replayed completion.
The server produced three distinct attempts, three authoritative grades,
one answered repair and one completion event. Two exposures, six mapped
attempt events and two repair events led to ten decisions, seven scheduled
states and one reef projection. No protected or repaired outcomes meant zero
XP under the engagement policy. All background jobs succeeded.

A separate uncertain update generated five review items. A temporary test
hook passed a backend-built notification payload to the app's foreground
tap handler. It navigated to Verify concepts for the active owner. Repeating
the payload returned `alreadyConsumed`. Firebase transport was outside this run.

### Regression commands and limits

- From backend, run `python -m pytest tests/test_api_journey.py tests/test_missions_integration.py tests/test_ingestion_*.py --tb=short` with the file pattern expanded. All 107 passed. Starlette warned about the TestClient HTTP dependency.
- `python -m pytest tests/test_ingestion_worker.py tests/test_engagement_policy.py --tb=short` passed 26 tests with overlapping coverage.
- From mobile, `flutter test --no-pub -r expanded` passed 768 tests.
- From root, Ruff check and format checks passed separately for backend and the diagram generator. `git diff --check` passed.

The test package, USB mapping and disposable databases were removed. The
synthetic account was signed out globally, zero sessions were verified and
the temporary password was retired. The test export was removed. TalkBack
was unchanged.

### Third run — physical Android and Firebase

The branch was current with develop at `d62e075`. This run used a fresh local
PostgreSQL learner, hosted Supabase Auth, the real worker, hosted extraction,
the designated Firebase test project and an isolated Android debug build.
The harness prefilled the synthetic credentials. The student skipped
onboarding, tapped Log In, allowed notifications and accepted account consent.
Home opened a separate processing consent request with no preselected choices.
After consent refreshed the session, tapping Add learning material again
opened the editor.

1. Submit ambiguous synthetic Physics text. A title-only Firebase message
   reached the phone without opening a protected destination. Send the
   backend-built data payload through FCM using the existing CLI session.
   The first prompt timed out. Tapping Open on the resend took the signed-in
   learner to Verify concepts. Accept, preview and commit the update.
2. Home incorrectly showed care complete because both first reviews were
   upcoming. The updated client asks the planner when planning is permitted
   and Home reports care complete without a mission. After reinstalling over
   the same app data, Home offered two discovery items. No due dates or
   mission items were inserted manually.
3. Start the mission, deliberately miss the first question, answer the
   second and the repair correctly, report an explanation and finish.
   Refresh after the worker runs. Results showed +22 XP. The isolated
   ledger started with a 94 XP administrative fixture to cross the unchanged
   100 XP threshold. One mission credit brought the balance to 116 XP.
   Open Progress, place Coral Sprout, force-stop and relaunch. Progress
   still showed 116 XP, Thriving and one foreground placement.
4. Attach `mobile/test/integration/journey_observer.dart` to both the shared
   and mission Dio clients in the test build, with one app-private file per
   fresh learner. Pass its lines to `backend/tests/journey_events.py`'s
   `reconcile(engine, owner, lines)`. All nine unique acknowledgements
   matched after restart. There was one submission, one path commit, one
   start, three attempts, one repair offer, one report and one completion.
   The worker recorded 17 successful jobs, ten memory decisions, seven
   concept states, one grant and one reef projection.

All 19 outbox keys were distinct. The rows comprised three ingestion and
learning events, ten schedule changes, mission ready, three grades, mission
completion and reward granted. Publication status remained pending. This
checks durable writes and the test observer only. External analytics delivery
and automatic push dispatch were outside this check. The phone received a
manually sent FCM payload. No sender key was created.

The Android package, USB mapping, local services, disposable database and
temporary credentials were removed. Global logout succeeded and password
retirement required zero remaining sessions. TalkBack stayed unchanged.
The Firebase test project remains available.

### Final T26A regression

- From backend, expand the file pattern and run `python -m pytest tests/test_api_journey.py tests/test_missions_integration.py tests/test_engagement_policy.py tests/test_ingestion_*.py --tb=short`. All 111 passed with one Starlette TestClient deprecation warning.
- From mobile, `flutter test --no-pub -r expanded` passed 772 tests. `dart analyze --fatal-infos` found no issues. Dart formatting passed for the planner change and its tests.
- From root, `ruff check backend`, `ruff format --check backend` and `git diff --check` passed.

T26A passed review. Coverage combines three runs with UI and API
steps and app rebuilds during fixes. A single uninterrupted full run on
the final build remains part of the integrated T26B regression.

## T26B blocked

T26A passed. T42 must merge before T26B begins. Repeat the full journey on integrated
AI services and record failure recovery and CI/staging regression results.

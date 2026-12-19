# T14 mobile mission verification

T14 was implemented on `task/T14-mission-mobile`. T07 and T13 are Done.
The implementation uses the existing T13 mission and T12 report endpoints.
The updated OpenAPI and generated Dart models include protection totals,
post-grade expected answers for supported types and short-lived media links.
The worker uses existing database roles and learner context. T14 adds no migration.

## Scope and checks

The [mission tests](../../mobile/test/mission/mission_test.dart) exercise
the generated Dart client with synthetic responses at the Dio boundary.
The Home test uses the application router. Other screen tests use a focused
router to exercise specific states. No test sends student data to a service.

| Acceptance area | Evidence |
| --- | --- |
| PRD 10.2–10.4, UI/UX 9.12–9.16 | Explicit selection and submission, numeric validation, accessible option state, live feedback, explanation, report, skip, repair and results. The narrow test uses 320 logical pixels, 200% text and disabled animations. |
| App flow 10 and 14 | Guard checks cover signed-out, expired, wrong-owner and invalid mission states. Resume reads the manifest pointer. Pending retry recreates the controller over the same secure-store test double. |
| TRD 9, 12–13, schema 11, API 13 | The server supplies question versions, outcome, repair action and completion totals. Retries reuse operation identity. Reopening results reads the existing result. |

Run from `mobile/` with `flutter test --no-pub test/mission`.
The five Windows comparisons use a 402 × 874 logical canvas and the app theme.

| State | Capture |
| --- | --- |
| Preview | [Daily Mission](../../mobile/test/mission/goldens/preview.png) |
| Selection | [Question](../../mobile/test/mission/goldens/question.png) |
| Recalled and report confirmation | [Feedback](../../mobile/test/mission/goldens/feedback.png) |
| Explanation | [Explanation](../../mobile/test/mission/goldens/explanation.png) |
| Completion | [Results](../../mobile/test/mission/goldens/results.png) |

## Verification on 18 December 2026

- From mobile, `flutter analyze --no-pub` and `flutter test --no-pub` passed.
  The 730 tests include 14 mission tests and five Windows golden comparisons.
- In the Dart contract test package, `dart analyze --fatal-infos` and
  `dart test -r expanded` passed with 16 tests.
- Against local test PostgreSQL, `pytest -o addopts= -q --tb=short` passed 76
  tests across test_missions_integration, test_mission_ranking,
  test_engagement_policy, test_openapi_artifact, test_api_contract_models and
  test_openapi_contract. Ruff check and format checks passed on changed Python
  files. The generated contract and local migration drift checks passed.
- Media signing used a test signer. The tests cover authorization, scoped
  object paths and expiry. Live object storage was outside this run.

### Android and local backend

A separate debug package on an Android API 37 emulator used synthetic sessions
with local signing keys, a running FastAPI server, local PostgreSQL and the
memory and engagement job handlers. The harness supplied the signed-in state
and invoked workers manually.

- Started, paused and resumed a mission, reported a question and disconnected
  the API before submission. The app showed a pending answer without grading.
  The server had handled zero items. After force-stop and relaunch, reconnecting
  and retrying showed weak feedback, the expected answer and an explanation.
- A repeat run confirmed the paused Home label and Memory repaired feedback.
  The server recorded two handled items, zero protected and one repaired.
  Results changed from pending to applied after worker processing. Refresh
  displayed XP and Streak secured. Another account received 404 responses
  for the mission, item and results.
- At 320 dp and 200% font scale, scrolling the results reached Back to Home.
  The app log showed no Flutter overflow or unhandled exception in this check.

### Hosted database verification

The approved Supabase migrations ran in Alembic dependency order.
Revision `20261114_0015` added engagement state and `20261111_0015` added
notification deliveries. Each migration checked the starting revision and
advanced the Alembic record in the same transaction. The new tables and
functions exclude Supabase default client grants to preserve the repository's
API and worker permissions.

The final revision is `20261111_0015`. All 51 public tables matched the local
reference for columns, indexes, constraints, triggers, RLS settings, policies
and API/worker grants. All five notification helpers had the expected role
access. Hosted Auth settings, signing keys and Storage status returned HTTP
200. The user endpoint rejected the unauthenticated request with HTTP 401.
Before the storage setup, the project had zero Storage buckets. No hosted learner rows were used.

### Follow-up checks

The expanded local backend run passed 139 tests, including the preceding 76
plus identity, ingestion storage, notification payload and provider tests.
Starlette emitted one test-client deprecation warning. The Android emulator
crossed local midnight during a mission. A stale Home link remained after
the server expired it. The fix clears the matching owner's ended mission
on exit. The router test now checks that Home can open today's mission again.

### Physical Android verification on 19 December 2026

The Galaxy S24 Ultra (Android API 37) ran an isolated ARM64 debug package
with the current mobile sources, a synthetic signed-in session, a USB tunnel
to the local FastAPI service and local PostgreSQL. The test used the phone's
existing display and accessibility settings. TalkBack was off.

- Opened Today's mission and started the question. Selecting an option left
  the server at zero handled and no grading result. Submitting changed both
  the screen and server to one protected memory out of one.
- Finished the mission and refreshed after the worker ran. The device showed
  one protected memory, XP and Streak secured. After force-stop, relaunch and
  reopening Today's mission the same result was visible. The backend still
  reported one handled, one protected and zero repaired. Cross-account mission,
  item and result requests returned 404.
- Removed the test package and USB tunnel. No existing app was replaced.
  After the expiry fix, Flutter analysis passed and all 730 mobile tests
  passed again, including the 14 mission tests.

### Live Supabase Storage on the Galaxy S24 Ultra, 19 December 2026

The development bucket is private. The local backend loads the S3 provider
from ignored environment settings. No mobile credentials or new client
storage policies were required. The physical-device run used a synthetic
signed-in session, local API and local test database. The harness attached
a synthetic diagram to the authorized item returned by the repository.

- An unavailable image retained its text alternative. With real S3 signing,
  a synthetic PNG uploaded and downloaded with HTTP 200 and identical bytes.
  Unsigned GET returned 403. A separate two-second signed URL returned 200
  initially and 400 after expiry. The mission service used its usual 120 seconds.
- The Android accessibility tree exposed the expected image label and an
  ImageView. Two on-screen color samples matched the synthetic image. Before
  submission no grading result was present. A second account received 404
  for both mission and item.
- Removed the temporary images and confirmed zero objects and private visibility.
  Removed the test app and USB tunnel. An additional physical offline retry
  was not run because the test app left the foreground. Offline retry was
  exercised on the emulator.

### Hosted authentication and Android accessibility, 19 December 2026

The Galaxy S24 Ultra used the Flutter SupabaseAuthRepository to sign in to
hosted Supabase with a confirmed synthetic account. A separate debug entry
point supplied credentials from a one-use private file and checked the subject
before opening Home. This exercised password authentication and the mission
flow with a hosted access token. The sign-in form and production bootstrap
were outside this run. The local FastAPI service used hosted signing keys
and the designated local test database. Invalid tokens returned HTTP 401
for the mission, item and results.

Android reported the Google TalkBack service bound and touch exploration on.
Injected taps opened the mission, selected an option and submitted it. Selection
alone left zero handled items with no grading result. After completion, two
worker jobs succeeded. The refreshed results showed XP and a secured streak,
with one protected memory on the server.

**TalkBack passed on the Galaxy S24 Ultra.** The tester confirmed success
after the manual check on the results screen. The automated run did not
independently verify the exact wording or gesture sequence.
The feedback widget now has a regression
assertion for its live-region semantics. All 14 mission tests passed and
targeted Flutter analysis found no issues.

The original empty accessibility-service list and disabled state were restored.
Hosted global sign-out returned HTTP 204. The test app and USB tunnel were
removed. The confirmed synthetic Auth account remains for review.

## Visual approval and follow-up

The project owner approved all five captures after the Flutter golden
comparisons passed again. The approved screens cover preview, selection,
feedback, explanation and results. The owner deferred iOS VoiceOver testing
for a later review.

Restart recovery requires a connection to revalidate the item. T22 owns offline reconciliation and T16 owns the reef
destination.

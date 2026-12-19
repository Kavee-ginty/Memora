# T16 progress mobile verification

Branch `task/T16-progress-mobile` started from `develop` at `aeed57f`.
T07 and T15 were Done before implementation.

## Scope

- PRD 023–030, UI/UX 9.7, 9.17–9.19 and 10, Flow 7 and 11. Home opens
  the Daily Mission or resumes the current server item. The Progress tab
  presents a continuous scrollable view, subject detail, permanent rewards
  and a secondary weekly statistics view. Text, icons, coral shapes, lighting
  and fish distinguish the five conditions without relying on color alone.
- TRD 13, schema 12 and API 10 and 14. The Home and reef read models now
  provide completed question counts, calendar context, review timing and
  counts of reviewed memories on the learning path. The authoritative data
  comes from existing tables. No database migration is required.
- Progress retains the last confirmed snapshot in memory in the current
  owner's mounted scope. A failed refresh labels it cached with a sync time.
  Queued submissions do not change it. Durable offline reconciliation belongs
  to T22. Statistics cover seven dates ending on the server's learner-local
  date. Reward placement uses the server version and an operation key reused
  on retry. The scene shows placement with a star marker.

## Visual review

These Windows Flutter captures use synthetic data at 402 × 874 logical pixels.
They isolate screens from the root navigation shell. The project owner approved all
five reef states and supporting screens after the Needs care revision.
Home and Progress show the same bleached coral and broken branches in
that state. The updated screenshots passed the golden comparisons.

| Screen | Capture |
| --- | --- |
| Daily Mission and reef | [Home](../../mobile/test/progress/goldens/home.png) |
| New | [New](../../mobile/test/progress/goldens/new.png) |
| Thriving | [Thriving](../../mobile/test/progress/goldens/thriving.png) |
| Healthy | [Healthy](../../mobile/test/progress/goldens/healthy.png) |
| Needs care | [Needs care](../../mobile/test/progress/goldens/needs_care.png) |
| Dormant | [Dormant](../../mobile/test/progress/goldens/dormant.png) |
| Reef sheet | [Detail](../../mobile/test/progress/goldens/detail.png) |
| Weekly XP | [Statistics](../../mobile/test/progress/goldens/statistics.png) |

## Results on 19 December 2026

- `flutter analyze --no-pub` passed. `flutter test --no-pub -r expanded`
  passed 755 tests including 25 Progress tests. The suite exercises loading,
  empty, stale, failed and successful responses, unknown states, session
  changes, placement retry, the mission router, chart labels, 320 px width,
  200% text and disabled animations. `flutter build apk --debug --no-pub`
  succeeded with Android tooling warnings.
- `pytest -o addopts= -q --tb=short` passed 76 focused backend tests for
  missions, engagement policy, ranking, OpenAPI and API contracts. Ruff
  lint and format checks passed on affected Python files.
- `python tools/contracts/generate_contracts.py --check` passed after
  regeneration. The Dart contract suite passed `dart analyze --fatal-infos`
  and 16 tests with `dart test -r expanded`.
- FastAPI served all five read endpoints against local test PostgreSQL.
  A second learner with the same subject saw their own empty reef. An
  unavailable subject returned 404 and invalid authentication returned 401.

## Android device run

An isolated ARM64 debug app on a Galaxy S24 Ultra used a synthetic signed-in
bootstrap and a local test issuer. The production screens, generated Dart
client, local FastAPI endpoints, PostgreSQL and worker handlers ran over
a USB tunnel. This run did not use hosted login or hosted learner data.

- Home displayed the daily action. Progress showed the New Physics reef.
  The detail sheet exposed review and learning-path actions. The weekly
  statistics view exposed seven XP labels and the summary to Android.
- Disconnecting the tunnel and refreshing preserved Physics and showed
  cached progress with the last sync time. Reconnecting and retrying
  restored the detail sheet. Start review mission opened the preview.
- After submission and completion, worker processing and a result refresh,
  See my reef returned to Progress with Thriving, 16 XP and one of one
  memories reviewed. A different account received 404 for the mission
  and its results.
- The synthetic decoration was placed in the foreground, moved to the
  background and returned to the collection. Each write and inventory
  refresh returned HTTP 200. The grant remained in the collection.
- The test package and tunnel were removed. No spoken TalkBack or VoiceOver
  review was performed for T16. Only New and Thriving were exercised on
  hardware. All five states have widget and golden coverage.

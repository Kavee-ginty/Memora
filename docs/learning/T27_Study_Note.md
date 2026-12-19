# T27 Accessibility and Visual QA Study Note

## 1. Purpose and Scope

T27 is the cross-feature accessibility and visual QA pass for the implemented
mobile product. It verifies shared design-system components and every
implemented screen against UI/UX §4.2, §11.3, §12 (`UIX-027`–`UIX-032`), §13,
§14, §15 and §16, App Flow §17 and §20.2, WCAG 2.2 AA targets, and the T27
acceptance gate in the task table.

In scope:

- Accessibility and visual corrections in mobile presentation/design-system
  code.
- Mobile automated tests, accessibility matrices, contrast assertions and
  golden refreshes.
- Visual comparison notes, deviation log, manual assistive-technology record
  and evidence document.

Out of scope:

- Backend APIs, migrations, OpenAPI, generated Dart client and unbuilt
  features.
- Replacing the `/learning` English placeholder or implementing the legacy
  `/quiz` route.
- Dark theme and localization (documented open items).

Task metadata at writing:

- Branch: `task/T27-accessibility-visual-qa`.
- Owner: Neleesha Peiris.
- Status: **In Progress** until the PR, required CI run and merge are recorded
  and the task table is updated.
- Dependencies: T10, T14, T16, T18, T19 and T21 are Done.

## 2. Core Accessibility Model

### A. Contrast is part of the token system

The original brand colors were fine for decoration but failed text and
non-text contrast on the tested surfaces:

- `#067FFF` on canvas/soft/ocean/selected surfaces measured 3.83/3.62/3.23/
  3.27:1.
- `#00AFFF` on ocean measured 2.07:1.
- Hard-coded `#0072B2` on ocean measured 4.38:1.

T27 added semantic tokens in `mobile/lib/src/design_system/tokens/colors.dart`:

| Token | Value | Purpose and tested role |
| --- | --- | --- |
| `actionText` | `#0056A3` | Interactive text/icons, focusable progress fills, accessible blue accents (6.21–7.34:1 across tested surfaces) |
| `controlBorder` | `#4A6B88` | Input/control outlines and inactive indicators (5.60:1 on white; 4.73–5.60:1 across surfaces) |
| `progressTrack` | `#C4DCF2` | Progress track behind `actionText` fill (fill/track 5.20:1) |

Brand colors remain for decorative gradients and fills paired with
`textPrimary` (6.54:1 on `brandPrimary`, 10.07:1 on `brandAqua`). The theme
also updates secondary/on-secondary and `TextButton` foreground colors, and the
`progressIndicatorTheme`.

### B. Accessibility is semantics, not only visuals

The QA pass checks:

- One primary heading per screen; headers mark only the title, not the whole
  bar.
- Form labels are linked to the editable field without duplicate stops.
- Essential state meaning is carried by text and/or icons, not color alone
  (for example all five reef states and non-color status labels).
- Touch targets are at least 48 x 48 px where interactive.
- Motion respects `MediaQuery.disableAnimations` / the OS reduced-motion
  preference.
- 320 px width and 200% text scale work without overflow or clipping.
- Dialogs, sheets and long content scroll and keep actions reachable.

## 3. Component and Screen Fixes

Shared design system:

- `memora_theme.dart`: accessible secondary/on-secondary and `TextButton`
  colors, `controlBorder` input borders, progress fill/track.
- `banner.dart`, `bottom_nav.dart`, `button.dart`: accessible accent colors,
  high-contrast variants, disabled/loading foreground handling, selected
  state colors, keyboard activation on bottom-nav items.
- `text_field.dart`: single linked label semantics, `controlBorder`, high
  contrast icon color.
- `dialog.dart`, `bottom_sheet.dart`: scrollable content at 200%, single
  heading semantics, stacked full-width actions, 48 px close target.
- `app_header.dart`: single title heading semantics, high-contrast title,
  accessible action icons.
- `card.dart`, `skeleton.dart`: accessible icon/track/progress contrast and
  reduced-motion skeleton behavior.
- `path.dart`: accessible node/active-card/reward/progress colors, locked-node
  contrast, overflow fixes, static lower-opacity halo under reduced motion,
  48 px milestone target.
- `quiz.dart`, legacy `quiz_screen.dart`: accessible progress track/fill and
  close control colors.

Feature screens:

- Auth/onboarding/consent/recovery: accessible blues and page indicator,
  required copy corrections, heading semantics and high-contrast fixes.
- Home: single header heading, `Add learning material` copy, accessible
  sync/school/streak colors, skeleton plus live-region loading copy, accessible
  mission progress colors.
- Ingestion, mission, progress, profile and privacy: replaced low-contrast
  hard-coded colors with semantic tokens, added semantic grouping and
  non-color status text/icons, heading and high-contrast corrections.
- Onboarding 200% defects found during the emulator pre-sweep:
  - The step-1 curve axis `Wrap` with `spaceBetween` shrink-wrapped and made
    `Learn` and `Time passes →` overlap. It is now full-width with run spacing.
  - Moving steps retained the previous scroll offset and clipped the visual
    card. The scroll view is now keyed per step so each step starts at offset
    zero.
  - Both are covered by regression tests in
    `mobile/test/auth/onboarding_screen_test.dart`, and
    `onboarding_step_1.png` was refreshed.

## 4. Test Strategy and Evidence

Automated mobile evidence:

- `mobile/test/qa/t27_screen_matrix_test.dart` (15 tests):
  - `MemoraTextField` label/editable semantics with no duplicate stop.
  - `MemoraDialog` single heading and stacked actions at 320 px / 200%.
  - `MemoraBottomSheet` heading semantics and 90% height cap.
  - `MemoraBottomNavigationBar` labelled targets, semantics and keyboard
    activation with Tab/Enter/Space.
  - `HomeScreen` single primary heading and long synthetic copy at 320 px /
    200% with 48 px targets.
  - `ProfileEntryScreen` high-contrast rendering at 320 px / 200%.
  - Learning-path placeholder no-overflow at 320 px / 200%.
  - All five canonical `ReefState` values have unique non-color labels,
    descriptions and icons; decorative canvas excluded from semantics.
  - `MemoraButton` high-contrast variants and target size.
  - `MemoraHeader` root/detail/mission single-title heading, 320 px / 200%,
    high-contrast title color.
  - `MemoraPathNode` static halo under reduced motion.
  - `MemoraPathMilestoneCard` 48 x 48 px target, unit semantics and long title
    at 320 px / 200%.
- `mobile/test/qa/t27_wcag_contrast_test.dart` (5 tests):
  - Token text matrix across all four surfaces.
  - Brand/feedback text pairs.
  - Non-text control/icon/progress pairs.
  - Learning-path surface pairs.
  - `MemoraTheme.light` secondary and text-button tokens.
- `mobile/test/auth/onboarding_screen_test.dart`: 2 new regressions for label
  non-overlap and scroll reset at 320 px / 200%.

T27 implementation verification before the `develop` sync:

```powershell
# From mobile/
dart format --output=none --set-exit-if-changed .
flutter analyze --no-pub
flutter test --no-pub --reporter compact
```

| Check | Result |
| --- | --- |
| `dart format` | 197 files, 0 changed |
| `flutter analyze` | No issues found |
| `flutter test` | **790 passed**, including 42 golden comparisons, 15 T27 matrix tests, 5 T27 contrast tests and 2 onboarding regressions |
| `generate_contracts.py --check` | Exit 0; OpenAPI/generated client drift-clean |
| Backend Ruff format/check | Clean |
| Backend tests with DB | **813 passed, 0 skipped**; 20 DB-touching files run against fresh disposable `memora_t27_test` DBs (263 DB tests including 12 migration tests) |

Post-sync verification after merging the latest `origin/develop` (`935457f`,
merge `0098817`), with no golden updates:

| Check | Result |
| --- | --- |
| `dart format` | 199 files, 0 changed |
| `flutter analyze --no-pub` | No issues found |
| `flutter test --no-pub` | **794 passed**, including all 42 golden comparisons without `--update-goldens`; test count grew from 790 after syncing `develop`'s additional tests |

Golden refresh:

- Windows rasterization differs from CI/Linux, so goldens are regenerated on
  Windows with Flutter 3.47.5.
- **39 of 42** checked-in golden PNGs changed after contrast/token/copy fixes:
  T07 6/6, T10 8/9 (`verify_concepts_empty` unchanged), T14 3/5
  (`explanation` and `preview` unchanged), T16 8/8, T18 7/7, T21 7/7.
  `onboarding_step_1.png` was refreshed again after the axis-label fix.
- Failure directories were inspected and removed; the follow-up run without
  `--update-goldens` passed all 42 comparisons.

## 5. Manual QA Report and Approvals

A QA manual sweep record dated 19 December 2026 is integrated into
`docs/evidence/T27_Accessibility_Visual_QA_Evidence.md`:

| Test | Reported status | Device / tester |
| --- | --- | --- |
| Android TalkBack | Completed | Android Emulator (API 36) / Manuri |
| iOS VoiceOver | Completed | iPhone 12 Pro Simulator / Kalana; iOS version not recorded by tester |
| Switch Access / Keyboard | Completed | Android Emulator (API 36) / Manu |
| 200% Font Scaling | Partially Verified (onboarding manual); remaining manual item closed by accepted automated matrix | Android Emulator (API 36) / Manusha |
| Reduced Motion | Completed – tester reported; observations to supplement | Android Emulator (API 36) / Kalana |
| High Contrast | Completed – tester reported; observations to supplement | Android Emulator (API 36) / Manusha |
| Offline and Restored | Completed and verified with approved synthetic test account | Android Emulator (API 36) / Kalana |
| Tablet Width | Completed – tester reported; model/profile/resolution not recorded, observations to supplement | Android Emulator (API 36) / Manusha |

Sign-off and deviations:

- Manual testing completed by Neleesha (QA), 19/12/2026; reviewed by Kaveesha,
  decision "Approved (as recorded)".
- The 19/12/2026 acceptance closes the remaining manual 200% item using the
  automated 320 px / 200% matrix for implemented screens.
- The QA review sign-off is confirmed to cover the `/learning` English
  placeholder + legacy `/quiz` deviation and the 39 refreshed golden captures.
- Missing metadata (iOS version, tablet emulator model/profile/resolution) is
  recorded as "not recorded by tester"; reduced-motion, high-contrast and
  tablet observations remain noted for supplementation.
- PR #76 is open with CI passing on `0098817`; T27 remains In Progress
  pending review and merge and the task-table Done update.

## 6. Lessons and Gotchas

- **Fix tokens first, then screens.** Semantic tokens remove hard-coded
  one-off colors and make contrast assertions repeatable.
- **Text contrast is not enough.** Input borders, progress fills, locked
  nodes and focus/selection boundaries need 3:1 non-text contrast.
- **Do not duplicate semantics.** A visible text-field label plus a separate
  semantics label creates two stops; link the visible label instead.
- **Shrink-wrapped `Wrap(spaceBetween)` does not distribute space.** Give it
  full width if the two ends should sit at opposite edges.
- **Keyed scroll views reset state.** If a multi-step flow should start at the
  top on each step, give the scroll view a step-based key.
- **Golden tests are platform-sensitive.** Compare/refresh on the documented
  Windows environment and inspect failures before updating.
- **Do not overstate manual evidence.** Record tester statuses exactly as
  supplied; "tester reported" observations and accepted automated substitutes
  are distinct from independently observed device results.
- **Database test isolation matters.** Backend DB tests share schema state;
  run DB-touching files against fresh disposable databases. The full-suite
  single-DB run has a pre-existing privacy export count failure (`assert 2 ==
  1`) unrelated to T27 and recorded as a follow-up.

## 7. Follow-ups Outside T27

- T27 closeout after merge: update the task table to Done, record PR #76 and
  the merge commit, and recalculate successors (T29 depends on T27 alongside
  T24/T26/T28).
- The pre-existing backend shared-DB test isolation issue in
  `test_privacy_db_contracts.py::test_privacy_export_end_to_end_with_worker_and_package_contents`.
- T19/T22 deferred device checks remain owned by their evidence records.
- Dark theme and localization/right-to-left QA remain open design/scope items.

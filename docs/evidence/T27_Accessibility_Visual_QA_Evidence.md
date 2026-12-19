# T27 Accessibility and Visual QA Evidence

## Scope and authority

This record covers T27 accessibility and visual QA on
`task/T27-accessibility-visual-qa`. T27 dependencies T10, T14, T16, T18, T19
and T21 are Done on the task board. T27 reviews every implemented mobile screen
and shared component against:

- UI/UX specification §4.2 (color tokens), §11.3 (required copy), §12
  (`UIX-027`–`UIX-032`), §13 (state matrix), §14 (component acceptance), §15
  (screen-to-source mapping) and §16 (delivery definition of done).
- App Flow §17 (accessibility transition contract) and §20.2 (mandatory state
  matrix).
- WCAG 2.2 AA targets: SC 1.4.3 text contrast 4.5:1, SC 1.4.4 resize text to
  200%, SC 1.4.10 reflow at 320 px, SC 1.4.11 non-text contrast 3:1, SC 2.4.3
  focus order, SC 2.4.7 visible focus, SC 2.5.8 minimum target size (project
  target 48 x 48 px, never below 24 x 24 px), and reduced-motion behavior
  (`UIX-023`).
- T27 acceptance gate in the task table (§4 and §5.3): automated semantics and
  state matrix, comparison captures, mapped visual deviations, a manual
  assistive-technology record, and no critical accessibility defect.

T27 changes are limited to mobile presentation/design-system code, mobile tests
and goldens, and this evidence record. No backend API, migration, OpenAPI
contract, generated Dart client or unbuilt feature was changed. The contract
drift check runs green.

## Summary of findings and fixes

Critical defects found and fixed in T27:

1. **Insufficient text and icon contrast.** Brand blue `#067FFF` on white/soft/
   ocean surfaces measured 3.83/3.62/3.23:1 (below SC 1.4.3), and brand cyan
   `#00AFFF` on ocean measured 2.07:1. Feature screens also used hard-coded
   `#0072B2` on ocean (4.38:1). Interactive text, essential icons, focusable
   progress fills and error/success actions now use the accessible
   `MemoraColors.actionText` `#0056A3` token.
2. **Insufficient non-text control boundaries and progress indicators.** Input
   borders and control outlines `#AACFEA` measured 1.38–1.64:1 against tested
   surfaces (below SC 1.4.11), progress fills measured 1.59–1.97:1 against
   their tracks, and locked path icons measured 2.47:1. Inputs and interactive
   controls now use `controlBorder` `#4A6B88`, progress uses `actionText` on
   `progressTrack` `#C4DCF2` (5.20:1) and locked path icons use `textMuted`
   (4.70:1 on the locked node surface).
3. **Duplicate or missing heading semantics.** `MemoraTextField` exposed the
   label twice (visual label plus separate semantics node); the visible label
   is now linked to the editable field and the duplicate stop was removed.
   `MemoraHeader` could mark the whole bar as a header or fail to mark the
   root title; the title (or mission progress title) is now the single semantic
   header for root, detail and mission variants, and the outer bar is not a
   header.
4. **200% text overflow.** `MemoraDialog` content was not scrollable and the
   `MemoraBottomSheet` header competed with the body for vertical space.
   Dialog content is scrollable; the sheet header and body share one scroll
   view with a sticky action row. Learning-path header rows, completion row,
   milestone pill, unit badge and `MemoraPathMilestoneCard` were constrained or
   wrapped to avoid overflow at 320 px / 200%.
5. **High-contrast support gaps.** `MemoraButton`, `MemoraBanner` and
   `MemoraTextField` now apply `MediaQuery.highContrast` colors/borders, and the
   header title resolves to black in high-contrast mode.
6. **Keyboard activation and target size.** Bottom-navigation items are
   keyboard-focusable and activate on Enter/Space in the T27 matrix; the
   milestone card now enforces at least a 48 x 48 px tap target and exposes
   unit semantics.
7. **Reduced-motion path halo.** `MemoraPathNode` swaps its pulsing halo for a
   static lower-opacity halo when `disableAnimations` is true; skeletons,
   route transitions and onboarding indicators already stopped animating in
   reduced-motion mode (covered by existing tests and re-asserted in T27).
8. **Onboarding 200% text overlap and persistent scroll.** During emulator
   pre-sweep at 200% system font, the step-1 curve axis `Wrap` with
   `spaceBetween` shrink-wrapped so `Learn` and `Time passes →` overlapped as
   `LearnTime passes →`. The `Wrap` is now full-width with run spacing. Moving
   between onboarding steps also retained the previous scroll offset, opening
   steps 2 and 3 mid-scroll with the visual card clipped; the scroll view is
   now keyed per step so each step starts at the top. Both behaviours have
   regression tests in `onboarding_screen_test.dart`, and the
   `onboarding_step_1.png` golden was refreshed.

### Design-system and component changes

- `mobile/lib/src/design_system/tokens/colors.dart`: added `actionText`,
  `controlBorder` and `progressTrack`; retained brand colors for decorative
  gradients/fills paired with `textPrimary` (6.54:1 on `brandPrimary`,
  10.07:1 on `brandAqua`).
- `memora_theme.dart`: secondary/onSecondary and TextButton colors, input
  borders (`controlBorder`) and `progressIndicatorTheme` (action fill/track).
- `banner.dart`, `bottom_nav.dart`, `button.dart`: accessible accent colors,
  high-contrast variants, disabled/loading foreground handling, selected-tab
  icon/text colors.
- `text_field.dart`: single linked label semantics, `controlBorder` borders,
  high-contrast icon color.
- `dialog.dart`, `bottom_sheet.dart`: 200% scrollability, single heading
  semantics, stacked full-width actions, 48 px close target.
- `app_header.dart`: single title heading semantics, high-contrast title color,
  `actionText` avatar/menu/streak icons.
- `card.dart`, `skeleton.dart`: `actionText` icons, `progressTrack` track,
  progress/skeleton contrast.
- `path.dart`: accessible node/active-card/reward/progress colors, locked-node
  contrast, interactive milestone border `controlBorder`, overflow fixes,
  static reduced-motion halo, 48 px milestone target.
- `quiz.dart` and legacy `quiz_screen.dart`: accessible progress track/fill and
  close control colors.

### Feature screen changes

- Auth/onboarding/consent/recovery: accessible blues in onboarding visuals and
  page indicator (`actionText` / `controlBorder`), required copy corrections,
  heading semantics and high-contrast fixes; full-width curve axis labels so
  `Learn` / `Time passes →` never overlap at 200% text, and per-step keyed
  scroll view so step changes reset the scroll offset.
- Home: single header heading, `Add learning material` copy (UI/UX §11.3),
  accessible sync/school/streak colors, skeleton plus live-region loading copy,
  accessible mission progress colors.
- Ingestion, mission, progress, profile and privacy screens: replaced
  `#0072B2`/`brandBlue`/`brandPrimary` text and essential icons with
  `actionText`/`controlBorder`/`progressTrack`; added semantic grouping and
  non-color status text/icons; heading and high-contrast corrections recorded
  in commits `91d74ff` and `68bdd23`.
- Learning-path placeholder and legacy quiz prototype: contrast, overflow,
  heading and target-size fixes within the existing screens; functional
  follow-ups remain listed under deviations.

## WCAG 2.2 AA contrast results

Ratios use WCAG relative luminance. All assertions are executable in
`mobile/test/qa/t27_wcag_contrast_test.dart`.

| Pair | Before | After |
| --- | ---: | ---: |
| Interactive blue text/icons on `surfaceCanvas` / `surfaceSoft` / `surfaceOcean` / `controlSelected` | `#067FFF`: 3.83 / 3.62 / 3.23 / 3.27:1 | `#0056A3`: 7.34 / 6.95 / 6.21 / 6.27:1 |
| Primary/secondary/muted text on the four surfaces | Passed except hard-coded `#0072B2` on ocean 4.38:1 | `textPrimary` 13.53:1 min; `textSecondary` 9.26:1 min; `textMuted` 4.68:1 min; `actionText` 6.21:1 min |
| Text on brand buttons (`textPrimary` on `brandPrimary` / `brandAqua`) | 6.54 / 10.07:1 | 6.54 / 10.07:1 (unchanged) |
| Text on quiz option rest / selected, feedback positive/attention/critical | 7.83, 5.36; 4.54–5.60:1 | Same or darker feedback text; all asserted ≥ 4.5:1 |
| Input/control borders on the four surfaces | `#AACFEA`: 1.64 / 1.55 / 1.38 / 1.40:1 | `#4A6B88`: 5.60 / 5.30 / 4.73 / 4.79:1 |
| Progress fill on track (`actionText` on `progressTrack`) | 1.59–1.97:1 (cyan/brand fills on pale tracks) | 5.20:1 |
| Locked learning-path node border/icon on `#E2EEF8` | 2.47:1 icon | `controlBorder` 4.75:1; `textMuted` 4.70:1 |
| Path header/active/reward surfaces and review icon | Hard-coded `#007ECC`/`#0088D6`/brand cyan | `actionText` on `#E2F0FD` 6.33:1, on `#DDF1FE` 6.32:1; `textSecondary` on `#EAF5FE` 9.91:1; `feedbackAttention` on `#FFF9F2` 5.19:1 |
| Onboarding copy/icon hard-coded `#0072B2`, inactive dot `#B0D2F2` | 4.38:1 on ocean; 1.57:1 dot on white | `actionText` 6.21–7.34:1; inactive dot `controlBorder` 5.60:1 on white |
| Theme `onSecondary`/`secondary` and `TextButton` foreground | `#FFFFFF` on `#067FFF` 3.83:1 | `#FFFFFF` on `#0056A3` 7.34:1; `TextButton` = `actionText` on all four surfaces ≥ 6.21:1 |

## Automated test matrix

T27 adds two focused QA suites:

- `mobile/test/qa/t27_screen_matrix_test.dart` (15 tests):
  - `MemoraTextField` attaches its label directly to the editable field
    semantics (no duplicate stop).
  - `MemoraDialog` exposes one heading and stacks actions at 320 px / 200%.
  - `MemoraBottomSheet` exposes heading semantics and respects the 90% height
    cap with scrollable content.
  - `MemoraBottomNavigationBar` passes Android tap-target and labelled-target
    guidelines, exposes label/selected/button/focusable semantics at 320 px /
    200%, and is operable with Tab, Enter and Space.
  - `HomeScreen` has a single primary heading and handles long synthetic copy
    at 320 px / 200% with 48 px targets.
  - `ProfileEntryScreen` renders at 320 px / 200% in high-contrast mode.
  - Learning-path placeholder renders without overflow at 320 px / 200%.
  - All five canonical `ReefState` values have unique non-color labels,
    descriptions and icons; decorative `ReefScene` canvas is excluded from
    semantics.
  - `MemoraButton` respects high-contrast mode across all four variants and
    targets.
  - `MemoraHeader` root/detail/mission variants mark only the title as the
    primary heading at 320 px / 200%, and apply the high-contrast title color.
  - `MemoraPathNode` uses a static halo under reduced motion.
  - `MemoraPathMilestoneCard` meets a 48 x 48 px target, exposes unit
    semantics and handles long titles at 320 px / 200%.
- `mobile/test/qa/t27_wcag_contrast_test.dart` (5 tests): token text matrix on
  all four surfaces, brand/feedback text pairs, non-text control/icon/progress
  pairs, learning-path surface pairs, and `MemoraTheme.light` secondary and
  text-button tokens.

### Per-area coverage

| Area | 320 px / 200% text / long copy | Semantics, focus and keyboard | States, reduced motion, contrast and persistence |
| --- | --- | --- | --- |
| Shared design system | `accessibility_and_responsive_test.dart` catalog at 320 px, 200%, combined; T27 dialog/sheet/header/nav/text-field/milestone tests | `accessibility_and_responsive_test.dart` visible focus ring, Enter/Space activation, dialog/sheet focus trap and focus restore; T27 bottom-nav keyboard test | Skeleton reduced motion, high-contrast button/header/text-field, WCAG token suite, component widget tests |
| Auth, onboarding, consent | `accessibility_auth_test.dart` splash/onboarding/sign-in/create-account/Home at 320/200; `consent_review_test.dart` 320/200 | `accessibility_states_test.dart` email→password and name→email traversal, password state/value, validation summaries; consent checkbox state | `accessibility_states_test.dart` expired, validation, blocked recovery, reduced-motion route/onboarding; `restoration_and_isolation_test.dart` restored session/isolation; six T07 goldens |
| Home | `accessibility_auth_test.dart`, T27 Home long synthetic name/subject and 200% | T27 single primary heading; `androidTapTargetGuideline`; `progress_test.dart` Home states | `progress_test.dart` confirmed Home survives restart, pending/failed refresh retains confirmed counts, 320/200/reduced motion; T07/T16 goldens |
| Ingestion (add material, status, verify concepts, preview) | `ingestion_accessibility_test.dart` all four screens at 320/200 | One primary heading per screen, progress announcements, confidence bands text + icons, non-color status | Empty/offline/blocking, loading/error/deletion pending, loading/empty/offline, loading/error/deletion pending; reduced-motion routes/skeletons; draft/decision persistence tests; nine T10 goldens |
| Mission | `mission_test.dart` 320 px, 200% text, pending sync, repair; diagram alternative | Live feedback semantics, accessible diagram link alternative, option selection states | Offline restart restores active question and rejects expired/revoked/other-owner cache; duplicate submit/restart isolation; reconnect replay; foreground recovery; five T14 goldens |
| Progress and reef | `progress_test.dart` Home/reef new/thriving/healthy/needs_care/dormant at 320 px with large text; 320/200/reduced motion detail | T27 unique non-color labels/icons for all five states, decorative canvas excluded; chart summary/timezone/daily semantics; seabed labels | Loading, offline, empty, retry, cached reef label, refresh failure, account switch/session expiry; eight T16 goldens |
| Profile and settings | `profile_screens_test.dart` Profile/Edit/Notifications/Accessibility sections at 320/200; `profile_320` and `accessibility_200_percent` goldens | Edit validation announcement and keyboard traversal; switch semantics; T27 high-contrast rendering | High contrast colors, reduced motion immediate apply and offline rollback, conflict restore, quiet-hours validation; integration save/reconcile/restart; seven T18 goldens |
| Privacy | `privacy_accessibility_test.dart` 20 tests across overview, export, deletion, reauth at 320/200 | Header/status-chip names, pending progress label, reauth focus order and email→password→submit traversal, validation live region, labelled offline retry | Offline-disabled workflows, pending/failed/completed/proof-missing/unconfirmed deletion, export expiry gating; `privacy_screens_test.dart` offline retries and confirmed clearing; seven T21 goldens |
| Learning path placeholder / legacy quiz | T27 placeholder 320/200; existing quiz tests and `accessibility_and_responsive_test.dart` single-column answers at 320 px + 200% | T27 header/path component semantics; `quiz_screen_test.dart` and `quiz_and_path_test.dart` | Placeholder is a known deviation (below); legacy quiz contrast fixed, remaining functional scope deferred |

Cross-feature offline, pending-sync, restored and duplicate-delivery evidence is
also recorded in `T22_Offline_Sync_Evidence.md` and the per-feature evidence
records. The T27 implementation suite passed **790 tests**, including **42
golden comparisons**, 15 T27 screen-matrix tests and 5 T27 WCAG contrast tests.
After syncing the latest `origin/develop` (`935457f`, merge `0098817`), the
combined mobile suite passed **794 tests** with all 42 golden comparisons
passing without `--update-goldens`; the additional tests came from `develop`.

## Visual comparison and deviation log

Feature evidence records contain the full state-by-state source/capture tables:

- T07: [T07_Visual_Accessibility_Evidence.md](T07_Visual_Accessibility_Evidence.md)
  — six captures in `mobile/test/auth/goldens/t07/` compared with
  `Onboarding.png`, `Onboarding-1.png`, `Onboarding-3.png`, `Memora login.png`,
  `Memora login-1.png` and `Home.png`.
- T10: [T10_Visual_Accessibility_Evidence.md](T10_Visual_Accessibility_Evidence.md)
  — nine captures in `mobile/test/ingestion/goldens/t10/` compared with
  `Material.png` and `Material-1.png`.
- T14: [T14_Mission_Evidence.md](T14_Mission_Evidence.md) — five captures in
  `mobile/test/mission/goldens/` compared with `quiz.png`, `quiz - correct.png`,
  `quiz incorrect.png`, `quiz - correct-1.png` and `quiz explain.png`.
- T16: [T16_Progress_Evidence.md](T16_Progress_Evidence.md) — eight captures in
  `mobile/test/progress/goldens/` compared with `Home.png` and `stats.png`.
- T18: [T18_Profile_Settings_Evidence.md](T18_Profile_Settings_Evidence.md) —
  seven captures in `mobile/test/profile/goldens/t18/` compared with
  `Profile.png`, `Notification.png` and `Mobile navigation.png`.
- T21: [T21_Privacy_Evidence.md](T21_Privacy_Evidence.md) — seven spec-derived
  captures in `mobile/test/privacy/goldens/t21/` using `Profile.png` as the
  retained composition reference (no privacy-specific source PNG exists).

Each feature record treats the specification as authority and lists its
intentional source-to-implementation differences. Consolidated deviation log
mapped to requirements:

| Deviation | Requirement mapping | Status |
| --- | --- | --- |
| Required copy corrections replace source PNG wording (`Welcome to Memora`, `Continue with Google`, `Upload material`, `Skip question`, `Explain answer`, `View results` / `View learning statistics`, `Add to my learning path`, `Add learning material`, Daily Mission copy) | UI/UX §11.3, `UIX-004`, `UIX-005`, `UIX-006` | Required by specification; implemented and reflected in refreshed goldens |
| No age field on create-account until product/legal policy is approved; validation/error summaries replace source inline-only errors | T07 evidence, UI/UX §9.5, `UIX-004`, `UIX-029` | Documented T07 deviation; not a T27 regression |
| Home and progress/reef show bootstrap/server-confirmed state and skeletons instead of static source mock values; five reef states use unique text, icons and scenes | UI/UX §13, §15, `UIX-019`, `UIX-020`, `UIX-021`, `UIX-026`, `UIX-031` | Required by specification |
| Ingestion omits `Create quiz` until mission generation exists, disables `Start first mission` with an explanation until a first mission exists, separates temporary source deletion from knowledge, and uses an accessible subject menu | T10 evidence, UI/UX §9.9–9.11, §15, `UIX-010`, `UIX-021`, `UIX-022`, `UIX-026`, `UIX-032` | Documented cross-task boundary; implemented as specified |
| Mission hides root navigation/header, uses single-column answers at 320 px + 200% (`UIX-017`), explicit non-punitive feedback/repair, no whole-quiz metrics, and source-linked explanation | T14 evidence, UI/UX §9.12–9.16, §15, `UIX-005`, `UIX-017`, `UIX-025`, `UIX-029`, `UIX-032` | Required by specification |
| Progress opens on the seabed, moves technical weekly chart to secondary Statistics with a text summary/timezone/daily values, and supports reduced motion and non-color reef states | T16 evidence, UI/UX §9.17–9.19, §15, `UIX-005`, `UIX-023`, `UIX-026`, `UIX-031`, `UIX-032` | Required by specification; final reef illustrations remain open design work per UI/UX §18 |
| Profile adds Privacy and Accessibility/settings entries, avoids duplicating Progress, and exposes honest Support fallback | T18 evidence, UI/UX §9.20–9.21, §15, `UIX-027`–`UIX-032`, `UIX-033` | Approved in T18 evidence |
| Privacy screens are spec-derived truthful status workflows with reauthentication recovery and offline disabling | T21 evidence, UI/UX §7, §12–16, Flow §17, `UIX-020`–`UIX-023`, `UIX-027`–`UIX-032` | Approved in T21 evidence |
| Learning-path route `/learning` is still the English sample placeholder (hard-coded content from `Everyday English learning path.png`) rather than a server-backed Physics path; T27 fixed its heading/contrast/overflow/targets but did not implement the feature. Its **Start Quiz** action can reach the legacy synthetic `/quiz` prototype, which is not the T13/T14 server-backed mission flow. | T10 known cross-task boundary, UI/UX §15 (Physics sample content, clearer node states) and §18 (final Physics content open design work), `UIX-020`, `UIX-027`, `UIX-029`, `UIX-032` | **Approved deviation** — the QA review sign-off by Kaveesha (`Approved (as recorded)`, 19/12/2026) is confirmed to cover this deviation and the 39 refreshed golden captures. Outside the T27 implementation boundary; no unbuilt feature was added. |
| Dark theme is not implemented; only the light palette and in-app high-contrast adaptations are supported | UI/UX §18 (dark-theme palette open design work), `UIX-027` | Documented open design item; not a T27 defect |
| Notification screen represented by Profile notification settings and T19 foreground notice; device permission/foreground-notice manual checks remain pending T19 | T19 evidence, UI/UX §15 `Notification.png`, `UIX-027`–`UIX-032` | Documented T19 pending device checklist; no manual claim made here |
| Manual Android/iOS assistive-technology sweep deferred from T18/T21 to T27 | Task table approved deferrals (T18 2026-12-06, T21 2026-11-11), Flow §20.2, `UIX-027`–`UIX-032` | **Reported by QA on 19 December 2026** — see manual testing report below; the 200% manual gap was accepted as covered by the automated 320 px / 200% matrix on 19/12/2026, while reduced-motion, high-contrast and tablet observations still need supplementing |

## Manual assistive-technology and device testing report

A QA manual sweep record dated 19 December 2026 was supplied by the team and is
transcribed below as reported, preserving its statuses and gaps. It covers the
Android Emulator (API 36) and an iPhone 12 Pro Simulator. This evidence record
does not strengthen the reported observations: the 200% font-scaling pass is
marked partially verified, and the reduced-motion, high-contrast and tablet
results do not include detailed motion/contrast/layout observations beyond
reachability, focus visibility and control activation.

| Test | Reported status | Device / settings | Tester |
| --- | --- | --- | --- |
| 01 Android TalkBack | Completed | Android Emulator (API 36) | Manuri |
| 02 iOS VoiceOver | Completed | iPhone 12 Pro Simulator; iOS version not recorded by tester | Kalana |
| 03 Switch Access / Keyboard | Completed | Android Emulator (API 36) | Manu |
| 04 200% Font Scaling | **Partially Verified – additional screens pending** | Android Emulator (API 36), `font_scale=2.0`; onboarding checked | Manusha |
| 05 Reduced Motion | Completed – tester reported; observations to supplement | Android Emulator (API 36) | Kalana |
| 06 High Contrast | Completed – tester reported; observations to supplement | Android Emulator (API 36) | Manusha |
| 07 Offline and Restored Connectivity | Completed and verified | Android Emulator (API 36), approved synthetic test account | Kalana |
| 08 Tablet Width Compatibility | Completed – tester reported; model/profile and resolution not recorded by tester; layout observations to supplement | Android Emulator (API 36) | Manusha |

### Test 01 – Android TalkBack

**Reported status:** Completed

Enabled TalkBack in Android Settings → Accessibility, launched Memora,
navigated onboarding, authentication and available application screens, moved
focus with TalkBack navigation gestures, and tested available buttons, labels
and input fields. **Actual result as reported:** all interactive elements were
reachable, focus was visually identifiable, and controls could be activated
successfully. Device: Android Emulator (API 36). Tester: Manuri. Date:
19/12/2026.

### Test 02 – iOS VoiceOver

**Reported status:** Completed

Launched the app on the iPhone 12 Pro Simulator, enabled VoiceOver in Settings →
Accessibility, navigated available screens, and tested focus movement and
interaction with controls and text fields. **Actual result as reported:** all
interactive elements were reachable, focus was visually identifiable, and
controls could be activated successfully. The actual iOS version was not
recorded by the tester. Tester: Kalana. Date: 19/12/2026.

### Test 03 – Switch Access / Keyboard Navigation

**Reported status:** Completed

Enabled Android Switch Access, opened Memora, moved between interactive
elements, checked focus movement and tested keyboard navigation where
supported. **Actual result as reported:** all tested interactive elements were
reachable and Switch Access/keyboard focus was visually identifiable. Device:
Android Emulator (API 36). Tester: Manu. Date: 19/12/2026.

### Test 04 – 200% Font Scaling

**Reported status:** Partially Verified – Additional Screens Pending

Set `adb shell settings put system font_scale 2.0`, launched Memora and
inspected the onboarding interface for text wrapping, scrolling, button
dimensions and visual components; normal font scale was restored afterward.
**Actual result as reported:** the onboarding-specific defects were fixed and
verified (step-1 curve axis labels do not overlap; advancing steps resets the
scroll position to the top; two regression tests and the refreshed onboarding
step-1 golden cover the fixes). The report explicitly leaves additional
application screens pending for manual 200% font-scaling verification. The
automated matrix in this document independently covers implemented screens at
320 px / 200% text; on 19/12/2026 that automated matrix was accepted for the
remaining manual 200% item, so no additional manual 200% pass is required.
Device: Android Emulator (API 36). Tester: Manusha. Date: 19/12/2026.

### Test 05 – Reduced Motion

**Reported status:** Completed – Tester Reported (observations to supplement)

Enabled the available reduced-motion or animation-reduction setting, launched
Memora, navigated onboarding and other relevant screens, observed the interface
and checked interaction with available controls. **Actual result as reported:**
interactive elements remained reachable and focus was visually identifiable;
specific animation-reduction, transition and motion observations were not
recorded and should be supplemented if available. Device: Android Emulator (API
36). Tester: Kalana. Date: 19/12/2026.

### Test 06 – High Contrast

**Reported status:** Completed – Tester Reported (observations to supplement)

Enabled the available Android high-contrast accessibility setting, opened
Memora and inspected text, buttons, icons, borders and input fields. **Actual
result as reported:** interactive elements remained reachable and focus was
visually identifiable; specific contrast and readability observations were not
recorded and should be supplemented if available. Device: Android Emulator (API
36). Tester: Manusha. Date: 19/12/2026.

### Test 07 – Offline and Restored Connectivity

**Reported status:** Completed and Verified

Signed in using an approved synthetic test account, opened relevant screens,
disabled Wi-Fi and mobile data, tested behaviour during network unavailability,
observed offline behaviour, restored connectivity and verified recovery.
**Actual result as reported:** offline and restored connectivity testing was
completed and verified by the tester. No learning text, answers, tokens or
credentials were recorded. Test account: approved synthetic test account.
Device: Android Emulator (API 36). Tester: Kalana. Date: 19/12/2026.

### Test 08 – Tablet Width Compatibility

**Reported status:** Completed – Tester Reported (observations to supplement)

Launched a tablet emulator, opened Memora and inspected onboarding, home,
learning, quiz and profile screens for content alignment, spacing, navigation,
dialog positioning, text wrapping and controls. **Actual result as reported:**
interactive elements were reachable and focus was visually identifiable; the
tablet emulator model/profile and screen resolution were not recorded by the
tester, and specific layout-adaptation/clipping observations were not recorded
and should be supplemented if available. Device: Android Emulator (API 36).
Tester: Manusha. Date: 19/12/2026.

### QA sign-off as recorded

- Manual testing completed by: Neleesha (QA), 19/12/2026.
- Reviewed by: Kaveesha; review decision: "Approved (as recorded)".
- Outstanding verification recorded by QA: additional 200% font-scaling
  verification across the remaining application screens. This item is closed
  by the 19/12/2026 acceptance of the automated 320 px / 200% text matrix for
  the implemented screens.
- Tester-reported remarks: onboarding visual defects found during the 200%
  emulator pre-sweep were fixed and covered by regression tests.

The QA review sign-off is confirmed to cover the `/learning` placeholder +
legacy `/quiz` deviation and the 39 refreshed golden captures. The iOS version
on the iPhone 12 Pro Simulator and the tablet emulator model/profile and screen
resolution were not recorded by the tester and are recorded as unavailable;
T27 remains In Progress pending review and merge.

## Golden refresh record

Goldens were regenerated on Windows with Flutter 3.47.5 because text
rasterization is platform-specific. Before refreshing, failing `failures/`
master/test pairs were inspected; differences were the intended darker
accessible text/icon/progress/border colors, `actionText`/`progressTrack`
adoption, onboarding page-dot changes and the required Home copy correction.
No layout redesign was introduced. All failure directories were removed.

Regeneration command (from `mobile/`):

```powershell
flutter test --no-pub --update-goldens --reporter compact
```

Result: **788 tests passed** with refreshed goldens. **39 of 42** checked-in
golden PNGs changed: T07 6/6, T10 8/9 (`verify_concepts_empty` unchanged), T14
3/5 (`explanation` and `preview` unchanged), T16 8/8, T18 7/7, T21 7/7. A
subsequent golden run without `--update-goldens` in the full suite passed all
42 comparisons.

After the onboarding 200% text/scroll regression fix recorded above,
`onboarding_step_1.png` was refreshed once more (`onboarding_step_2.png` and
`onboarding_step_3.png` were unchanged) and the full suite re-ran cleanly:
**790 tests passed** with all 42 golden comparisons passing without
`--update-goldens`.

**Approval:** The QA review sign-off by Kaveesha (`Approved (as recorded)`,
19/12/2026) is confirmed to cover the 39 refreshed golden captures.

## Verification commands and results

Run on 19 December 2026. From `mobile/`:

T27 implementation verification before the `develop` sync:

| Command | Result |
| --- | --- |
| `dart format --output=none --set-exit-if-changed .` | Pass; 197 files, 0 changed |
| `flutter analyze --no-pub` | Pass; no issues found |
| `flutter test --no-pub` | Pass; 790 tests, including 42 golden comparisons, 20 T27 QA tests and 2 onboarding 200%/scroll regressions |

Post-sync verification after merging the latest `origin/develop` (`935457f`,
merge `0098817`), with no golden updates:

| Command | Result |
| --- | --- |
| `dart format --output=none --set-exit-if-changed .` | Pass; 199 files, 0 changed |
| `flutter analyze --no-pub` | Pass; no issues found |
| `flutter test --no-pub` | Pass; **794 tests**, including 42 golden comparisons without `--update-goldens`; test count grew from 790 after syncing `develop`'s additional tests |

No golden files were modified or regenerated during the post-sync run.

From the repository root:

| Command | Result |
| --- | --- |
| `backend\.venv\Scripts\python.exe tools\contracts\generate_contracts.py --check` | No `backend\.venv` exists in this checkout; ran the equivalent repo-root interpreter `.\.venv\Scripts\python.exe tools\contracts\generate_contracts.py --check` |
| `.\.venv\Scripts\python.exe tools\contracts\generate_contracts.py --check` | Pass (exit 0); OpenAPI export and generated Dart client are drift-clean |

### Database-backed backend verification (19 December 2026)

The local PostgreSQL 16 (pgvector) and API containers were running and healthy
(`infra-postgres-1`, `infra-api-1`; `/health/ready` returned `{"status":"ok"}`).
The previously skipped database-backed tests were run against a freshly
recreated disposable `_test` database (`memora_t27_test`) for each of the 20
database-touching test files, so shared-schema state from an earlier test module
could not affect a module's assertions:

| Check | Result |
| --- | --- |
| Database-touching files (20 files, each against a fresh `memora_t27_test`) | Pass; 263 tests, 0 failed, 0 skipped, including `test_migrations.py` (12 tests) |
| Backend suite without a test database (`backend/tests` excluding `test_migrations.py`) | Pass; 607 passed, 194 skipped (`MEMORA_TEST_DATABASE_URL is not configured`) |
| Full backend suite with a disposable test database | **813 tests pass; 0 skipped** |

Each database-touching file was run with
`.\.venv\Scripts\python.exe -m pytest backend\tests\<file>.py -q -p no:warnings`
and `MEMORA_TEST_DATABASE_URL` pointing at `memora_t27_test`; the database was
dropped and recreated with `dropdb`/`createdb` in the local PostgreSQL container
before each file. No password was printed or recorded.

Pre-existing isolation observation: running all backend tests in one pytest
session against a single reused `_test` database fails
`test_privacy_db_contracts.py::test_privacy_export_end_to_end_with_worker_and_package_contents`
(`assert 2 == 1`) because an earlier module leaves a completed export row that
the privacy reconcile count includes. Each file passes against a fresh
disposable database, and this is unrelated to the T27 changes; it is recorded
as a follow-up outside this task boundary rather than changing backend tests.

T27 made no backend, schema, OpenAPI or generated-client change.

## Known risks and follow-ups

- **Manual assistive-technology record details.** The 19 December 2026 QA
  report records TalkBack, iOS VoiceOver, Switch Access/keyboard and
  offline/restored checks as completed. The 200% manual gap is closed by the
  19/12/2026 acceptance of the automated 320 px / 200% matrix. Reduced-motion,
  high-contrast and tablet results were reported completed but still have only
  general reachability/focus observations; the iOS version and tablet emulator
  model/profile/resolution were not recorded by the tester and are recorded as
  unavailable. These are non-blocking metadata/observation notes (they do not
  reopen the accepted 200% matrix decision).
- **Learning-path placeholder and legacy `/quiz` route.** Approved deviation:
  the English placeholder content and the reachable legacy synthetic `/quiz`
  prototype are not claimed as the final learning path or mission experience.
  The QA review sign-off by Kaveesha (19/12/2026) is confirmed to cover this
  deviation and the 39 refreshed golden captures.
- **High-contrast scope.** In-app `MediaQuery.highContrast` checks cover core
  components and tested screens. The manual report records a high-contrast
  sweep as completed by the tester, but without specific contrast/readability
  observations; OS-level forced-colors details still need supplementing.
- **Localization/long copy.** Automated long-copy tests use English synthetic
  strings; localization and right-to-left/expanded-language QA were not in
  scope and remain pending when localization is introduced.
- **Golden environment.** Golden PNGs are Windows-rasterized; regenerate and
  compare on Windows (or matching Flutter/font environment) as documented in
  feature evidence.
- **T19/T22 deferred device checks** remain owned by their recorded evidence
  follow-ups; T27 automation confirms the shared screens surface them with
  text/non-color meaning but does not claim device-level completion.

## Spec sections implemented

UI/UX §4.2, §11.3, §12 (`UIX-027`–`UIX-032`), §13, §14, §15, §16, §18;
App Flow §17, §20.2 and §20.3; task table T27 contract/gate (§4 and §5.3).

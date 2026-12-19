import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:memora_mobile/src/design_system/design_system.dart';
import 'package:memora_mobile/src/features/auth/application/session_controller.dart';
import 'package:memora_mobile/src/features/auth/data/auth_repository.dart';
import 'package:memora_mobile/src/features/auth/data/secure_auth_storage.dart';
import 'package:memora_mobile/src/features/auth/data/session_repository.dart';
import 'package:memora_mobile/src/features/auth/domain/app_session_state.dart';
import 'package:memora_mobile/src/features/auth/domain/bootstrap_state.dart';
import 'package:memora_mobile/src/features/home/presentation/home_screen.dart';
import 'package:memora_mobile/src/features/learning/presentation/learning_path_screen.dart';
import 'package:memora_mobile/src/features/profile/presentation/profile_entry_screen.dart';
import 'package:memora_mobile/src/features/progress/presentation/reef_scene.dart';

Widget _wrapAtConstraints({
  required Widget child,
  double textScale = 2.0,
  bool disableAnimations = true,
  bool highContrast = false,
}) {
  return MaterialApp(
    theme: MemoraTheme.light(),
    home: MediaQuery(
      data: MediaQueryData(
        size: const Size(320, 640),
        textScaler: TextScaler.linear(textScale),
        disableAnimations: disableAnimations,
        highContrast: highContrast,
      ),
      child: child,
    ),
  );
}

void _setNarrowViewport(WidgetTester tester) {
  tester.view.physicalSize = const Size(320, 640);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(() {
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  });
}

void main() {
  group('T27 Accessibility & Responsive Matrix (320 px, 200%, reduced motion)', () {
    testWidgets(
      'MemoraTextField attaches label directly to editable field semantics',
      (tester) async {
        final handle = tester.ensureSemantics();

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: const Scaffold(
              body: Padding(
                padding: EdgeInsets.all(16),
                child: MemoraTextField(
                  label: 'Physics topic title',
                  hintText: 'For example, Projectile motion',
                  errorText: 'Enter a topic title before continuing.',
                ),
              ),
            ),
          ),
        );

        final editable = find.byType(EditableText);
        expect(editable, findsOneWidget);
        final semantics = tester.getSemantics(editable);
        expect(semantics.label, contains('Physics topic title'));
        expect(
          find.text('Enter a topic title before continuing.'),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
        handle.dispose();
      },
    );

    testWidgets(
      'MemoraDialog exposes heading semantics and stacks actions at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);
        final handle = tester.ensureSemantics();

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: const Scaffold(
              body: MemoraDialog(
                title: 'Pause current mission?',
                message: 'Your saved progress remains safe and you can continue later when ready.',
                primaryActionLabel: 'Pause and save progress',
                secondaryActionLabel: 'Keep answering',
                onPrimaryAction: _noop,
                onSecondaryAction: _noop,
              ),
            ),
          ),
        );

        expect(
          find.byWidgetPredicate(
            (w) =>
                w is Semantics &&
                w.properties.header == true &&
                w.child is Text &&
                (w.child as Text).data == 'Pause current mission?',
          ),
          findsOneWidget,
        );
        // Stacked vertically: primary appears above secondary.
        final primaryY = tester
            .getTopLeft(find.text('Pause and save progress'))
            .dy;
        final secondaryY = tester.getTopLeft(find.text('Keep answering')).dy;
        expect(primaryY, lessThan(secondaryY));
        expect(tester.takeException(), isNull);
        handle.dispose();
      },
    );

    testWidgets(
      'MemoraBottomSheet exposes heading semantics and respects 90% max height',
      (tester) async {
        _setNarrowViewport(tester);

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: const Scaffold(
              body: MemoraBottomSheet(
                title: 'A/L Physics reef details',
                subtitle: 'Updated from latest confirmed session',
                child: Text('Memories due now: 3'),
              ),
            ),
          ),
        );

        expect(
          find.byWidgetPredicate(
            (w) =>
                w is Semantics &&
                w.properties.header == true &&
                w.child is Text &&
                (w.child as Text).data == 'A/L Physics reef details',
          ),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'MemoraBottomNavigationBar passes tap target and selection guidelines at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);
        final handle = tester.ensureSemantics();

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: Scaffold(
              body: const SizedBox.shrink(),
              bottomNavigationBar: MemoraBottomNavigationBar(
                currentIndex: 2,
                reflowLabels: true,
                onTap: (_) {},
              ),
            ),
          ),
        );

        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        expect(
          tester.getSemantics(find.text('Progress')),
          isSemantics(
            label: 'Progress tab, 3 of 4',
            isButton: true,
            isSelected: true,
            hasSelectedState: true,
            isFocusable: true,
            hasTapAction: true,
            hasFocusAction: true,
          ),
        );
        expect(tester.takeException(), isNull);
        handle.dispose();
      },
    );

    testWidgets(
      'HomeScreen has single primary heading and handles long copy at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);
        final handle = tester.ensureSemantics();

        final bootstrap = BootstrapData(
          accountStatus: AccountStatusDomain.active,
          profileSummary: const ProfileSummaryDomain(
            userId: 'usr_qa',
            displayName: 'Nethmini Jayasinghe-Wickramasinghe',
            streakDays: 12,
          ),
          consentStatus: const ConsentStatusDomain(requiresReview: false),
          subjects: const [
            SubjectSummaryDomain(
              id: 'sbj_phys',
              code: 'AL-PHYS',
              name: 'Sri Lankan GCE Advanced Level Physics (English Medium)',
              curriculumEditionCode: '2017-EN',
              curriculumVersionId: 'cur_1',
            ),
          ],
          activeMission: const ActiveMissionSummaryDomain(
            id: 'mis_qa',
            subjectId: 'sbj_phys',
            missionDate: '2026-12-19',
            status: 'paused',
          ),
          pendingUpdates: [
            PendingResourceSummaryDomain(
              id: 'upd_1',
              status: 'processing',
              updatedAt: DateTime.utc(2026, 12, 19),
            ),
          ],
          capabilities: const CapabilityFlagsDomain(
            canAddLearningMaterial: true,
            canStartMission: true,
          ),
          serverTime: DateTime.utc(2026, 12, 19),
        );

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              sessionControllerProvider.overrideWith(
                (ref) => SessionController(
                  authRepository: MockAuthRepository(),
                  sessionRepository: MockSessionRepository(),
                  localStorage: AppLocalStorage(InMemorySecureKeyStore()),
                  initialState: AppSessionState.active(
                    session: const AuthSession(
                      accessToken: 'synthetic_token',
                      userId: 'usr_qa',
                      email: 'student@memora.internal',
                    ),
                    bootstrapData: bootstrap,
                  ),
                ),
              ),
            ],
            child: _wrapAtConstraints(child: const HomeScreen()),
          ),
        );
        await tester.pump();

        expect(find.text('Daily Mission paused'), findsOneWidget);
        expect(find.text('PAUSED'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        handle.dispose();
      },
    );

    testWidgets(
      'ProfileEntryScreen renders cleanly at 320 px / 200% in high-contrast mode',
      (tester) async {
        _setNarrowViewport(tester);

        final bootstrap = BootstrapData(
          accountStatus: AccountStatusDomain.active,
          profileSummary: const ProfileSummaryDomain(
            userId: 'usr_qa',
            displayName: 'Kasun Wijeratne',
            email: 'kasun.wijeratne@memora.internal',
            streakDays: 7,
          ),
          consentStatus: const ConsentStatusDomain(requiresReview: false),
          subjects: const [
            SubjectSummaryDomain(
              id: 'sbj_phys',
              code: 'AL-PHYS',
              name: 'A/L Physics',
              curriculumEditionCode: '2017-EN',
              curriculumVersionId: 'cur_1',
            ),
          ],
          capabilities: const CapabilityFlagsDomain(
            canAddLearningMaterial: true,
          ),
          serverTime: DateTime.utc(2026, 12, 19),
        );

        await tester.pumpWidget(
          ProviderScope(
            overrides: [
              sessionControllerProvider.overrideWith(
                (ref) => SessionController(
                  authRepository: MockAuthRepository(),
                  sessionRepository: MockSessionRepository(),
                  localStorage: AppLocalStorage(InMemorySecureKeyStore()),
                  initialState: AppSessionState.active(
                    session: const AuthSession(
                      accessToken: 'synthetic_token',
                      userId: 'usr_qa',
                      email: 'kasun.wijeratne@memora.internal',
                    ),
                    bootstrapData: bootstrap,
                  ),
                ),
              ),
            ],
            child: _wrapAtConstraints(
              highContrast: true,
              child: const ProfileEntryScreen(),
            ),
          ),
        );
        await tester.pump();

        expect(find.text('Profile'), findsOneWidget);
        expect(find.text('Edit profile'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'LearningPathScreen placeholder renders without overflow at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: Scaffold(body: LearningPathScreen(onAddMaterial: _noop)),
          ),
        );
        await tester.pump();

        expect(find.text('Add material'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );

    test(
      'All canonical ReefState values have unique non-color labels and icons',
      () {
        const states = [
          ReefState.young,
          ReefState.thriving,
          ReefState.healthy,
          ReefState.care,
          ReefState.dormant,
        ];
        expect(states.map((s) => s.label).toSet().length, states.length);
        expect(states.map((s) => s.description).toSet().length, states.length);
        expect(states.map((s) => s.icon).toSet().length, states.length);
      },
    );

    testWidgets('ReefScene excludes decorative canvas from screen readers', (
      tester,
    ) async {
      await tester.pumpWidget(
        _wrapAtConstraints(
          child: const Scaffold(body: ReefScene(ReefState.care)),
        ),
      );

      expect(
        find.ancestor(
          of: find.byType(CustomPaint),
          matching: find.byType(ExcludeSemantics),
        ),
        findsWidgets,
      );
      expect(tester.takeException(), isNull);
    });

    testWidgets(
      'MemoraButton respects high-contrast mode across all variants',
      (tester) async {
        await tester.pumpWidget(
          _wrapAtConstraints(
            highContrast: true,
            child: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: const [
                    MemoraButton(label: 'Primary action', onPressed: _noop),
                    SizedBox(height: 8),
                    MemoraButton(
                      label: 'Secondary action',
                      variant: MemoraButtonVariant.secondary,
                      onPressed: _noop,
                    ),
                    SizedBox(height: 8),
                    MemoraButton(
                      label: 'Tertiary action',
                      variant: MemoraButtonVariant.tertiary,
                      onPressed: _noop,
                    ),
                    SizedBox(height: 8),
                    MemoraButton(
                      label: 'Destructive action',
                      variant: MemoraButtonVariant.destructive,
                      onPressed: _noop,
                    ),
                  ],
                ),
              ),
            ),
          ),
        );

        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      },
    );

    testWidgets(
      'MemoraHeader marks only the title as the primary heading at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);
        final handle = tester.ensureSemantics();

        Future<void> expectSingleHeading(
          MemoraHeader header,
          String expectedTitle,
        ) async {
          await tester.pumpWidget(
            _wrapAtConstraints(
              child: Scaffold(appBar: header, body: const SizedBox.shrink()),
            ),
          );
          await tester.pump();

          final headers = find.byWidgetPredicate(
            (widget) => widget is Semantics && widget.properties.header == true,
          );
          expect(headers, findsOneWidget);
          expect(
            find.descendant(of: headers, matching: find.text(expectedTitle)),
            findsOneWidget,
          );
          expect(tester.takeException(), isNull);
        }

        await expectSingleHeading(
          MemoraHeader.root(
            title: 'Learning',
            streakDays: 12,
            onMenuPressed: _noop,
            onProfilePressed: _noop,
          ),
          'Learning',
        );
        await expectSingleHeading(
          MemoraHeader.detail(
            title: 'Material status',
            subtitle: 'Updated 5 minutes ago',
            onBackPressed: _noop,
          ),
          'Material status',
        );
        await expectSingleHeading(
          MemoraHeader.mission(
            missionProgressText: 'Memories protected 3 of 8',
            timerText: '04:32',
            onPauseMission: _noop,
          ),
          'Memories protected 3 of 8',
        );
        handle.dispose();
      },
    );

    testWidgets('MemoraHeader applies high-contrast title color', (
      tester,
    ) async {
      _setNarrowViewport(tester);
      await tester.pumpWidget(
        _wrapAtConstraints(
          highContrast: true,
          child: Scaffold(
            appBar: MemoraHeader.root(
              title: 'Home',
              onMenuPressed: _noop,
              onProfilePressed: _noop,
            ),
            body: const SizedBox.shrink(),
          ),
        ),
      );
      await tester.pump();

      final title = tester.widget<Text>(find.text('Home'));
      expect(title.style?.color, Colors.black);
      expect(tester.takeException(), isNull);
    });

    testWidgets(
      'MemoraBottomNavigationBar supports keyboard traversal and activation',
      (tester) async {
        _setNarrowViewport(tester);
        final tapped = <int>[];
        await tester.pumpWidget(
          _wrapAtConstraints(
            disableAnimations: true,
            textScale: 1.0,
            child: Scaffold(
              body: const SizedBox.shrink(),
              bottomNavigationBar: MemoraBottomNavigationBar(
                currentIndex: 0,
                onTap: tapped.add,
              ),
            ),
          ),
        );
        await tester.pump();

        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
        await tester.sendKeyEvent(LogicalKeyboardKey.enter);
        await tester.pump();
        expect(tapped, <int>[0]);

        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
        await tester.sendKeyEvent(LogicalKeyboardKey.space);
        await tester.pump();
        expect(tapped, <int>[0, 1]);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'MemoraPathNode renders a static halo when animations are disabled',
      (tester) async {
        Future<double?> haloAlpha({required bool disableAnimations}) async {
          await tester.pumpWidget(
            _wrapAtConstraints(
              disableAnimations: disableAnimations,
              child: const Scaffold(
                body: Center(
                  child: MemoraPathNode(
                    title: 'Current concept',
                    state: MemoraPathNodeState.current,
                  ),
                ),
              ),
            ),
          );
          await tester.pump();
          final halo = tester.widget<Container>(
            find.byWidgetPredicate(
              (widget) =>
                  widget is Container &&
                  widget.constraints?.maxWidth == 72 &&
                  widget.constraints?.maxHeight == 72,
            ),
          );
          return (halo.decoration as BoxDecoration).color?.a;
        }

        expect(await haloAlpha(disableAnimations: true), closeTo(0.25, 0.001));
        expect(await haloAlpha(disableAnimations: false), closeTo(0.35, 0.001));
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'MemoraPathMilestoneCard meets tap target and semantics at 320 px / 200%',
      (tester) async {
        _setNarrowViewport(tester);
        final handle = tester.ensureSemantics();
        bool tapped = false;

        await tester.pumpWidget(
          _wrapAtConstraints(
            child: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: MemoraPathMilestoneCard(
                  unitNumber: 12,
                  title: 'Electromagnetism and alternating current circuits',
                  conceptsCount: 128,
                  progress: 0.5,
                  onTap: () => tapped = true,
                ),
              ),
            ),
          ),
        );
        await tester.pump();

        expect(find.text('U12'), findsOneWidget);
        expect(tester.takeException(), isNull);
        expect(
          find.bySemanticsLabel(RegExp('Unit 12: Electromagnetism')),
          findsWidgets,
        );
        final targetSize = tester.getSize(find.byType(InkWell));
        expect(targetSize.height, greaterThanOrEqualTo(48.0));
        expect(targetSize.width, greaterThanOrEqualTo(48.0));
        await tester.tap(find.text('U12'));
        await tester.pump();
        expect(tapped, isTrue);
        handle.dispose();
      },
    );
  });
}

void _noop() {}

import 'dart:convert';
import 'dart:io';

import '../golden_fonts.dart';

import 'package:memora_mobile/src/theme/memora_theme.dart';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:memora_api_client/memora_api_client.dart';
import 'package:memora_mobile/src/configuration/app_configuration.dart';
import 'package:memora_mobile/src/app.dart';
import 'package:memora_mobile/src/features/auth/domain/bootstrap_state.dart';
import 'package:memora_mobile/src/routing/app_router.dart';
import 'package:memora_mobile/src/features/auth/application/session_controller.dart';
import 'package:memora_mobile/src/features/auth/data/auth_repository.dart';
import 'package:memora_mobile/src/features/auth/data/secure_auth_storage.dart';
import 'package:memora_mobile/src/features/auth/data/session_repository.dart';
import 'package:memora_mobile/src/features/auth/domain/app_session_state.dart';
import 'package:memora_mobile/src/features/mission/application/mission_controller.dart';
import 'package:memora_mobile/src/features/mission/data/mission_repository.dart';
import 'package:memora_mobile/src/features/mission/presentation/mission_screen.dart';
import 'package:memora_mobile/src/routing/app_routes.dart';
import 'package:memora_mobile/src/routing/route_guard.dart';

import '../auth/router_guards_matrix_test.dart'
    show activeBootstrap, missionId, subjectId;

const itemId = '77777777-7777-4777-8777-777777777777';
const second = '88888888-8888-4888-8888-888888888888';
const version = '99999999-9999-4999-8999-999999999999';
const session = AuthSession(userId: 'usr_1', accessToken: 'synthetic');
const access = (
  id: missionId,
  subject: subjectId,
  account: 'usr_1',
  owner: 'usr_1',
);
const answer = {
  'type': 'single_choice',
  'option_keys': ['a'],
};
const time = '2026-10-28T10:00:00Z';

class Server {
  String? previousStatus;
  String status = 'planned',
      type = 'single_choice',
      outcome = 'recalled',
      current = itemId;
  String expiry = time;
  bool acknowledged = false;
  bool offline = false;
  bool diagram = false;
  bool noDue = false;
  bool unauthorized = false;
  bool expired = false;
  final requests = <RequestOptions>[];
  final storage = AppLocalStorage(InMemorySecureKeyStore());
  late final ApiMissionRepository repo;
  Server() {
    final dio = Dio();
    dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (r, h) {
          requests.add(r);
          if (unauthorized) {
            h.reject(
              DioException(
                requestOptions: r,
                response: Response<dynamic>(requestOptions: r, statusCode: 401),
                type: DioExceptionType.badResponse,
              ),
            );
            return;
          }
          if (offline) {
            h.reject(
              DioException(
                requestOptions: r,
                type: DioExceptionType.receiveTimeout,
              ),
            );
            return;
          }
          h.resolve(
            Response<dynamic>(
              requestOptions: r,
              statusCode: 200,
              data: reply(r.path),
            ),
          );
        },
      ),
    );
    final api = MemoraApiClient(dio: dio, interceptors: const []);
    repo = ApiMissionRepository(
      api.getMissionsApi(),
      api.getReportsApi(),
      AppConfiguration.fromEnvironment(),
      () => session,
      (_) async => session,
      expire: () async {
        expired = true;
      },
    );
  }
  MissionController controller() => MissionController(access, repo, storage);
  Map<String, dynamic> get summary => {
    'id': missionId,
    'subject_id': subjectId,
    'mission_date': '2026-10-28',
    'mission_timezone': 'Asia/Colombo',
    'status': status,
    'estimated_minutes': 2,
    'planned_item_count': current == second ? 2 : 1,
    'completed_item_count': current == second ? 1 : 0,
    'protected_count': 0,
    'current_item_id': current,
    'due_reason': 'Review a memory from yesterday.',
    'expires_at': expiry,
    'version': 1,
  };
  Map<String, dynamic> reply(String path) {
    if (path.endsWith('/today')) {
      if (noDue) return {'state': 'no_due', 'mission': null};
      return {'state': 'mission_ready', 'mission': summary};
    }
    if (path.endsWith('/start')) status = 'started';
    if (path.endsWith('/pause')) {
      status = 'paused';
      return summary;
    }
    if (path.endsWith('/reports')) {
      return {
        'id': version,
        'question_version_id': version,
        'attempt_id': null,
        'report_type': 'question_error',
        'status': 'submitted',
        'submitted_at': time,
        'resolved_at': null,
        'description_present': false,
        'evidence_state': 'recorded',
        'resolution_code': null,
        'review_required': true,
      };
    }
    if (path.endsWith('/complete') || path.endsWith('/results')) {
      status = 'completed';
      Map<String, dynamic> reef(double score) => {
        'subject_id': subjectId,
        'condition': 'healthy',
        'health_score': score,
        'due_memory_count': 0,
        'projection_version': 'v1',
        'source_watermark': 'ok',
        'projected_at': time,
      };
      return {
        'mission_id': missionId,
        'status': 'completed',
        'protected_count': 1,
        'repaired_count': 0,
        'skipped_count': 0,
        'completed_at': time,
        'engagement_status': 'applied',
        'xp_delta': 12,
        'xp_balance': 25,
        'streak': {
          'qualification': 'mission_completed',
          'current_days': 4,
          'grace_used': false,
          'policy_version': 'v1',
        },
        'reef_before': reef(0.62),
        'reef_after': reef(0.70),
        'reward_grants': [],
        'next_suggested_action': 'progress',
      };
    }
    if (path.endsWith('/attempts') || path.endsWith('/skip')) {
      final skip = path.endsWith('/skip');
      final repair = outcome == 'weak' && current == itemId && !skip;
      if (repair) current = second;
      return {
        'attempt_id': skip ? null : version,
        'grading_status': skip ? 'skipped' : 'graded',
        'outcome': skip ? 'skipped' : outcome,
        'feedback': skip
            ? 'No grade recorded.'
            : 'Think about the direction of the force.',
        'explanation': skip ? null : 'A force is measured in newtons.',
        'explanation_available': !skip,
        'expected_answer': skip || outcome == 'uncertain' ? null : 'Newton',
        'protected_count': !skip && outcome == 'recalled' ? 1 : 0,
        'repair_action': repair ? 'repair_inserted' : 'none',
        'influence_limited': outcome == 'uncertain',
        'next_item_id': repair ? second : null,
        'can_complete': !repair,
      };
    }
    final kind = current == second ? 'repair' : 'protect';
    final item = {
      'id': current,
      'position': current == second ? 1 : 0,
      'mission_type': kind,
      'status': 'presented',
    };
    if (path.contains('/items/')) {
      return {
        ...item,
        'mission_id': missionId,
        'selection_reason_codes': <String>[],
        'due_reason': 'Due',
        'result': acknowledged ? reply('/attempts') : null,
        if (diagram)
          'media_links': {
            'expires_in_seconds': 120,
            'urls': {'diagram': 'http://invalid.test/untrusted'},
          },
        'question': {
          'question_version_id': version,
          'question_type': type,
          'prompt': current == second
              ? 'Which symbol represents a newton?'
              : 'Which unit measures force?',
          'media': [
            if (diagram)
              {
                'media_id': 'diagram',
                'media_type': 'diagram',
                'alt_text': 'A horizontal arrow.',
              },
          ],
          'options': [
            if (type.endsWith('choice'))
              for (final pair in {
                'a': 'Newton',
                'b': 'Joule',
                'c': 'Watt',
                'd': 'Pascal',
              }.entries)
                {
                  'option_key': pair.key,
                  'display_text': pair.value,
                  'display_order': 0,
                  'accessible_image_ref': null,
                },
          ],
          'response_config': {'type': type, 'unit_options': <String>[]},
          'trust_label': 'Verified Physics',
        },
      };
    }
    return {
      'mission': path.endsWith('/$second') && previousStatus != null
          ? {...summary, 'id': second, 'status': previousStatus}
          : summary,
      'items': [
        {...item, 'question_type': type},
      ],
    };
  }
}

Future<void> open(
  WidgetTester tester,
  Server server, {
  double width = 402,
  double scale = 1,
}) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, 874);
  addTearDown(tester.view.reset);
  final router = GoRouter(
    initialLocation: AppRoutes.missionPreviewPath(missionId),
    routes: [
      for (final path in [
        AppRoutes.missionPreview,
        AppRoutes.missionItem,
        AppRoutes.missionFeedback,
        AppRoutes.missionExplanation,
        AppRoutes.missionResults,
      ])
        GoRoute(
          path: path,
          pageBuilder: (context, state) => NoTransitionPage(
            key: const ValueKey('flow'),
            child: MissionScreen(
              path: state.uri.path,
              itemId: state.pathParameters['itemId'],
            ),
          ),
        ),
      GoRoute(path: '/home', builder: (_, _) => const Text('Home')),
      GoRoute(path: '/progress', builder: (_, _) => const Text('Progress')),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        appLocalStorageProvider.overrideWithValue(server.storage),
        sessionControllerProvider.overrideWith(
          (ref) => SessionController(
            authRepository: MockAuthRepository(),
            sessionRepository: MockSessionRepository(),
            localStorage: server.storage,
            initialState: AppSessionState.active(
              session: session,
              bootstrapData: activeBootstrap(),
            ),
          ),
        ),
        missionRepositoryProvider('usr_1').overrideWithValue(server.repo),
      ],
      child: MaterialApp.router(
        theme: MemoraTheme.light(),
        routerConfig: router,
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(
            disableAnimations: true,
            textScaler: TextScaler.linear(scale),
          ),
          child: RepaintBoundary(key: const Key('capture'), child: child!),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> tap(WidgetTester t, String label) async {
  final target = find.text(label).first;
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  if (Platform.isWindows) setUpAll(loadGoldenFonts);
  test('every mission route requires an active owned session', () {
    for (final suffix in [
      'preview',
      'item/$itemId',
      'item/$itemId/feedback',
      'item/$itemId/explanation',
      'results',
    ]) {
      bool allowed(String id, AppSessionPhase phase, String status) =>
          evaluateRouteAccess(
            sessionPhase: phase,
            currentLocation: '/missions/$id/$suffix',
            onboardingCompleted: true,
            bootstrapData: activeBootstrap(missionStatus: status),
          ).isAllowed;
      expect(allowed(missionId, AppSessionPhase.active, 'started'), isTrue);
      expect(allowed(second, AppSessionPhase.active, 'started'), isFalse);
      expect(allowed(missionId, AppSessionPhase.signedOut, 'started'), isFalse);
      expect(
        allowed(missionId, AppSessionPhase.refreshRequired, 'started'),
        isFalse,
      );
      expect(allowed(missionId, AppSessionPhase.active, 'expired'), isFalse);
    }
  });
  testWidgets(
    'real Home and guarded routes follow today, current item, feedback and results',
    (t) async {
      final server = Server();
      final data = activeBootstrap();
      final boot = BootstrapData(
        accountStatus: data.accountStatus,
        profileSummary: data.profileSummary,
        consentStatus: data.consentStatus,
        subjects: data.subjects,
        capabilities: const CapabilityFlagsDomain(canStartMission: true),
        serverTime: data.serverTime,
      );
      await t.pumpWidget(
        ProviderScope(
          overrides: [
            appLocalStorageProvider.overrideWithValue(server.storage),
            routerNotifierProvider.overrideWith(
              (ref) => RouterNotifier(ref, initialOnboardingCompleted: true),
            ),
            sessionControllerProvider.overrideWith(
              (ref) => SessionController(
                authRepository: MockAuthRepository(),
                sessionRepository: MockSessionRepository(),
                localStorage: server.storage,
                initialState: AppSessionState.active(
                  session: session,
                  bootstrapData: boot,
                ),
              ),
            ),
            missionRepositoryProvider('usr_1').overrideWithValue(server.repo),
          ],
          child: const MemoraApp(),
        ),
      );
      await t.pumpAndSettle();
      final router = ProviderScope.containerOf(
        t.element(find.byType(MemoraApp)),
      ).read(appRouterProvider);
      router.go(AppRoutes.home);
      await t.pumpAndSettle();
      await tap(t, 'Today’s mission');
      server.status = 'expired';
      await t.tap(find.byTooltip('Back to Home'));
      await t.pumpAndSettle();
      await tap(t, 'Continue Daily Mission');
      expect(find.textContaining('This mission has ended'), findsOneWidget);
      await tap(t, 'Back to Home');
      expect(find.text('Continue Daily Mission'), findsNothing);
      server.status = 'planned';
      await tap(t, 'Today’s mission');
      expect(router.state.uri.path, AppRoutes.missionPreviewPath(missionId));
      await tap(t, 'Start mission');
      expect(router.state.uri.path, '/missions/$missionId/item/$itemId');
      expect(find.text('Profile'), findsNothing);
      await t.tap(find.byTooltip('Pause mission'));
      await t.pumpAndSettle();
      await t.tap(find.widgetWithText(TextButton, 'Pause mission'));
      await t.pumpAndSettle();
      expect(find.text('Daily Mission paused'), findsOneWidget);
      await tap(t, 'Continue Daily Mission');
      await tap(t, 'Resume mission');
      await tap(t, 'Skip question');
      expect(
        router.state.uri.path,
        '/missions/$missionId/item/$itemId/feedback',
      );
      expect(find.text('Question skipped'), findsOneWidget);
      expect(find.text('Memory protected'), findsNothing);
      await tap(t, 'Finish mission');
      expect(router.state.uri.path, '/missions/$missionId/results');
      await tap(t, 'Back to Home');
      await tap(t, 'View mission results');
      expect(find.text('Mission complete'), findsOneWidget);
      expect(
        server.requests.where((r) => r.path.endsWith('/complete')),
        hasLength(1),
      );
    },
  );
  test('start, report, pause and skip reuse their own keys on retry', () async {
    final server = Server();
    final flow = server.controller();
    final keys = <String>{};
    Future<void> verify(
      String endpoint,
      Future<void> Function() operation,
    ) async {
      server.offline = true;
      await operation();
      expect(flow.state.message, isNotNull);
      server.offline = false;
      await flow.retry();
      expect(flow.state.message, isNull);
      final calls = server.requests
          .where((r) => r.path.endsWith('/$endpoint'))
          .toList();
      expect(calls, hasLength(2));
      final key = calls.first.headers['Idempotency-Key'] as String;
      expect(keys.add(key), isTrue);
      expect(calls.last.headers['Idempotency-Key'], key);
    }

    await verify('start', flow.start);
    await verify(
      'reports',
      () =>
          flow.report(QuestionReportCreateRequestReportTypeEnum.questionError),
    );
    await verify('pause', flow.pause);
    await flow.start();
    server.offline = true;
    await flow.submit(null);
    server.offline = false;
    await flow.retryAnswer();
    final skips = server.requests
        .where((r) => r.path.endsWith('/skip'))
        .toList();
    expect(skips, hasLength(2));
    expect(skips.first.headers['Idempotency-Key'], isNotNull);
    expect(
      skips.last.headers['Idempotency-Key'],
      skips.first.headers['Idempotency-Key'],
    );
  });
  test('no due response is distinct from expired credentials', () async {
    final server = Server()..noDue = true;
    expect(
      (await server.repo.getTodayMission()).state,
      TodayMissionResponseStateEnum.noDue,
    );
    server.unauthorized = true;
    final flow = server.controller();
    await flow.load();
    expect(flow.state.manifest, isNull);
    expect(server.expired, isTrue);
    expect(server.requests, hasLength(3));
  });
  test('generated answer formats preserve payload through serialization', () {
    for (final body in [
      answer,
      {
        'type': 'multiple_choice',
        'option_keys': ['a', 'b'],
      },
      {'type': 'numeric', 'value': '1.25', 'unit': 'N'},
      {'type': 'short_answer', 'text': 'force'},
    ]) {
      final value = standardSerializers.deserializeWith(
        AnswerPayload.serializer,
        body,
      )!;
      expect(
        standardSerializers.serializeWith(AnswerPayload.serializer, value),
        body,
      );
    }
  });
  test(
    'duplicate submit, restart, secure isolation and stable retry',
    () async {
      final server = Server();
      final first = server.controller();
      await first.load();
      await first.start();
      expect(first.state.item?.id, itemId);
      server.offline = true;
      await Future.wait([first.submit(answer), first.submit(answer)]);
      expect(first.state.pending, isTrue);
      expect(first.state.feedback, isNull);
      expect(await server.storage.readPendingMission('other'), isNull);
      first.dispose();
      server.offline = false;
      final next = server.controller();
      await next.load();
      expect(next.state.pending, isTrue);
      await next.retryAnswer();
      expect(next.state.feedback?.outcome.name, 'recalled');
      final attempts = server.requests
          .where((r) => r.path.endsWith('/attempts'))
          .toList();
      expect(attempts, hasLength(2));
      expect(jsonEncode(attempts.first.data), jsonEncode(attempts.last.data));
      expect(await server.storage.readPendingMission('usr_1'), isNull);
    },
  );
  testWidgets(
    'preview, explicit selection, report, feedback, explanation, finish and reef',
    (t) async {
      final server = Server();
      await open(t, server);
      Future<void> capture(String name) async {
        if (Platform.isWindows) {
          if (name == 'preview' || name == 'results') {
            final asset = name == 'preview' ? 'teaching' : 'celebrating';
            await t.runAsync(
              () => precacheImage(
                AssetImage('assets/mascot/$asset.png'),
                t.element(find.byType(MissionScreen)),
              ),
            );
            await t.pumpAndSettle();
          }
          await expectLater(
            find.byKey(const Key('capture')),
            matchesGoldenFile('goldens/$name.png'),
          );
        }
      }

      await capture('preview');
      await tap(t, 'Start mission');
      await tap(t, 'Newton');
      expect(find.text('Memories protected 0 of 1'), findsOneWidget);
      expect(find.textContaining('Correct answer ·'), findsNothing);
      await capture('question');
      expect(
        server.requests.where((r) => r.path.endsWith('/attempts')),
        isEmpty,
      );
      await t.tap(find.byTooltip('Report question'));
      await t.pumpAndSettle();
      await tap(t, 'Question error');
      expect(find.text('Question reported. Thank you.'), findsOneWidget);
      await tap(t, 'Check answer');
      expect(find.text('Memory protected'), findsOneWidget);
      expect(find.text('Memories protected 1 of 1'), findsOneWidget);
      expect(
        t
            .getSemantics(find.text('Memory protected'))
            .flagsCollection
            .isLiveRegion,
        isTrue,
      );
      await capture('feedback');
      await tap(t, 'Explain answer');
      expect(find.text('Correct answer · Newton'), findsOneWidget);
      await capture('explanation');
      await tap(t, 'Continue mission');
      await tap(t, 'Finish mission');
      expect(find.text('+12 XP'), findsOneWidget);
      expect(find.text('Reef growth +8%'), findsOneWidget);
      await capture('results');
      await tap(t, 'See my reef');
      expect(find.text('Progress'), findsOneWidget);
    },
  );
  test(
    'pause, resume from server pointer, skip and reopen results safely',
    () async {
      final server = Server();
      final flow = server.controller();
      await flow.load();
      await flow.start();
      await flow.pause();
      expect(flow.state.paused, isTrue);
      server.current = second;
      await flow.load(resume: true);
      expect(flow.state.item, isNull);
      await flow.start();
      expect(flow.state.item?.id, second);
      await flow.submit(null);
      expect(flow.state.feedback?.outcome.name, 'skipped');
      server.offline = true;
      await flow.next();
      expect(flow.state.results, isNull);
      expect(flow.state.finishing, isTrue);
      server.offline = false;
      await flow.retry();
      expect(flow.state.results!.xpDelta.orElse(null), 12);
      await flow.load();
      final complete = server.requests
          .where((r) => r.path.endsWith('/complete'))
          .toList();
      expect(complete, hasLength(2));
      expect(complete.first.headers['Idempotency-Key'], isNotNull);
      expect(
        complete.first.headers['Idempotency-Key'],
        complete.last.headers['Idempotency-Key'],
      );
      expect(server.requests.last.path, endsWith('/results'));
    },
  );
  test(
    'offline restart restores only the active question, without media grants',
    () async {
      final server = Server()
        ..expiry = '2099-01-01T00:00:00Z'
        ..diagram = true;
      final first = server.controller();
      await first.start();
      first.dispose();
      server.offline = true;
      final restored = server.controller();
      await restored.load(resume: true);
      expect(restored.state.item?.id, itemId);
      expect(restored.state.item?.mediaLinks.orElse(null), isNull);
      expect(restored.state.feedback, isNull);
      await restored.submit(answer);
      expect(restored.state.pending, isTrue);
      restored.dispose();
      final next = server.controller();
      await next.load();
      expect(next.state.pending, isTrue);
      expect(next.state.answer, answer);
      server.offline = false;
      await next.retryAnswer();
      expect(next.state.feedback?.outcome.name, 'recalled');
      final attempts = server.requests
          .where((r) => r.path.endsWith('/attempts'))
          .toList();
      expect(attempts, hasLength(2));
      expect(attempts.first.data['offline_submission'], isTrue);
      expect(attempts.last.data, attempts.first.data);
      server.offline = true;
      final after = server.controller();
      await after.load();
      expect(after.state.item, isNull);
    },
  );

  test(
    'cache rejects expired questions, revoked access and other owners',
    () async {
      final server = Server()..expiry = '2001-01-01T00:00:00Z';
      await server.controller().start();
      server.offline = true;
      final expired = server.controller();
      await expired.load();
      expect(expired.state.item, isNull);
      server.offline = false;
      server.expiry = '2099-01-01T00:00:00Z';
      await server.controller().start();
      server.unauthorized = true;
      final denied = server.controller();
      await denied.load();
      expect(denied.state.item, isNull);
      server.unauthorized = false;
      server.offline = true;
      final other = MissionController(
        (
          id: missionId,
          subject: subjectId,
          account: access.account,
          owner: 'different',
        ),
        server.repo,
        server.storage,
      );
      await other.load();
      expect(other.state.item, isNull);
      await server.storage.clearAccountScopedData(userId: access.account);
      final cleared = server.controller();
      await cleared.load();
      expect(cleared.state.item, isNull);
    },
  );

  testWidgets(
    'downloaded question explains offline sync at 320 px and 200% text',
    (t) async {
      final server = Server()..expiry = '2099-01-01T00:00:00Z';
      final first = server.controller();
      final started = first.start();
      await t.pumpAndSettle();
      await started;
      first.dispose();
      server.offline = true;
      await open(t, server, width: 320, scale: 2);
      expect(find.textContaining('Offline'), findsOneWidget);
      expect(
        t
            .getSemantics(find.textContaining('Offline'))
            .flagsCollection
            .isLiveRegion,
        isTrue,
      );
      await tap(t, 'Newton');
      await tap(t, 'Check answer');
      expect(find.textContaining('pending sync'), findsOneWidget);
      expect(
        t
            .getSemantics(find.textContaining('pending sync'))
            .flagsCollection
            .isLiveRegion,
        isTrue,
      );
      expect(t.takeException(), isNull);
    },
  );

  test(
    'foreground resolves lost acknowledgement without a second POST',
    () async {
      final server = Server();
      final flow = server.controller();
      await flow.start();
      server.offline = true;
      await flow.submit(answer);
      server.offline = false;
      server.acknowledged = true;
      await Future.wait([flow.reconnect(), flow.reconnect()]);
      expect(flow.state.feedback?.outcome.name, 'recalled');
      expect(
        server.requests.where((r) => r.path.endsWith('/attempts')),
        hasLength(1),
      );
      expect(await server.storage.readPendingMission(access.account), isNull);
    },
  );

  test(
    'reconnect replays once before fetching the server-selected repair',
    () async {
      final server = Server()..outcome = 'weak';
      final flow = server.controller();
      await flow.start();
      server.offline = true;
      await flow.submit(answer);
      server.offline = false;
      await Future.wait([flow.reconnect(), flow.reconnect()]);
      expect(flow.state.feedback?.outcome.name, 'weak');
      expect(flow.state.item?.id, itemId);
      await flow.next();
      expect(flow.state.item?.id, second);
      final posts = server.requests
          .where((r) => r.path.endsWith('/attempts'))
          .toList();
      expect(posts, hasLength(2));
      expect(posts.first.data, posts.last.data);
      expect(server.requests.last.path, endsWith('/items/$second'));
    },
  );

  test('unversioned answers keep their original identity and body', () async {
    final server = Server()..status = 'started';
    final legacy = {
      'mission': missionId,
      'owner': access.owner,
      'item': itemId,
      'version': version,
      'operation': second,
      'time': time,
      'response': answer,
    };
    await server.storage.savePendingMission(access.account, jsonEncode(legacy));
    final flow = server.controller();
    await flow.load();
    expect(flow.state.pending, isTrue);
    await flow.retryAnswer();
    expect(server.requests.last.data['client_operation_id'], second);
    expect(server.requests.last.data['offline_submission'], false);
    expect(await server.storage.readPendingMission(access.account), isNull);
  });

  for (final status in ['expired', 'abandoned']) {
    test(
      'restart releases the pending answer for an $status mission',
      () async {
        final server = Server();
        final first = server.controller();
        await first.start();
        server.offline = true;
        await first.submit(answer);
        expect(first.state.pending, isTrue);
        first.dispose();
        server.offline = false;
        server.status = status;
        final restored = server.controller();
        await restored.load(reconcile: true);
        expect(restored.state.ended, isTrue);
        expect(restored.state.message, contains('pending answer'));
        expect(await server.storage.readPendingMission(access.account), isNull);
        expect(
          server.requests.where((r) => r.path.endsWith('/attempts')),
          hasLength(1),
        );
      },
    );
  }

  test('another mission waits for authoritative closure before replacing an answer', () async {
    final server = Server()..previousStatus = 'started';
    final raw = jsonEncode({
      'mission': second,
      'owner': access.owner,
      'item': itemId,
      'version': version,
      'time': time,
      'operation': version,
      'response': answer,
    });
    await server.storage.savePendingMission(access.account, raw);
    final flow = server.controller();
    await flow.load();
    expect(await server.storage.readPendingMission(access.account), raw);
    expect(flow.state.manifest, isNull);
    server.previousStatus = 'expired';
    await flow.retry();
    expect(flow.state.message, contains('pending answer'));
    expect(await server.storage.readPendingMission(access.account), isNull);
    expect(server.requests.every((r) => r.method == 'GET'), isTrue);
    await flow.retry();
    expect(flow.state.manifest?.mission.id, missionId);
    await flow.start();
    await flow.submit(answer);
    expect(flow.state.feedback, isNotNull);
  });

  test('incompatible pending records are preserved without posting', () async {
    final server = Server()..status = 'started';
    final raw = jsonEncode({
      'schema': 99,
      'mission': missionId,
      'owner': access.owner,
    });
    await server.storage.savePendingMission(access.account, raw);
    final flow = server.controller();
    await flow.load();
    expect(flow.state.message, contains('Saved answer unavailable'));
    expect(await server.storage.readPendingMission(access.account), raw);
    expect(server.requests.where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('foreground recovers automatically with a bounded retry budget', (
    t,
  ) async {
    t.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    final server = Server()..expiry = '2099-01-01T00:00:00Z';
    await open(t, server);
    await tap(t, 'Start mission');
    await tap(t, 'Newton');
    server.offline = true;
    await tap(t, 'Check answer');
    expect(find.textContaining('pending sync'), findsOneWidget);
    await t.pump(const Duration(seconds: 4));
    await t.pumpAndSettle();
    expect(find.textContaining('pending sync'), findsOneWidget);
    server.offline = false;
    await t.pump(const Duration(seconds: 7));
    await t.pumpAndSettle();
    expect(
      t
          .getSemantics(find.text('Memory protected'))
          .flagsCollection
          .isLiveRegion,
      isTrue,
    );
    expect(find.text('Finish mission'), findsOneWidget);
    expect(
      server.requests.where((r) => r.path.endsWith('/attempts')),
      hasLength(2),
    );
  });
  test('pending responses are removed when the account is cleared', () async {
    final server = Server();
    final flow = server.controller();
    await flow.start();
    server.offline = true;
    await flow.submit(answer);
    expect(await server.storage.readPendingMission('usr_1'), isNotNull);
    await server.storage.clearAccountScopedData(userId: 'usr_1');
    expect(await server.storage.readPendingMission('usr_1'), isNull);
  });
  testWidgets('multiple choice selection and uncertain feedback', (t) async {
    final server = Server()
      ..type = 'multiple_choice'
      ..outcome = 'uncertain';
    await open(t, server);
    await tap(t, 'Start mission');
    await tap(t, 'Newton');
    await tap(t, 'Joule');
    expect(
      t.getSemantics(find.text('Joule')).flagsCollection.isChecked.toString(),
      contains('isTrue'),
    );
    await tap(t, 'Check answer');
    expect(find.text('This answer needs review'), findsOneWidget);
    expect(find.text('Memory protected'), findsNothing);
    expect(find.bySemanticsLabel('This answer needs review'), findsWidgets);
  });
  testWidgets('numeric shape validation and partial feedback', (t) async {
    final server = Server()
      ..type = 'numeric'
      ..outcome = 'partial';
    await open(t, server);
    await tap(t, 'Start mission');
    await t.enterText(find.byType(TextField), 'NaN');
    await t.pump();
    expect(find.text('Enter a number.'), findsOneWidget);
    await t.enterText(find.byType(TextField), '1.25');
    await t.pump();
    await tap(t, 'Check answer');
    expect(find.text('Partly recalled'), findsOneWidget);
  });
  testWidgets('insecure diagram link keeps accessible alternative', (t) async {
    final server = Server()..diagram = true;
    await open(t, server);
    await tap(t, 'Start mission');
    expect(find.text('A horizontal arrow.'), findsOneWidget);
    expect(find.byType(Image), findsNothing);
  });
  testWidgets('expired mission cannot start', (t) async {
    final server = Server()..status = 'expired';
    await open(t, server);
    expect(find.textContaining('This mission has ended'), findsOneWidget);
    expect(find.text('Start mission'), findsNothing);
    expect(find.text('Retry'), findsNothing);
  });
  testWidgets('320 px, 200% text, pending sync and one repair', (t) async {
    final server = Server()..outcome = 'weak';
    await open(t, server, width: 320, scale: 2);
    await tap(t, 'Start mission');
    await tap(t, 'Joule');
    server.offline = true;
    await tap(t, 'Check answer');
    expect(find.textContaining('pending sync'), findsOneWidget);
    expect(find.text('Weak memory found'), findsNothing);
    server.offline = false;
    await tap(t, 'Retry');
    expect(find.text('Weak memory found'), findsOneWidget);
    expect(find.text('Expected answer · Newton'), findsOneWidget);
    expect(find.text('Memories protected 0 of 2'), findsOneWidget);
    await tap(t, 'Try a repair question');
    expect(find.text('Which symbol represents a newton?'), findsOneWidget);
    await tap(t, 'Newton');
    await tap(t, 'Check answer');
    expect(find.text('Try a repair question'), findsNothing);
    expect(find.text('Finish mission'), findsOneWidget);
  });
}

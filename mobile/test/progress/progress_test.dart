import 'dart:async';

import 'package:memora_mobile/src/app.dart';
import 'package:memora_mobile/src/routing/app_router.dart';
import 'package:memora_mobile/src/routing/app_routes.dart';
import 'package:memora_mobile/src/features/mission/data/mission_repository.dart';

import '../mission/mission_test.dart' show Server, itemId;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import '../golden_fonts.dart';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:memora_api_client/memora_api_client.dart';
import 'package:memora_mobile/src/configuration/app_configuration.dart';
import 'package:memora_mobile/src/features/auth/application/session_controller.dart';
import 'package:memora_mobile/src/features/auth/data/auth_repository.dart';
import 'package:memora_mobile/src/features/auth/data/secure_auth_storage.dart';
import 'package:memora_mobile/src/features/auth/data/session_repository.dart';
import 'package:memora_mobile/src/features/auth/domain/app_session_state.dart';
import 'package:memora_mobile/src/features/auth/domain/bootstrap_state.dart';
import 'package:memora_mobile/src/features/home/presentation/home_screen.dart';
import 'package:memora_mobile/src/features/progress/application/progress_controller.dart';
import 'package:memora_mobile/src/features/progress/data/progress_repository.dart';
import 'package:memora_mobile/src/features/progress/presentation/progress_entry_screen.dart';
import 'package:memora_mobile/src/theme/memora_theme.dart';

import '../auth/router_guards_matrix_test.dart'
    show activeBootstrap, subjectId, missionId;

const owner = 'usr_1';
const auth = AuthSession(userId: owner, accessToken: 'synthetic');
const config = AppConfiguration(
  supabaseUrl: 'https://example.invalid',
  supabasePublishableKey: 'test',
  apiBaseUrl: 'https://example.invalid',
  oauthRedirectUri: 'test://callback',
  platform: 'android',
);
const instant = '2026-10-27T04:00:00Z';
const grantId = '77777777-7777-4777-8777-777777777777';

class Fixture {
  bool upcomingReview = false;
  String condition = 'healthy', status = 'started';
  bool offline = false,
      empty = false,
      placed = false,
      failPatch = false,
      unauthorized = false,
      expired = false;
  String? slot;
  Completer<void>? gate;
  final requests = <RequestOptions>[];
  late final ProgressRepository repository;
  AuthSession? current = auth;

  Fixture() {
    final dio = Dio();
    dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (r, h) async {
          requests.add(r);
          if (gate != null) await gate!.future;
          if (offline || unauthorized || failPatch && r.method == 'PATCH') {
            h.reject(
              DioException(
                requestOptions: r,
                type: unauthorized
                    ? DioExceptionType.badResponse
                    : DioExceptionType.connectionError,
                response: unauthorized
                    ? Response<dynamic>(requestOptions: r, statusCode: 401)
                    : null,
              ),
            );
            return;
          }
          h.resolve(
            Response<dynamic>(
              requestOptions: r,
              statusCode: 200,
              data: reply(r),
            ),
          );
        },
      ),
    );
    repository = ProgressRepository(
      MemoraApiClient(dio: dio, interceptors: const []),
      config,
      () => current,
      (_) async => null,
      () async {
        expired = true;
      },
      canPlan: () => true,
    );
  }
  Map<String, dynamic> get grant => {
    'grant_id': grantId,
    'reward_code': 'pearl',
    'reward_type': 'decoration',
    'title': 'Pearl star',
    'asset_key': 'star',
    'granted_at': instant,
    'placement_state': placed ? 'placed' : 'unplaced',
    'placed_subject_id': placed ? subjectId : null,
    'placement_slot': slot,
    'version': placed ? 2 : 1,
    'permitted_actions': placed ? ['move', 'remove'] : ['place'],
  };
  Map<String, dynamic> reply(RequestOptions r) {
    final path = r.path;
    if (path.endsWith('/missions/today')) {
      if (!upcomingReview && condition != 'needs_care') {
        return {'state': 'no_due', 'mission': null};
      }
      status = 'planned';
      return Server().reply(path);
    }
    final due = condition == 'needs_care' ? 5 : 0;
    final summary = {
      'subject_id': subjectId,
      'condition': condition,
      'health_score': .62,
      'due_memory_count': due,
      'projection_version': 'reef-v1',
      'source_watermark': 'fixture',
      'projected_at': instant,
    };
    final reef = {
      ...summary,
      'subject_name': 'A/L Physics',
      'recent_evidence_score': .7,
      'prerequisite_risk': .1,
      'last_mission_at': condition == 'new' ? null : instant,
      'next_review_at': condition == 'new' ? null : '2026-10-29T04:00:00Z',
      'path_memories': 12,
      'reviewed_memories': condition == 'new' ? 0 : 7,
    };
    if (path.endsWith('/home')) {
      return {
        'state': switch (status) {
          'planned' => 'mission_ready',
          'completed' => 'mission_complete',
          'setup' => 'setup',
          'none' => 'cared_for',
          _ => 'mission_in_progress',
        },
        'mission': {'none', 'setup'}.contains(status)
            ? null
            : {
                'id': missionId,
                'status': status,
                'mission_date': '2026-10-28',
                'subject_id': subjectId,
                'estimated_minutes': 4,
                'planned_item_count': 5,
                'completed_item_count': 2,
              },
        'reef': empty ? null : summary,
        'xp_balance': 324,
        'streak_days': 7,
        'server_time': instant,
        'local_date': '2026-10-28',
        'timezone': 'Asia/Colombo',
      };
    }
    if (path.endsWith('/seabed')) {
      return {
        'reefs': empty ? [] : [reef],
        'projection_version': 'reef-v1',
      };
    }
    if (path.endsWith('/reefs/$subjectId')) {
      return {
        ...reef,
        'rewards': [grant],
      };
    }
    if (path.endsWith('/statistics')) {
      return {
        'period_start': '2026-10-22',
        'period_end': '2026-10-28',
        'timezone': 'Asia/Colombo',
        'xp_earned': 76,
        'missions_completed': 3,
        'memories_protected': 6,
        'memories_repaired': 1,
        'active_days': 3,
        'summary': '76 XP from 3 missions.',
        'xp_series': [
          for (final entry in {22: 16, 25: 26, 28: 34}.entries)
            {'day': '2026-10-${entry.key}', 'xp': entry.value},
        ],
      };
    }
    if (path.endsWith('/rewards')) {
      return {
        'items': empty ? [] : [grant],
      };
    }
    if (path.endsWith('/$grantId') && r.method == 'PATCH') {
      slot = r.data['placement_slot'] as String?;
      placed = slot != null;
      return grant;
    }
    throw StateError('Unexpected route');
  }
}

Future<void> open(
  WidgetTester t,
  Fixture f, {
  bool home = false,
  bool narrow = false,
  bool settle = true,
  AppLocalStorage? persisted,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = Size(narrow ? 320 : 402, 874);
  addTearDown(t.view.reset);
  final storage = persisted ?? AppLocalStorage(InMemorySecureKeyStore());
  await t.pumpWidget(
    ProviderScope(
      overrides: [
        appConfigurationProvider.overrideWithValue(config),
        appLocalStorageProvider.overrideWithValue(storage),
        sessionControllerProvider.overrideWith(
          (ref) => SessionController(
            authRepository: MockAuthRepository(),
            sessionRepository: MockSessionRepository(),
            localStorage: storage,
            initialState: AppSessionState.active(
              session: auth,
              bootstrapData: activeBootstrap().copyWith(
                capabilities: const CapabilityFlagsDomain(
                  canStartMission: true,
                  canAddLearningMaterial: true,
                ),
              ),
            ),
          ),
        ),
        progressRepositoryProvider(owner).overrideWithValue(f.repository),
      ],
      child: MaterialApp(
        theme: MemoraTheme.light(),
        home: home ? const HomeScreen() : const ProgressEntryScreen(),
        builder: (ctx, child) => MediaQuery(
          data: MediaQuery.of(ctx).copyWith(
            disableAnimations: true,
            textScaler: TextScaler.linear(narrow ? 2 : 1),
          ),
          child: RepaintBoundary(key: const Key('capture'), child: child!),
        ),
      ),
    ),
  );
  if (settle) await t.pumpAndSettle();
}

Future<void> capture(WidgetTester t, String name) async {
  if (Platform.isWindows) {
    await expectLater(
      find.byKey(const Key('capture')),
      matchesGoldenFile('goldens/$name.png'),
    );
  }
}

Future<void> tap(WidgetTester t, String label) async {
  final target = find.text(label).first;
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

void main() {
  testWidgets('Home asks the planner about upcoming first reviews', (t) async {
    final f = Fixture()
      ..status = 'none'
      ..condition = 'new'
      ..upcomingReview = true;
    await open(t, f, home: true);
    expect(find.text('Start Daily Mission'), findsOneWidget);
    expect(f.requests.map((r) => r.path), [
      '/v1/home',
      '/v1/missions/today',
      '/v1/home',
    ]);
  });
  testWidgets('Home resolves a due but unplanned mission through the planner', (
    t,
  ) async {
    final f = Fixture()
      ..status = 'none'
      ..condition = 'needs_care';
    await open(t, f, home: true);
    expect(find.text('Start Daily Mission'), findsOneWidget);
    expect(find.textContaining('about 4 min'), findsOneWidget);
    expect(f.requests.map((r) => r.path), [
      '/v1/home',
      '/v1/missions/today',
      '/v1/home',
    ]);
  });
  testWidgets(
    'confirmed Home and seabed survive a restart and are cleared on sign-out',
    (t) async {
      final store = AppLocalStorage(InMemorySecureKeyStore());
      await open(t, Fixture(), persisted: store);
      expect(await store.readSnapshot(owner, 'seabed'), isNotNull);
      await t.pumpWidget(const SizedBox.shrink());
      final offline = Fixture()..offline = true;
      await open(t, offline, home: true, persisted: store);
      expect(find.text('2 of 5 completed'), findsOneWidget);
      expect(find.textContaining('Last synced'), findsOneWidget);
      await t.pumpWidget(const SizedBox.shrink());
      await open(t, offline, persisted: store);
      expect(find.textContaining('Last synced'), findsWidgets);
      expect(await store.readSnapshot('other', 'home'), isNull);
      await store.clearAccountScopedData(userId: owner);
      expect(await store.readSnapshot(owner, 'home'), isNull);
      expect(await store.readSnapshot(owner, 'seabed'), isNull);
    },
  );
  testWidgets(
    'pending work and a failed Home refresh keep the last confirmed counts',
    (t) async {
      final f = Fixture();
      await open(t, f, home: true);
      final scope = ProviderScope.containerOf(
        t.element(find.byType(HomeScreen)),
      );
      await scope
          .read(appLocalStorageProvider)
          .savePendingMission(
            owner,
            '{"mission":"$missionId","item":"$itemId"}',
          );
      f.offline = true;
      f.condition = 'thriving';
      unawaited(scope.read(homeReadProvider(owner).notifier).reload());
      await t.pumpAndSettle();
      expect(find.text('2 of 5 completed'), findsOneWidget);
      expect(find.text('Healthy'), findsOneWidget);
      expect(find.textContaining('Last synced'), findsOneWidget);
      expect(find.text('Thriving'), findsNothing);
    },
  );

  testWidgets(
    'Home resumes the server item and results open the current reef',
    (t) async {
      final f = Fixture();
      final m = Server()..status = 'started';
      await t.pumpWidget(
        ProviderScope(
          overrides: [
            routerNotifierProvider.overrideWith(
              (ref) => RouterNotifier(ref, initialOnboardingCompleted: true),
            ),
            appConfigurationProvider.overrideWithValue(config),
            appLocalStorageProvider.overrideWithValue(m.storage),
            sessionControllerProvider.overrideWith(
              (ref) => SessionController(
                authRepository: MockAuthRepository(),
                sessionRepository: MockSessionRepository(),
                localStorage: m.storage,
                initialState: AppSessionState.active(
                  session: auth,
                  bootstrapData: activeBootstrap(missionStatus: 'started')
                      .copyWith(
                        capabilities: const CapabilityFlagsDomain(
                          canStartMission: true,
                        ),
                      ),
                ),
              ),
            ),
            progressRepositoryProvider(owner).overrideWithValue(f.repository),
            missionRepositoryProvider(owner).overrideWithValue(m.repo),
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
      await tap(t, 'Continue Daily Mission');
      expect(router.state.uri.path, '/missions/$missionId/item/$itemId');
      await tap(t, 'Newton');
      await tap(t, 'Check answer');
      f.status = 'completed';
      await tap(t, 'Finish mission');
      await tap(t, 'See my reef');
      expect(router.state.uri.path, AppRoutes.progress);
      expect(find.text('Healthy'), findsOneWidget);
      expect(f.requests.where((r) => r.path.endsWith('/seabed')), isNotEmpty);
    },
  );
  for (final entry in {
    'planned': 'Start Daily Mission',
    'paused': 'Continue Daily Mission',
    'completed': 'View today’s results',
    'none': 'Today’s reef care is complete.',
    'setup': 'Add learning material',
  }.entries) {
    testWidgets('Home ${entry.key} at 320 px with large text', (t) async {
      await open(t, Fixture()..status = entry.key, home: true, narrow: true);
      expect(find.text(entry.value), findsOneWidget);
      expect(t.takeException(), isNull);
    });
  }
  testWidgets('unknown condition stays neutral', (t) async {
    await open(t, Fixture()..condition = 'future_value');
    expect(find.text('Reef unavailable'), findsOneWidget);
    expect(find.text('New'), findsNothing);
  });

  TestWidgetsFlutterBinding.ensureInitialized();
  if (Platform.isWindows) setUpAll(loadGoldenFonts);
  for (final e in {
    'new': 'New',
    'thriving': 'Thriving',
    'healthy': 'Healthy',
    'needs_care': 'Needs care',
    'dormant': 'Dormant',
  }.entries) {
    testWidgets('seabed ${e.key} is labelled', (t) async {
      final f = Fixture()..condition = e.key;
      await open(t, f);
      expect(find.text(e.value), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp(e.value)), findsWidgets);
      await capture(t, e.key);
    });
    testWidgets('Home ${e.key} uses server counts', (t) async {
      final f = Fixture()..condition = e.key;
      await open(t, f, home: true);
      expect(find.text(e.value), findsOneWidget);
      expect(find.text('2 of 5 completed'), findsOneWidget);
      expect(find.text('Continue Daily Mission'), findsOneWidget);
      if (e.key == 'needs_care') await capture(t, 'home');
    });
  }
  testWidgets('detail and placement retry reuse the operation key', (t) async {
    final f = Fixture();
    await open(t, f);
    await tap(t, 'Healthy');
    expect(find.textContaining('Permanent decorations'), findsOneWidget);
    expect(find.text('Open learning path'), findsOneWidget);
    await capture(t, 'detail');
    await tap(t, 'Close');
    f.failPatch = true;
    await tap(t, 'Place on reef');
    expect(find.textContaining('Could not confirm'), findsOneWidget);
    f.failPatch = false;
    await tap(t, 'Place on reef');
    final writes = f.requests.where((r) => r.method == 'PATCH').toList();
    expect(writes, hasLength(2));
    expect(writes.first.headers['Idempotency-Key'], isNotEmpty);
    expect(
      writes.last.headers['Idempotency-Key'],
      writes.first.headers['Idempotency-Key'],
    );
    expect(find.text('Placed · foreground'), findsOneWidget);
    await tap(t, 'Move');
    expect(find.text('Placed · background'), findsOneWidget);
    await tap(t, 'Return to collection');
    expect(find.text('In your collection'), findsOneWidget);
  });
  testWidgets('chart includes summary, timezone and daily semantics', (
    t,
  ) async {
    final f = Fixture();
    await open(t, f);
    await tap(t, 'Learning statistics');
    expect(find.text('76 XP from 3 missions.'), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('34 XP')), findsWidgets);
    final query = f.requests.last.queryParameters;
    expect(query['timezone'], 'Asia/Colombo');
    expect(query['start'].toString(), '2026-10-22');
    await t.runAsync(
      () => precacheImage(
        const AssetImage('assets/mascot/encouraging.png'),
        t.element(find.byType(ProgressEntryScreen)),
      ),
    );
    await t.pumpAndSettle();
    await capture(t, 'statistics');
  });
  testWidgets('loading, offline, empty, and retry', (t) async {
    final f = Fixture()..gate = Completer<void>();
    await open(t, f, settle: false);
    expect(find.byType(LinearProgressIndicator), findsWidgets);
    f.offline = true;
    f.gate!.complete();
    await t.pumpAndSettle();
    expect(find.textContaining('Progress unavailable'), findsWidgets);
    f.offline = false;
    f.empty = true;
    await tap(t, 'Retry');
    expect(find.text('Your first reef starts here'), findsOneWidget);
  });
  testWidgets('cached reef is labelled on refresh failure', (t) async {
    final f = Fixture();
    await open(t, f);
    final scope = ProviderScope.containerOf(
      t.element(find.byType(ProgressEntryScreen)),
    );
    f.offline = true;
    unawaited(scope.read(seabedProvider(owner).notifier).reload());
    await t.pumpAndSettle();
    expect(find.textContaining('Cached progress'), findsOneWidget);
    expect(find.text('Healthy'), findsOneWidget);
    expect(find.textContaining('Last synced'), findsOneWidget);
  });
  testWidgets('320 px at 200 percent, reduced motion', (t) async {
    final f = Fixture()..condition = 'needs_care';
    await open(t, f, narrow: true);
    await tap(t, 'Needs care');
    expect(find.text('Start review mission'), findsOneWidget);
    await tap(t, 'Close');
    await tap(t, 'Learning statistics');
    expect(find.text('76 XP from 3 missions.'), findsOneWidget);
    expect(t.takeException(), isNull);
  });
  test(
    'invalid session expires and account switch drops stale response',
    () async {
      final f = Fixture()..unauthorized = true;
      await expectLater(f.repository.home(), throwsA(isA<DioException>()));
      expect(f.expired, isTrue);
      f.unauthorized = false;
      final request = f.repository.seabed();
      f.current = const AuthSession(userId: 'different', accessToken: 'other');
      await expectLater(request, throwsStateError);
    },
  );
}

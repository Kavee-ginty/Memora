import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../../configuration/app_configuration.dart';
import '../../auth/application/session_controller.dart';
import '../../auth/domain/app_session_state.dart';
import '../../common/ids.dart';

final missionRepositoryProvider = Provider.autoDispose
    .family<MissionRepository, String>((ref, owner) {
      final config = ref.watch(appConfigurationProvider);
      final dio = Dio(
        BaseOptions(
          baseUrl: config.apiBaseUrl,
          connectTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 15),
        ),
      );
      ref.onDispose(() => dio.close(force: true));
      final client = MemoraApiClient(dio: dio, interceptors: const []);
      return ApiMissionRepository(
        client.getMissionsApi(),
        client.getReportsApi(),
        config,
        () {
          final state = ref.read(sessionControllerProvider);
          return state.bootstrapData?.profileSummary.userId == owner &&
                  state.phase == AppSessionPhase.active
              ? state.session
              : null;
        },
        ref.read(sessionControllerProvider.notifier).refreshForSettings,
        expire: ref
            .read(sessionControllerProvider.notifier)
            .handleExpiredSession,
      );
    });

abstract interface class MissionRepository {
  Future<MissionManifest> getMission(String id);
  Future<MissionManifest> startMission(String id, String key);
  Future<MissionItemResponse> getMissionItem(String id, String item);
  Future<AttemptResult> submitAttempt(
    String id,
    String item,
    SubmitAttemptRequest request,
  );
  Future<AttemptResult> skipMissionItem(String id, String item, String key);
  Future<MissionSummary> pauseMission(String id, String key);
  Future<MissionCompletionResult> completeMission(String id, String key);
  Future<MissionCompletionResult> getMissionResults(String id);
  Future<QuestionReportResponse> createQuestionReport(
    String version,
    String key,
    QuestionReportCreateRequest report,
  );
  Future<TodayMissionResponse> getTodayMission();
}

class ApiMissionRepository implements MissionRepository {
  ApiMissionRepository(
    this.missions,
    this.reports,
    this.config,
    this.session,
    this.refresh, {
    this.expire,
  });
  final Future<void> Function()? expire;
  final MissionsApi missions;
  final ReportsApi reports;
  final AppConfiguration config;
  final AuthSession? Function() session;
  final Future<AuthSession?> Function(AuthSession) refresh;

  Future<T> _send<T extends Object>(
    Future<Response<T>> Function(Map<String, dynamic>) call,
  ) async {
    final current = session();
    if (current == null || !config.isValid) {
      throw StateError('Session unavailable');
    }
    Future<T> send(AuthSession auth) async {
      final response = await call({
        'Authorization': 'Bearer ${auth.accessToken}',
      });
      if (session()?.userId != auth.userId) throw StateError('Session changed');
      if (response.statusCode == 202 || response.data == null) {
        throw StateError('Pending');
      }
      return response.data!;
    }

    try {
      return await send(current);
    } on DioException catch (e) {
      if (e.response?.statusCode != 401) rethrow;
      final next = await refresh(current);
      if (session()?.userId != current.userId) rethrow;
      if (next == null || next.userId != current.userId) {
        await expire?.call();
        rethrow;
      }
      try {
        return await send(next);
      } on DioException catch (retry) {
        if (retry.response?.statusCode == 401 &&
            session()?.userId == current.userId) {
          await expire?.call();
        }
        rethrow;
      }
    }
  }

  @override
  Future<MissionManifest> getMission(String id) => _send(
    (headers) => missions.getMission(
      missionId: id,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<MissionManifest> startMission(String id, String key) => _send(
    (headers) => missions.startMission(
      missionId: id,
      idempotencyKey: key,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<MissionItemResponse> getMissionItem(String id, String item) => _send(
    (headers) => missions.getMissionItem(
      missionId: id,
      itemId: item,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<AttemptResult> submitAttempt(
    String id,
    String item,
    SubmitAttemptRequest request,
  ) => _send(
    (headers) => missions.submitAttempt(
      missionId: id,
      itemId: item,
      submitAttemptRequest: request,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<AttemptResult> skipMissionItem(String id, String item, String key) =>
      _send(
        (headers) => missions.skipMissionItem(
          missionId: id,
          itemId: item,
          idempotencyKey: key,
          xCorrelationID: generateUuid(),
          xClientVersion: config.clientVersion,
          xPlatform: config.platform,
          headers: headers,
        ),
      );

  @override
  Future<MissionSummary> pauseMission(String id, String key) => _send(
    (headers) => missions.pauseMission(
      missionId: id,
      idempotencyKey: key,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<MissionCompletionResult> completeMission(String id, String key) =>
      _send(
        (headers) => missions.completeMission(
          missionId: id,
          idempotencyKey: key,
          xCorrelationID: generateUuid(),
          xClientVersion: config.clientVersion,
          xPlatform: config.platform,
          headers: headers,
        ),
      );

  @override
  Future<MissionCompletionResult> getMissionResults(String id) => _send(
    (headers) => missions.getMissionResults(
      missionId: id,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<QuestionReportResponse> createQuestionReport(
    String version,
    String key,
    QuestionReportCreateRequest report,
  ) => _send(
    (headers) => reports.createQuestionReport(
      questionVersionId: version,
      idempotencyKey: key,
      questionReportCreateRequest: report,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );

  @override
  Future<TodayMissionResponse> getTodayMission() => _send(
    (headers) => missions.getTodayMission(
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
}

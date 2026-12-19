import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../../configuration/app_configuration.dart';
import '../../auth/application/session_controller.dart';
import '../../auth/domain/app_session_state.dart';
import '../../common/ids.dart';

final progressRepositoryProvider = Provider.autoDispose
    .family<ProgressRepository, String>((ref, owner) {
      final config = ref.watch(appConfigurationProvider);
      final dio = Dio(
        BaseOptions(
          baseUrl: config.apiBaseUrl,
          connectTimeout: const Duration(seconds: 12),
          receiveTimeout: const Duration(seconds: 15),
        ),
      );
      var disposed = false;
      ref.onDispose(() {
        disposed = true;
        dio.close(force: true);
      });
      return ProgressRepository(
        MemoraApiClient(dio: dio, interceptors: const []),
        config,
        () {
          if (disposed) return null;
          final state = ref.read(sessionControllerProvider);
          return state.phase == AppSessionPhase.active &&
                  state.bootstrapData?.profileSummary.userId == owner
              ? state.session
              : null;
        },
        ref.read(sessionControllerProvider.notifier).refreshForSettings,
        ref.read(sessionControllerProvider.notifier).handleExpiredSession,
        canPlan: () =>
            !disposed &&
            (ref
                    .read(sessionControllerProvider)
                    .bootstrapData
                    ?.capabilities
                    .canStartMission ??
                false),
      );
    });

class ProgressRepository {
  ProgressRepository(
    this.client,
    this.config,
    this.session,
    this.refresh,
    this.expire, {
    this.canPlan,
  });
  final bool Function()? canPlan;
  final MemoraApiClient client;
  final AppConfiguration config;
  final AuthSession? Function() session;
  final Future<AuthSession?> Function(AuthSession) refresh;
  final Future<void> Function() expire;

  Future<T> _request<T extends Object>(
    Future<Response<T>> Function(Map<String, dynamic>) call,
  ) async {
    final initial = session();
    if (initial == null || !config.isValid) {
      throw StateError('Sign in required');
    }
    var auth = initial;
    for (var attempt = 0; ; attempt++) {
      try {
        final response = await call({
          'Authorization': 'Bearer ${auth.accessToken}',
        });
        if (session()?.userId != initial.userId || response.data == null) {
          throw StateError('Progress unavailable');
        }
        return response.data!;
      } on DioException catch (e) {
        if (e.response?.statusCode != 401 ||
            session()?.userId != initial.userId) {
          rethrow;
        }
        final updated = attempt == 0 ? await refresh(initial) : null;
        if (session()?.userId != initial.userId) rethrow;
        if (updated == null || updated.userId != initial.userId) {
          await expire();
          rethrow;
        }
        auth = updated;
      }
    }
  }

  Future<HomeResponse> home() async {
    final result = await _readHome();
    // The planner runs on the first request for today's mission. Never
    // fabricate a duration or use the number due as the mission size.
    if (canPlan?.call() == true &&
        result.mission == null &&
        result.state == HomeResponseStateEnum.caredFor &&
        (result.reef?.dueMemoryCount ?? 0) > 0) {
      final plan = await _request(
        (headers) => client.getMissionsApi().getTodayMission(
          xCorrelationID: generateUuid(),
          xClientVersion: config.clientVersion,
          xPlatform: config.platform,
          headers: headers,
        ),
      );
      if (plan.mission != null) return _readHome();
    }
    return result;
  }

  Future<HomeResponse> _readHome() => _request(
    (headers) => client.getHomeApi().getHome(
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
  Future<SeabedResponse> seabed() => _request(
    (headers) => client.getProgressApi().getSeabed(
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
  Future<ReefDetail> reef(String id) async {
    final detail = await _request(
      (headers) => client.getProgressApi().getReef(
        subjectId: id,
        xCorrelationID: generateUuid(),
        xClientVersion: config.clientVersion,
        xPlatform: config.platform,
        headers: headers,
      ),
    );
    if (detail.subjectId != id) throw StateError('Reef unavailable');
    return detail;
  }

  Future<ProgressStatisticsResponse> week(Date end, String zone) => _request(
    (headers) => client.getProgressApi().getProgressStatistics(
      start: end
          .toDateTime(utc: true)
          .subtract(const Duration(days: 6))
          .toDate(),
      end: end,
      timezone: zone,
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
  Future<RewardInventoryResponse> rewards() => _request(
    (headers) => client.getRewardsApi().listRewards(
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
  Future<RewardGrant> place(
    RewardGrant grant,
    String? subject,
    String? slot,
    String key,
  ) => _request(
    (headers) => client.getRewardsApi().updateRewardPlacement(
      rewardGrantId: grant.grantId,
      idempotencyKey: key,
      rewardPlacementRequest: RewardPlacementRequest(
        (b) => b
          ..version = grant.version
          ..subjectId = Optional<String?>.present(subject)
          ..placementSlot = Optional<String?>.present(slot),
      ),
      xCorrelationID: generateUuid(),
      xClientVersion: config.clientVersion,
      xPlatform: config.platform,
      headers: headers,
    ),
  );
}

import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../../routing/route_guard.dart' show isCanonicalUuid;
import '../../auth/application/session_controller.dart';
import '../../auth/data/secure_auth_storage.dart';
import '../../common/ids.dart';
import '../data/mission_cache.dart';
import '../data/mission_repository.dart';

typedef MissionAccess = ({
  String id,
  String subject,
  String owner,
  String account,
});
final missionProvider = StateNotifierProvider.autoDispose
    .family<MissionController, MissionState, MissionAccess>((ref, access) {
      return MissionController(
        access,
        ref.watch(missionRepositoryProvider(access.owner)),
        ref.watch(appLocalStorageProvider),
      );
    });

class MissionState {
  const MissionState({
    this.manifest,
    this.item,
    this.feedback,
    this.results,
    this.busy = false,
    this.pending = false,
    this.offline = false,
    this.finishing = false,
    this.message,
    this.paused = false,
    this.answer,
    this.reported = false,
  });
  bool get ended =>
      manifest?.mission.status == MissionSummaryStatusEnum.expired ||
      manifest?.mission.status == MissionSummaryStatusEnum.abandoned;
  final MissionManifest? manifest;
  final MissionItemResponse? item;
  final AttemptResult? feedback;
  final MissionCompletionResult? results;
  final bool busy, offline, pending, finishing, paused, reported;
  final String? message;
  final Map<String, dynamic>? answer;

  MissionState withStatus({
    bool busy = false,
    bool? pending,
    String? message,
    bool? reported,
    Map<String, dynamic>? answer,
  }) => MissionState(
    manifest: manifest,
    item: item,
    feedback: feedback,
    results: results,
    busy: busy,
    pending: pending ?? this.pending,
    offline: offline,
    finishing: finishing,
    message: message,
    answer: answer ?? this.answer,
    reported: reported ?? this.reported,
  );
}

class _PreviousMissionEnded implements Exception {}

class MissionController extends StateNotifier<MissionState> {
  MissionController(this.access, this.api, this.storage)
    : super(const MissionState());
  final MissionAccess access;
  final MissionRepository api;
  final AppLocalStorage storage;
  late final _cache = MissionCache(storage, access.account, access.owner);
  String get id => access.id;

  Map<String, dynamic> _decode(String raw, {bool currentOnly = true}) {
    final record = jsonDecode(raw);
    if (record is! Map<String, dynamic>) {
      throw const FormatException('Invalid pending answer');
    }
    // T14 stored unversioned answers with offline_submission always false.
    if ((record.containsKey('schema') &&
            (record['schema'] != 1 || record['offline'] is! bool)) ||
        (!record.containsKey('schema') && record.containsKey('offline')) ||
        record['owner'] != access.owner ||
        record['mission'] is! String ||
        (currentOnly && record['mission'] != id) ||
        record['operation'] is! String ||
        record['item'] is! String ||
        record['version'] is! String ||
        record['time'] is! String ||
        !record.containsKey('response') ||
        (record['response'] != null &&
            record['response'] is! Map<String, dynamic>)) {
      throw const FormatException('Incompatible pending answer');
    }
    return record;
  }

  bool _disconnected(Object error) =>
      error is DioException &&
      {
        DioExceptionType.connectionError,
        DioExceptionType.connectionTimeout,
        DioExceptionType.receiveTimeout,
        DioExceptionType.sendTimeout,
      }.contains(error.type);

  Future<void> _restoreOffline(DioException error) async {
    if (!_disconnected(error)) throw error;
    final cached = await _cache.read(id, access.subject);
    if (cached == null || !mounted) throw error;
    final raw = await storage.readPendingMission(access.account);
    if (!mounted) return;
    final record = raw == null ? null : _decode(raw);
    if (record != null &&
        (record['item'] != cached.item.id ||
            record['version'] != cached.item.question.questionVersionId)) {
      throw const FormatException('Pending answer changed');
    }
    _retryPending = record;
    _resumeRetry = record != null;
    state = MissionState(
      manifest: cached.manifest,
      item: cached.item,
      offline: true,
      pending: record != null,
      answer: record?['response'] as Map<String, dynamic>?,
      message: record == null
          ? null
          : 'Answer pending sync. Reconnect to retry.',
    );
  }

  Future<void> _acknowledge(String raw) async {
    await _cache.clear();
    await storage.replacePendingMission(access.account, raw, null);
    _retryPending = null;
  }

  Future<void> Function()? _retry;
  Future<void> retry() async {
    await _retry?.call();
  }

  Future<void> _run(Future<void> Function() work) async {
    if (!mounted || state.busy) return;
    _retry = () => _run(work);
    state = state.withStatus(busy: true);
    try {
      await work();
      if (mounted) _retry = null;
    } catch (error) {
      if (!mounted) return;
      _resumeRetry = state.pending && _disconnected(error);
      if (error is _PreviousMissionEnded) {
        state = const MissionState(
          message: 'The previous mission ended before we could confirm your pending answer. Retry to open this mission.',
        );
        return;
      }
      if (error is FormatException) {
        state = const MissionState(
          message:
              'Saved answer unavailable. Reconnect to refresh your mission.',
        );
        return;
      }
      final status = error is DioException ? error.response?.statusCode : null;
      if (status == 409 || status == 404 || status == 403 || status == 422) {
        _retry = () => load(resume: true);
        state = state.withStatus(
          pending: false,
          message: status == 422
              ? 'Check your response and try again.'
              : 'Mission changed or unavailable. Refresh to continue.',
        );
        if (status == 422 &&
            _retryPending != null &&
            error is DioException &&
            error.requestOptions.method == 'POST') {
          final rejected = jsonEncode(_retryPending);
          _retryPending = null;
          _retry = () async {
            if (mounted) state = state.withStatus();
          };
          await storage
              .replacePendingMission(access.account, rejected, null)
              .catchError((Object _) {});
        }
      } else {
        state = state.withStatus(
          message: state.pending
              ? 'Answer pending sync. Reconnect to retry.'
              : 'Could not connect. Check your connection and try again.',
        );
      }
    }
  }

  void _validate(MissionManifest m) {
    if (m.mission.id != id || m.mission.subjectId != access.subject) {
      throw StateError('Mission unavailable');
    }
  }

  Future<void> load({
    bool resume = false,
    String? feedbackId,
    bool reconcile = false,
  }) => _run(() async {
    final MissionManifest m;
    try {
      m = await api.getMission(id);
    } on DioException catch (error) {
      await _restoreOffline(error);
      return;
    }
    _validate(m);
    if (!mounted) return;
    final status = m.mission.status;
    if (!{
      MissionSummaryStatusEnum.planned,
      MissionSummaryStatusEnum.started,
      MissionSummaryStatusEnum.paused,
      MissionSummaryStatusEnum.completed,
      MissionSummaryStatusEnum.expired,
      MissionSummaryStatusEnum.abandoned,
    }.contains(status)) {
      throw StateError('Unknown mission state');
    }
    if (status == MissionSummaryStatusEnum.completed) {
      await _cache.clear();
      if (mounted) await _results();
      return;
    }
    final saved = await storage.readPendingMission(access.account);
    if (!mounted) return;
    var record = saved == null ? null : _decode(saved, currentOnly: false);
    if (status == MissionSummaryStatusEnum.expired ||
        status == MissionSummaryStatusEnum.abandoned) {
      final pending = saved != null && record?['mission'] == id;
      if (pending) {
        await _acknowledge(saved);
      } else if (saved == null) {
        await _cache.clear();
      }
      if (!mounted) return;
      state = MissionState(
        manifest: m,
        message: pending
            ? 'This mission ended before we could confirm your pending answer. Return Home for today’s mission.'
            : 'This mission has ended. Return Home for today’s mission.',
      );
      return;
    }
    // The pending slot is account-wide. Never replay another mission's
    // answer here, or release it based on the device clock alone.
    if (saved != null && record != null) {
      final previousId = record['mission'] as String;
      if (previousId != id) {
        if (!isCanonicalUuid(previousId)) {
          throw const FormatException('Invalid pending mission');
        }
        final previous = (await api.getMission(previousId)).mission;
        if (!mounted) return;
        if (previous.id != previousId ||
            !{
              MissionSummaryStatusEnum.expired,
              MissionSummaryStatusEnum.abandoned,
              MissionSummaryStatusEnum.completed,
            }.contains(previous.status)) {
          throw const FormatException('Unresolved pending mission');
        }
        await _acknowledge(saved);
        if (!mounted) return;
        if (previous.status != MissionSummaryStatusEnum.completed) {
          throw _PreviousMissionEnded();
        }
        record = null;
      }
    }
    if (status != MissionSummaryStatusEnum.started) {
      await _cache.clear();
      if (!mounted) return;
    }
    if (saved != null && record != null) {
      final item = await _item(record['item'] as String);
      if (!mounted) return;
      if (item.question.questionVersionId != record['version']) {
        throw const FormatException('Question changed');
      }
      if (item.result != null) {
        await _acknowledge(saved);
        if (mounted) {
          state = MissionState(
            manifest: m,
            item: item,
            feedback: item.result,
            answer: record['response'] as Map<String, dynamic>?,
          );
        }
        return;
      }
      if (m.mission.currentItemId == item.id &&
          status == MissionSummaryStatusEnum.started) {
        await _cache.save(m, item);
        if (!mounted) return;
        _resumeRetry = true;
        state = MissionState(
          manifest: m,
          item: item,
          answer: record['response'] as Map<String, dynamic>?,
          pending: true,
          message: 'Answer pending sync. Reconnect to retry.',
        );
        _retryPending = record;
        if (reconcile) {
          state = state.withStatus(busy: true);
          await _deliver(record);
        }
        return;
      }
      throw const FormatException('Mission changed');
    }
    if (feedbackId != null &&
        m.items.any(
          (i) =>
              i.id == feedbackId &&
              (i.status.name == 'answered' || i.status.name == 'skipped'),
        )) {
      final item = await _item(feedbackId);
      if (item.result != null) {
        if (mounted) {
          state = MissionState(manifest: m, item: item, feedback: item.result);
        }
        return;
      }
    }
    if (resume && status == MissionSummaryStatusEnum.started) {
      await _current(m);
      return;
    }
    state = MissionState(manifest: m);
  });

  Future<MissionItemResponse> _item(String itemId) async {
    final item = await api.getMissionItem(id, itemId);
    if (item.missionId != id || item.id != itemId) {
      throw StateError('Item unavailable');
    }
    return item;
  }

  Future<void> start() {
    final key = generateUuid();
    return _run(() async {
      final m = await api.startMission(id, key);
      _validate(m);
      if (m.mission.status != MissionSummaryStatusEnum.started) {
        throw StateError('Mission was not started');
      }
      if (mounted) await _current(m);
    });
  }

  Future<void> _current(MissionManifest m) async {
    final pointer = m.mission.currentItemId;
    if (pointer == null) {
      if (m.mission.completedItemCount == 0) {
        throw StateError('No current question');
      }
      await _finish();
      return;
    }
    final item = await _item(pointer);
    if (!mounted) return;
    await _cache.save(m, item);
    if (mounted) {
      state = MissionState(manifest: m, item: item, feedback: item.result);
    }
  }

  Map<String, dynamic>? _retryPending;
  Future<void> submit(Map<String, dynamic>? response) async {
    if (state.busy ||
        state.pending ||
        state.feedback != null ||
        state.item == null) {
      return;
    }
    final item = state.item!;
    final record = <String, dynamic>{
      'schema': 1,
      'offline': state.offline,
      'mission': id,
      'owner': access.owner,
      'item': item.id,
      'version': item.question.questionVersionId,
      'operation': generateUuid(),
      'time': DateTime.now().toUtc().toIso8601String(),
      'response': response,
    };
    _retryPending = record;
    state = state.withStatus(pending: true, answer: response);
    await _send(record);
  }

  // Only retry transport failures on foregrounding. Authorization, validation
  // and rate-limit responses each require their own recovery.
  bool _resumeRetry = false;
  bool get canReconnect => _resumeRetry;
  Future<void> reconnect() async {
    if (!mounted || state.busy || !state.pending || !_resumeRetry) return;
    _resumeRetry = false;
    await load(resume: true, reconcile: true);
  }

  Future<void> retryAnswer() async {
    if (state.pending && _retryPending != null) await _send(_retryPending!);
  }

  Future<void> _send(Map<String, dynamic> record) =>
      _run(() => _deliver(record));

  Future<void> _deliver(Map<String, dynamic> record) async {
    final current = state;
    final key = record['operation'] as String;
    final itemId = record['item'] as String;
    final encoded = jsonEncode(record);
    await storage.replacePendingMission(access.account, null, encoded);
    if (!mounted) return;
    final response = record['response'];
    final result = response == null
        ? await api.skipMissionItem(id, itemId, key)
        : await api.submitAttempt(
            id,
            itemId,
            standardSerializers.deserializeWith(
              SubmitAttemptRequest.serializer,
              {
                'client_operation_id': key,
                'question_version_id': record['version'],
                'answered_at': record['time'],
                'response': response,
                'offline_submission': record['offline'] ?? false,
              },
            )!,
          );
    if (!mounted) return;
    await _acknowledge(encoded);
    if (!mounted) return;
    state = MissionState(
      manifest: current.manifest,
      item: current.item,
      feedback: result,
      answer: current.answer,
      reported: current.reported,
    );
  }

  Future<void> next() {
    if (state.feedback == null || state.busy) return Future.value();
    if (state.feedback!.canComplete) return _run(_finish);
    return load(resume: true);
  }

  // Completion is a single logical operation per mission. Its UUID remains
  // stable after process death and the server scopes it by owner and endpoint.
  Future<void> _finish() async {
    if (!mounted) return;
    state = MissionState(manifest: state.manifest, busy: true, finishing: true);
    final result = await api.completeMission(id, id);
    _showResults(result);
  }

  Future<void> _results() async {
    final result = await api.getMissionResults(id);
    if (!mounted || result.missionId != id) {
      throw StateError('Results unavailable');
    }
    final raw = await storage.readPendingMission(access.account);
    if (raw != null && mounted) {
      final record = jsonDecode(raw);
      if (record is Map &&
          record['mission'] == id &&
          record['owner'] == access.owner) {
        await _acknowledge(raw);
      }
    }
    _showResults(result);
  }

  void _showResults(MissionCompletionResult result) {
    if (!mounted) return;
    if (result.missionId != id) throw StateError('Results unavailable');
    state = MissionState(results: result);
  }

  Future<void> pause() {
    final key = generateUuid();
    return _run(() async {
      final m = await api.pauseMission(id, key);
      if (m.id != id || m.status != MissionSummaryStatusEnum.paused) {
        throw StateError('Not paused');
      }
      if (mounted) await _cache.clear();
      if (mounted) state = const MissionState(paused: true);
    });
  }

  Future<void> report(QuestionReportCreateRequestReportTypeEnum type) {
    final current = state;
    if (current.item == null || current.reported || current.pending) {
      return Future.value();
    }
    final key = generateUuid();
    final attempt = current.feedback?.attemptId;
    final request = QuestionReportCreateRequest((b) {
      b.reportType = type;
      if (attempt != null) b.attemptId = Optional.present(attempt);
    });
    return _run(() async {
      final version = current.item!.question.questionVersionId;
      final result = await api.createQuestionReport(version, key, request);
      if (result.questionVersionId != version) {
        throw StateError('Report unavailable');
      }
      if (mounted) state = current.withStatus(reported: true);
    });
  }
}

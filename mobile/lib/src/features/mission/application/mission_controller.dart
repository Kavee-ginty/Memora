import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../auth/application/session_controller.dart';
import '../../auth/data/secure_auth_storage.dart';
import '../../common/ids.dart';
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
  final bool busy, pending, finishing, paused, reported;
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
    finishing: finishing,
    message: message,
    answer: answer ?? this.answer,
    reported: reported ?? this.reported,
  );
}

class MissionController extends StateNotifier<MissionState> {
  MissionController(this.access, this.api, this.storage)
    : super(const MissionState());
  final MissionAccess access;
  final MissionRepository api;
  final AppLocalStorage storage;
  String get id => access.id;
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
      final status = error is DioException ? error.response?.statusCode : null;
      if (status == 409 || status == 404 || status == 403 || status == 422) {
        _retry = () => load(resume: true);
        state = state.withStatus(
          pending: false,
          message: status == 422
              ? 'Check your response and try again.'
              : 'Mission changed or unavailable. Refresh to continue.',
        );
        if (status == 422 && _retryPending != null) {
          _retryPending = null;
          _retry = () async {
            if (mounted) state = state.withStatus();
          };
          await storage
              .savePendingMission(access.account, null)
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

  Future<void> load({bool resume = false, String? feedbackId}) =>
      _run(() async {
        final m = await api.getMission(id);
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
          await _results();
          return;
        }
        if (status == MissionSummaryStatusEnum.expired ||
            status == MissionSummaryStatusEnum.abandoned) {
          state = MissionState(
            manifest: m,
            message: 'This mission has ended. Return Home for today’s mission.',
          );
          return;
        }
        final saved = await storage.readPendingMission(access.account);
        if (!mounted) return;
        if (saved != null) {
          final record = jsonDecode(saved) as Map<String, dynamic>;
          if (record['mission'] == id && record['owner'] == access.owner) {
            final item = await _item(record['item'] as String);
            if (!mounted) return;
            if (item.result != null) {
              await storage.savePendingMission(access.account, null);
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
                item.question.questionVersionId == record['version']) {
              state = MissionState(
                manifest: m,
                item: item,
                answer: record['response'] as Map<String, dynamic>?,
                pending: true,
                message: 'Answer pending sync. Reconnect to retry.',
              );
              _retryPending = record;
              return;
            }
          }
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
              state = MissionState(
                manifest: m,
                item: item,
                feedback: item.result,
              );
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

  Future<void> retryAnswer() async {
    if (state.pending && _retryPending != null) await _send(_retryPending!);
  }

  Future<void> _send(Map<String, dynamic> record) => _run(() async {
    final current = state;
    final key = record['operation'] as String;
    final itemId = record['item'] as String;
    await storage.savePendingMission(access.account, jsonEncode(record));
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
                'offline_submission': false,
              },
            )!,
          );
    if (!mounted) return;
    await storage.savePendingMission(access.account, null);
    if (!mounted) return;
    _retryPending = null;
    state = MissionState(
      manifest: current.manifest,
      item: current.item,
      feedback: result,
      answer: current.answer,
      reported: current.reported,
    );
  });

  Future<void> next() {
    if (state.feedback == null || state.busy) return Future.value();
    if (state.feedback!.canComplete) return _run(_finish);
    return load(resume: true);
  }

  String? _completionKey;
  Future<void> _finish() async {
    if (!mounted) return;
    state = MissionState(manifest: state.manifest, busy: true, finishing: true);
    final result = await api.completeMission(
      id,
      _completionKey ??= generateUuid(),
    );
    _showResults(result);
  }

  Future<void> _results() async =>
      _showResults(await api.getMissionResults(id));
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

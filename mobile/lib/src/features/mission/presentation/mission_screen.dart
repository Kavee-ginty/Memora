import 'dart:async';
import 'dart:typed_data';

import 'package:dio/dio.dart'
    show Dio, Options, ResponseType, CancelToken, ResponseBody;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../../design_system/components/button.dart';
import '../../../design_system/components/mora.dart';
import '../../../design_system/tokens/colors.dart';
import '../../../design_system/tokens/radii.dart';
import '../../../design_system/tokens/typography.dart';
import '../../../routing/app_routes.dart';
import '../../auth/application/session_controller.dart';
import '../../auth/domain/bootstrap_state.dart';
import '../../profile/application/profile_controller.dart';
import '../../progress/application/progress_controller.dart';
import '../application/mission_controller.dart';
import '../data/mission_repository.dart';

part 'mission_question.dart';
part 'mission_image.dart';

class TodayMissionButton extends ConsumerStatefulWidget {
  const TodayMissionButton({
    super.key,
    this.label = 'Today’s mission',
    this.subjectId,
    this.closeSheet = false,
  });
  final String label;
  final String? subjectId;
  final bool closeSheet;
  @override
  ConsumerState<TodayMissionButton> createState() => _TodayState();
}

class _TodayState extends ConsumerState<TodayMissionButton> {
  String? message;
  bool busy = false;
  @override
  Widget build(BuildContext context) {
    final owner = ref
        .watch(sessionControllerProvider)
        .bootstrapData
        ?.profileSummary
        .userId;
    if (owner == null) return const SizedBox.shrink();
    final api = ref.watch(missionRepositoryProvider(owner));
    return Column(
      children: [
        MemoraButton(
          label: widget.label,
          isLoading: busy,
          onPressed: busy
              ? null
              : () async {
                  setState(() {
                    busy = true;
                    message = null;
                  });
                  try {
                    final response = await api.getTodayMission();
                    if (!mounted || !context.mounted) return;
                    final data = ref
                        .read(sessionControllerProvider)
                        .bootstrapData;
                    if (data?.profileSummary.userId != owner) return;
                    final m = response.mission;
                    if (m == null &&
                        response.state == TodayMissionResponseStateEnum.noDue) {
                      message = 'No memories due today.';
                      return;
                    }
                    if (m == null ||
                        (widget.subjectId != null &&
                            m.subjectId != widget.subjectId) ||
                        !data!.subjects.any((s) => s.id == m.subjectId)) {
                      throw StateError('Unavailable');
                    }
                    ref
                        .read(sessionControllerProvider.notifier)
                        .setTodayMission(
                          owner,
                          ActiveMissionSummaryDomain(
                            id: m.id,
                            subjectId: m.subjectId,
                            missionDate: m.missionDate.toString(),
                            status: m.status.name,
                          ),
                        );
                    final router = GoRouter.of(context);
                    if (widget.closeSheet) Navigator.pop(context);
                    router.go(
                      m.status == MissionSummaryStatusEnum.completed
                          ? '/missions/${m.id}/results'
                          : AppRoutes.missionPreviewPath(m.id),
                    );
                  } catch (_) {
                    message = 'Mission unavailable. Check your connection and try again.';
                  } finally {
                    if (mounted) setState(() => busy = false);
                  }
                },
        ),
        if (message != null) Semantics(liveRegion: true, child: Text(message!)),
      ],
    );
  }
}

class MissionScreen extends ConsumerWidget {
  const MissionScreen({super.key, required this.path, this.itemId});
  final String path;
  final String? itemId;
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionControllerProvider);
    final data = session.bootstrapData;
    final m = data?.activeMission;
    if (m == null ||
        !data!.subjects.any((s) => s.id == m.subjectId) ||
        session.session == null ||
        !path.startsWith('/missions/${m.id}/')) {
      return const SizedBox.shrink();
    }
    final access = (
      id: m.id,
      subject: m.subjectId,
      account: session.session!.userId,
      owner: data.profileSummary.userId,
    );
    return _Flow(
      key: ValueKey(access),
      access: access,
      path: path,
      itemId: itemId,
      subject: data.subjects.firstWhere((s) => s.id == m.subjectId).name,
    );
  }
}

class _Flow extends ConsumerStatefulWidget {
  const _Flow({
    super.key,
    required this.access,
    required this.subject,
    required this.path,
    this.itemId,
  });
  final MissionAccess access;
  final String subject, path;
  final String? itemId;
  @override
  ConsumerState<_Flow> createState() => _FlowState();
}

class _FlowState extends ConsumerState<_Flow> with WidgetsBindingObserver {
  Timer? _recovery;
  String? _retryItem;
  int _attempts = 0;

  void _scheduleRecovery(MissionState state) {
    _recovery?.cancel();
    if (!state.pending || state.busy || !controller.canReconnect) return;
    if (_retryItem != state.item?.id) {
      _attempts = 0;
      _retryItem = state.item?.id;
    }
    if (_attempts >= 3) return;
    _recovery = Timer(Duration(seconds: 3 << _attempts), () {
      if (!mounted ||
          WidgetsBinding.instance.lifecycleState != AppLifecycleState.resumed) {
        return;
      }
      _attempts++;
      unawaited(controller.reconnect());
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed &&
        mounted &&
        ref.read(missionProvider(widget.access)).pending) {
      unawaited(controller.reconnect());
    }
  }

  @override
  void dispose() {
    _recovery?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  bool get explaining => widget.path.endsWith('/explanation');
  String get base => '/missions/${widget.access.id}';
  MissionController get controller =>
      ref.read(missionProvider(widget.access).notifier);
  void home() {
    if (ref.read(missionProvider(widget.access)).ended) {
      ref
          .read(sessionControllerProvider.notifier)
          .clearEndedMission(widget.access.owner, widget.access.id);
    }
    context.go(AppRoutes.home);
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        controller.load(
          resume:
              widget.itemId != null ||
              GoRouterState.of(context).uri.queryParameters['resume'] == '1',
          feedbackId: explaining || widget.path.endsWith('/feedback')
              ? widget.itemId
              : null,
        );
      }
    });
  }

  void _navigate(MissionState s) {
    if (s.busy ||
        (s.message != null && !s.pending) ||
        s.manifest == null && s.results == null && !s.paused) {
      return;
    }
    final status = s.paused
        ? 'paused'
        : s.results != null
        ? 'completed'
        : s.manifest?.mission.status.name;
    final mission = ref
        .read(sessionControllerProvider)
        .bootstrapData
        ?.activeMission;
    if (mission != null &&
        mission.id == widget.access.id &&
        status != null &&
        mission.status != status) {
      ref
          .read(sessionControllerProvider.notifier)
          .setTodayMission(
            widget.access.owner,
            ActiveMissionSummaryDomain(
              id: mission.id,
              subjectId: mission.subjectId,
              missionDate: mission.missionDate,
              status: status,
            ),
          );
    }
    if (s.paused || s.results != null) {
      final owner = widget.access.owner;
      ref.invalidate(homeReadProvider(owner));
      if (s.results != null) {
        ref.invalidate(seabedProvider(owner));
        ref.invalidate(rewardsProvider(owner));
        ref.invalidate(weekProvider);
      }
    }
    if (s.paused) {
      home();
      return;
    }
    var target = '$base/preview';
    if (s.results != null) {
      target = '$base/results';
    } else if (s.item != null) {
      target = '$base/item/${s.item!.id}';
      if (s.feedback != null) {
        target +=
            explaining &&
                widget.itemId == s.item!.id &&
                s.feedback!.explanation != null
            ? '/explanation'
            : '/feedback';
      }
    }
    if (widget.path != target) context.go(target);
  }

  Future<void> _exit(MissionState state) async {
    if (explaining && state.feedback != null) {
      context.go('$base/item/${state.item!.id}/feedback');
      return;
    }
    if (state.busy && state.pending) return;
    if (state.offline ||
        state.item == null ||
        state.pending ||
        state.feedback != null) {
      home();
      return;
    }
    if (state.busy) return;
    final pause = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Pause mission?'),
        content: const Text(
          'You can resume this question later. An unsubmitted response will be discarded.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Keep going'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Pause mission'),
          ),
        ],
      ),
    );
    if (mounted && pause == true) await controller.pause();
  }

  @override
  Widget build(BuildContext context) {
    final provider = missionProvider(widget.access);
    final s = ref.watch(provider);
    ref.listen(provider, (_, next) {
      _scheduleRecovery(next);
      _navigate(next);
    });
    final item = s.item;
    final result = s.results;
    final manifest = s.manifest;
    final feedback = s.feedback;
    final isExplanation = explaining && feedback?.explanation != null;
    final timer = ref.watch(
      profileControllerProvider.select((p) => p.applied?.timerVisible ?? false),
    );
    Widget content;
    if (result != null) {
      content = _Results(result, () => controller.load(), home);
    } else if (s.finishing) {
      content = const _Heading('Finalizing your mission');
    } else if (item != null && isExplanation) {
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _Heading(item.question.prompt),
          const SizedBox(height: 20),
          _Panel(
            children: [
              const Text(
                'Answer explanation',
                style: MemoraTypography.cardTitle,
              ),
              if (feedback!.expectedAnswer.orElse(null)
                  case final String expected)
                Text(
                  'Correct answer · $expected',
                  style: MemoraTypography.sectionTitle,
                ),
              Text(feedback.explanation!),
              Text(item.question.trustLabel),
            ],
          ),
          const SizedBox(height: 24),
          MemoraButton(label: 'Continue mission', onPressed: () => _exit(s)),
        ],
      );
    } else if (item != null) {
      content = _Question(
        key: ValueKey(item.id),
        state: s,
        controller: controller,
        showTimer: timer,
        explain: () => context.go('$base/item/${item.id}/explanation'),
      );
    } else if (manifest != null && !s.paused) {
      final m = manifest.mission;
      final ready = m.status == MissionSummaryStatusEnum.planned;
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const _Heading('Mission preview'),
          const MoraPlacement(state: MoraState.guide, size: 116),
          _Panel(
            children: [
              Text(widget.subject, style: MemoraTypography.sectionTitle),
              Text(
                manifest.items
                    .map((i) => i.missionType.name)
                    .toSet()
                    .map(_title)
                    .join(' · '),
                style: MemoraTypography.bodyStrong,
              ),
              Text(
                '${m.plannedItemCount} ${m.plannedItemCount == 1 ? 'question' : 'questions'} · about ${m.estimatedMinutes} min',
              ),
              Text(m.dueReason),
              if (m.completedItemCount > 0)
                Text('${m.completedItemCount} answered or skipped'),
              const Text(
                'Connect to start and check answers. If you lose connection, your submitted answer waits to sync.',
              ),
            ],
          ),
          const SizedBox(height: 24),
          if (s.message == null)
            MemoraButton(
              label: ready ? 'Start mission' : 'Resume mission',
              isLoading: s.busy,
              onPressed: s.busy ? null : controller.start,
            ),
        ],
      );
    } else {
      content = Column(
        children: [
          const _Heading('Mission preview'),
          if (s.message == null)
            const LinearProgressIndicator(semanticsLabel: 'Loading mission'),
        ],
      );
    }
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _exit(s);
      },
      child: Scaffold(
        backgroundColor: MemoraColors.surfaceCanvas,
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 620),
              child: Column(
                children: [
                  Row(
                    children: [
                      IconButton(
                        tooltip: isExplanation
                            ? 'Back to feedback'
                            : item != null &&
                                  feedback == null &&
                                  !s.pending &&
                                  !s.offline
                            ? 'Pause mission'
                            : 'Back to Home',
                        onPressed: () => _exit(s),
                        icon: Icon(
                          item != null &&
                                  !isExplanation &&
                                  feedback == null &&
                                  !s.offline &&
                                  !s.pending
                              ? Icons.pause_circle_outline
                              : Icons.arrow_back,
                        ),
                      ),
                      const Expanded(
                        child: Text(
                          'Daily Mission',
                          style: MemoraTypography.cardTitle,
                        ),
                      ),
                      if (item != null &&
                          !isExplanation &&
                          !s.pending &&
                          !s.offline)
                        IconButton(
                          tooltip: 'Report question',
                          onPressed: s.busy || s.reported
                              ? null
                              : () => _report(context, controller, feedback),
                          icon: const Icon(Icons.flag_outlined),
                        ),
                    ],
                  ),
                  if (s.offline && !s.pending)
                    Semantics(
                      liveRegion: true,
                      child: const Text(
                        'Offline · Saved question. Results will sync when you reconnect.',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  if (s.reported)
                    Semantics(
                      liveRegion: true,
                      child: const Text('Question reported. Thank you.'),
                    ),
                  if (s.message != null) ...[
                    Flexible(
                      flex: 1,
                      child: SingleChildScrollView(
                        child: Column(
                          children: [
                            Semantics(
                              liveRegion: true,
                              child: Text(
                                s.message!,
                                textAlign: TextAlign.center,
                              ),
                            ),
                            if (!s.ended)
                              TextButton(
                                onPressed: s.busy
                                    ? null
                                    : s.pending
                                    ? controller.retryAnswer
                                    : controller.retry,
                                child: const Text('Retry'),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ],
                  Expanded(
                    flex: 3,
                    child: item != null && !isExplanation
                        ? content
                        : SingleChildScrollView(
                            padding: const EdgeInsets.all(20),
                            child: content,
                          ),
                  ),
                  if (s.finishing ||
                      (s.message != null && (s.item == null || s.pending)))
                    TextButton(
                      onPressed: home,
                      child: const Text('Back to Home'),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

String _title(String text) =>
    text[0].toUpperCase() + text.substring(1).replaceAll('_', ' ');

class _Heading extends StatelessWidget {
  const _Heading(this.text);
  final String text;
  @override
  Widget build(BuildContext context) => Semantics(
    header: true,
    child: Text(text, style: MemoraTypography.question),
  );
}

class _Panel extends StatelessWidget {
  const _Panel({required this.children});
  final List<Widget> children;
  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(20),
    decoration: const BoxDecoration(
      color: MemoraColors.surfaceOcean,
      borderRadius: MemoraRadii.primaryCard,
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 14,
      children: children,
    ),
  );
}

class _Results extends StatelessWidget {
  const _Results(this.result, this.refresh, this.home);
  final MissionCompletionResult result;
  final VoidCallback refresh, home;
  @override
  Widget build(BuildContext context) {
    final before = result.reefBefore.orElse(null);
    final after = result.reefAfter.orElse(null);
    final xp = result.xpDelta.orElse(null);
    final streak = result.streak.orElse(null);
    final change = before == null || after == null
        ? null
        : ((after.healthScore - before.healthScore) * 100).round();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _Heading('Mission complete'),
        const MoraPlacement(state: MoraState.celebrate, size: 108),
        const Text(
          'You showed up for your memories today.',
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 20),
        _Panel(
          children: [
            Text(
              '${result.protectedCount} ${result.protectedCount == 1 ? 'memory' : 'memories'} protected',
              style: MemoraTypography.sectionTitle,
            ),
            Text(
              '${result.repairedCount} ${result.repairedCount == 1 ? 'memory' : 'memories'} repaired',
            ),
            Text('${result.skippedCount} skipped'),
            if (xp != null)
              Text('+$xp XP', style: MemoraTypography.sectionTitle),
            if (streak != null)
              Text(
                'Streak secured · ${streak.currentDays} ${streak.currentDays == 1 ? 'day' : 'days'}',
              ),
            if (change != null) ...[
              Text(
                change == 0
                    ? 'Your reef is steady'
                    : 'Reef growth ${change > 0 ? '+' : ''}$change%',
              ),
              Text(
                '${_title(before!.condition.name)} ${(before.healthScore * 100).round()}% → ${_title(after!.condition.name)} ${(after.healthScore * 100).round()}%',
              ),
            ],
            for (final grant in result.rewardGrants)
              Text('Reward · ${_title(grant.rewardCode)}'),
            if (result.engagementStatus ==
                MissionCompletionResultEngagementStatusEnum.pending) ...[
              const Text('Rewards and reef updates are pending.'),
              TextButton(
                onPressed: refresh,
                child: const Text('Refresh results'),
              ),
            ],
          ],
        ),
        const SizedBox(height: 24),
        MemoraButton(
          label: 'See my reef',
          onPressed: () => context.go(AppRoutes.progress),
        ),
        TextButton(onPressed: home, child: const Text('Back to Home')),
      ],
    );
  }
}

Future<void> _report(
  BuildContext context,
  MissionController controller,
  AttemptResult? feedback,
) async {
  final type = await showDialog<QuestionReportCreateRequestReportTypeEnum>(
    context: context,
    builder: (context) => SimpleDialog(
      title: const Text('Report question'),
      children: [
        for (final entry in {
          QuestionReportCreateRequestReportTypeEnum.questionError:
              'Question error',
          QuestionReportCreateRequestReportTypeEnum.answerError: 'Answer error',
          if (feedback?.explanation != null)
            QuestionReportCreateRequestReportTypeEnum.explanationError:
                'Explanation error',
          if (feedback?.attemptId != null)
            QuestionReportCreateRequestReportTypeEnum.gradingDispute:
                'Dispute grading',
          QuestionReportCreateRequestReportTypeEnum.accessibility:
              'Accessibility issue',
        }.entries)
          SimpleDialogOption(
            onPressed: () => Navigator.pop(context, entry.key),
            padding: const EdgeInsets.all(18),
            child: Text(entry.value),
          ),
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Cancel'),
        ),
      ],
    ),
  );
  if (type != null && context.mounted) await controller.report(type);
}

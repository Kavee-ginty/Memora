import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../../design_system/components/app_header.dart';
import '../../../design_system/components/card.dart';
import '../../../design_system/components/mora.dart';
import '../../../design_system/tokens/colors.dart';
import '../../../design_system/tokens/typography.dart';
import '../../../routing/app_routes.dart';
import '../../auth/application/session_controller.dart';
import '../../common/ids.dart';
import '../../mission/presentation/mission_screen.dart';
import '../application/progress_controller.dart';
import '../data/progress_repository.dart';
import 'reef_scene.dart';

part 'statistics.dart';
part 'reef_detail.dart';

String _time(BuildContext context, DateTime date) {
  final local = date.toLocal();
  return '${MaterialLocalizations.of(context).formatMediumDate(local)} · ${TimeOfDay.fromDateTime(local).format(context)}';
}

class SyncNotice extends StatelessWidget {
  const SyncNotice({
    super.key,
    required this.retry,
    required this.failed,
    this.synced,
  });
  final VoidCallback retry;
  final bool failed;
  final DateTime? synced;
  @override
  Widget build(BuildContext context) {
    if (!failed) {
      return const LinearProgressIndicator(
        semanticsLabel: 'Refreshing progress',
      );
    }
    return Semantics(
      liveRegion: true,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Column(
          children: [
            Text(
              synced == null
                  ? 'Progress unavailable. Check your connection.'
                  : 'Cached progress · Last synced ${_time(context, synced!)}. Pending answers are not included.',
              style: MemoraTypography.body,
            ),
            TextButton.icon(
              onPressed: retry,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
            ),
          ],
        ),
      ),
    );
  }
}

String _due(int n) => n == 1 ? '1 memory due' : '$n memories due';
String _review(BuildContext context, int count, String? next) {
  if (count > 0) return '${_due(count)} now';
  if (next == null) return 'No review scheduled';
  return 'Next review · ${_time(context, DateTime.parse(next))}';
}

String _path(int? reviewed, int? total) => total == null || reviewed == null
    ? 'Learning path unavailable'
    : total == 0
    ? 'No memories added yet'
    : '$reviewed of $total memories reviewed';

class ProgressEntryScreen extends ConsumerStatefulWidget {
  const ProgressEntryScreen({super.key});
  @override
  ConsumerState<ProgressEntryScreen> createState() =>
      _ProgressEntryScreenState();
}

class _ProgressEntryScreenState extends ConsumerState<ProgressEntryScreen> {
  bool stats = false;
  @override
  Widget build(BuildContext context) {
    final data = ref.watch(sessionControllerProvider).bootstrapData;
    if (data == null) return const SizedBox.shrink();
    final owner = data.profileSummary.userId;
    final sea = ref.watch(seabedProvider(owner));
    final home = ref.watch(homeReadProvider(owner));
    final rewards = ref.watch(rewardsProvider(owner));
    final reefs = sea.valueOrNull?.data.reefs;
    final summary = home.valueOrNull?.data;
    final grants = rewards.valueOrNull?.data.items;
    final zone = summary?.timezone.orElse(null);
    final end = summary?.localDate.orElse(null);
    Future<void> refresh() async {
      if (end != null && zone != null) {
        ref.invalidate(weekProvider((owner: owner, end: end, zone: zone)));
      }
      await Future.wait([
        ref.read(homeReadProvider(owner).notifier).reload(),
        ref.read(seabedProvider(owner).notifier).reload(),
        ref.read(rewardsProvider(owner).notifier).reload(),
      ]);
    }

    return Scaffold(
      backgroundColor: MemoraColors.surfaceSoft,
      appBar: MemoraHeader.root(
        title: 'Progress',
        headingOnTitle: true,
        streakDays: summary?.streakDays,
        onMenuPressed: () => context.go(AppRoutes.profile),
        onProfilePressed: () => context.go(AppRoutes.profile),
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 6, 16, 4),
            child: Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                if (summary != null)
                  Text(
                    '${summary.xpBalance} XP',
                    style: MemoraTypography.sectionTitle,
                  ),
                TextButton.icon(
                  onPressed: () => setState(() => stats = !stats),
                  icon: Icon(stats ? Icons.waves : Icons.bar_chart_rounded),
                  label: Text(stats ? 'Back to seabed' : 'Learning statistics'),
                ),
              ],
            ),
          ),
          Expanded(
            child: RefreshIndicator(
              onRefresh: refresh,
              child: ListView(
                key: ValueKey((owner, stats)),
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(14, 6, 14, 32),
                children: [
                  if (home.hasError)
                    SyncNotice(
                      failed: true,
                      synced: home.valueOrNull?.synced,
                      retry: refresh,
                    ),
                  if (sea.isLoading || sea.hasError)
                    SyncNotice(
                      failed: sea.hasError,
                      synced: sea.valueOrNull?.synced,
                      retry: refresh,
                    ),
                  if (stats) ...[
                    if (zone != null && end != null)
                      _Week(owner: owner, zone: zone, end: end)
                    else if (!home.hasError)
                      SyncNotice(failed: !home.isLoading, retry: refresh),
                    if (reefs != null)
                      for (final reef in reefs)
                        ListTile(
                          title: Text(reef.subjectName),
                          subtitle: Text(
                            _path(
                              reef.reviewedMemories.orElse(null),
                              reef.pathMemories.orElse(null),
                            ),
                          ),
                        ),
                  ] else ...[
                    Semantics(
                      header: true,
                      child: const Padding(
                        padding: EdgeInsets.only(bottom: 10),
                        child: Text(
                          'Seabed and Reef Progress',
                          style: MemoraTypography.cardTitle,
                        ),
                      ),
                    ),
                    if (reefs != null && reefs.isEmpty)
                      MemoraCard(
                        child: Column(
                          children: [
                            const MoraPlacement(
                              state: MoraState.encourage,
                              size: 90,
                            ),
                            const Text(
                              'Your first reef starts here',
                              style: MemoraTypography.sectionTitle,
                            ),
                            const Text(
                              'Add learning material to start your learning path.',
                            ),
                            TextButton(
                              onPressed: () => context.go(AppRoutes.learning),
                              child: const Text('Open Learning'),
                            ),
                          ],
                        ),
                      ),
                    if (reefs != null && reefs.isNotEmpty)
                      ClipRRect(
                        borderRadius: BorderRadius.circular(24),
                        child: ColoredBox(
                          color: MemoraColors.surfaceOcean,
                          child: Column(
                            children: [
                              for (final reef in reefs)
                                _ReefTile(
                                  reef: reef,
                                  owner: owner,
                                  slots: {
                                    if (grants != null)
                                      for (final g in grants)
                                        if (g.placedSubjectId ==
                                                reef.subjectId &&
                                            g.placementSlot != null)
                                          g.placementSlot!,
                                  },
                                ),
                            ],
                          ),
                        ),
                      ),
                    const SizedBox(height: 20),
                    const Text(
                      'Permanent rewards',
                      style: MemoraTypography.sectionTitle,
                    ),
                    const Text(
                      'Your XP and rewards stay yours, even when your reef rests.',
                    ),
                    if (rewards.isLoading || rewards.hasError)
                      SyncNotice(
                        failed: rewards.hasError,
                        synced: rewards.valueOrNull?.synced,
                        retry: refresh,
                      ),
                    if (grants != null && grants.isEmpty)
                      const Padding(
                        padding: EdgeInsets.only(top: 16),
                        child: Text(
                          'Earn XP from missions to unlock decorations.',
                        ),
                      ),
                    if (grants != null)
                      for (final grant in grants)
                        _Reward(
                          key: ValueKey((owner, grant.grantId, grant.version)),
                          grant: grant,
                          owner: owner,
                          subject:
                              rewards.hasError ||
                                  rewards.isLoading ||
                                  sea.hasError ||
                                  sea.isLoading
                              ? null
                              : data.profileSummary.activeSubjectId ??
                                    reefs?.firstOrNull?.subjectId,
                        ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ReefTile extends StatelessWidget {
  const _ReefTile({
    required this.reef,
    required this.owner,
    required this.slots,
  });
  final SeabedReef reef;
  final String owner;
  final Set<String> slots;
  @override
  Widget build(BuildContext context) {
    final state = ReefState.from(reef.condition.name);
    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: () => showModalBottomSheet<void>(
          context: context,
          isScrollControlled: true,
          useSafeArea: true,
          showDragHandle: true,
          constraints: BoxConstraints(
            maxHeight: MediaQuery.sizeOf(context).height * .9,
          ),
          builder: (_) => _ReefSheet(owner: owner, reef: reef),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ReefScene(state, slots: slots),
            Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          reef.subjectName,
                          style: MemoraTypography.sectionTitle,
                        ),
                      ),
                      const Icon(Icons.chevron_right),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Row(
                    children: [
                      Icon(state.icon, color: MemoraColors.textSecondary),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          state.label,
                          style: MemoraTypography.bodyStrong,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    _review(
                      context,
                      reef.dueMemoryCount,
                      reef.nextReviewAt.orElse(null),
                    ),
                  ),
                  Text(
                    _path(
                      reef.reviewedMemories.orElse(null),
                      reef.pathMemories.orElse(null),
                    ),
                  ),
                  if (slots.isNotEmpty)
                    const Text(
                      'Decoration placed',
                      style: MemoraTypography.metadata,
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

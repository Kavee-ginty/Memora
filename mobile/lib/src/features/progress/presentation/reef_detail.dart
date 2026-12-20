part of 'progress_entry_screen.dart';

class _ReefSheet extends ConsumerWidget {
  const _ReefSheet({required this.owner, required this.reef});
  final String owner;
  final SeabedReef reef;
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final data = ref.watch(sessionControllerProvider).bootstrapData;
    if (data?.profileSummary.userId != owner) return const SizedBox.shrink();
    final key = (owner: owner, subject: reef.subjectId);
    final value = ref.watch(reefProvider(key));
    final detail = value.valueOrNull;
    final state = ReefState.from(detail?.condition.name ?? reef.condition.name);
    final due = detail?.dueMemoryCount ?? reef.dueMemoryCount;
    final last = (detail?.lastMissionAt ?? reef.lastMissionAt).orElse(null);
    final next = (detail?.nextReviewAt ?? reef.nextReviewAt).orElse(null);
    final known = data!.subjects.any((s) => s.id == reef.subjectId);
    final decorations = detail?.rewards.where(
      (r) => r.rewardType == RewardGrantRewardTypeEnum.decoration,
    );
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(22, 0, 22, 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text(
                '${reef.subjectName} · ${state.label}',
                style: MemoraTypography.pageTitle,
              ),
            ),
            Text(state.description),
            if (value.isLoading || value.hasError)
              SyncNotice(
                failed: value.hasError,
                retry: () => ref.invalidate(reefProvider(key)),
                synced: ref.watch(seabedProvider(owner)).valueOrNull?.synced,
              ),
            const Divider(height: 28),
            Text('${_due(due)} now', style: MemoraTypography.bodyStrong),
            Text(
              _path(
                (detail?.reviewedMemories ?? reef.reviewedMemories).orElse(
                  null,
                ),
                (detail?.pathMemories ?? reef.pathMemories).orElse(null),
              ),
            ),
            Text(
              last == null
                  ? 'No completed mission yet'
                  : 'Last mission · ${_time(context, DateTime.parse(last))}',
            ),
            Text(due > 0 ? 'Next review · Now' : _review(context, due, next)),
            const SizedBox(height: 14),
            if (decorations != null)
              Text(
                decorations.isEmpty
                    ? 'No decorations earned yet'
                    : 'Permanent decorations · ${decorations.map((g) => g.title).join(', ')}',
              ),
            const SizedBox(height: 18),
            if (known &&
                due > 0 &&
                data.capabilities.canStartMission &&
                detail != null &&
                !value.hasError)
              TodayMissionButton(
                closeSheet: true,
                label: 'Start review mission',
                subjectId: reef.subjectId,
              ),
            if (known)
              TextButton(
                onPressed: () {
                  final router = GoRouter.of(context);
                  Navigator.pop(context);
                  router.go(AppRoutes.learningDetailPath(reef.subjectId));
                },
                child: const Text('Open learning path'),
              ),
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Close'),
            ),
          ],
        ),
      ),
    );
  }
}

class _Reward extends ConsumerStatefulWidget {
  const _Reward({
    super.key,
    required this.grant,
    required this.owner,
    required this.subject,
  });
  final RewardGrant grant;
  final String owner;
  final String? subject;
  @override
  ConsumerState<_Reward> createState() => _RewardState();
}

class _RewardState extends ConsumerState<_Reward> {
  bool busy = false;
  String? message;
  final keys = <String, String>{};
  Future<void> save(String? slot) async {
    if (busy || widget.subject == null) return;
    setState(() {
      busy = true;
      message = null;
    });
    try {
      await ref
          .read(progressRepositoryProvider(widget.owner))
          .place(
            widget.grant,
            slot == null ? null : widget.subject,
            slot,
            keys.putIfAbsent('${widget.subject}/$slot', generateUuid),
          );
      if (!mounted) return;
      keys.clear();
      await ref.read(rewardsProvider(widget.owner).notifier).reload();
    } catch (_) {
      if (mounted) {
        message = 'Could not confirm the change. Refresh or try again.';
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final g = widget.grant;
    final placed = g.placementState == RewardGrantPlacementStateEnum.placed;
    final actions = g.permittedActions;
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: MemoraCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  g.rewardType == RewardGrantRewardTypeEnum.decoration
                      ? Icons.star_rounded
                      : Icons.checkroom_rounded,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(g.title, style: MemoraTypography.cardTitle),
                ),
              ],
            ),
            Text(placed ? 'Placed · ${g.placementSlot}' : 'In your collection'),
            if (message != null)
              Semantics(liveRegion: true, child: Text(message!)),
            if (busy)
              const LinearProgressIndicator(semanticsLabel: 'Saving placement')
            else if (widget.subject != null)
              Wrap(
                children: [
                  if (actions.contains(RewardGrantPermittedActionsEnum.place))
                    TextButton(
                      onPressed: () => save('foreground'),
                      child: const Text('Place on reef'),
                    ),
                  if (actions.contains(RewardGrantPermittedActionsEnum.move))
                    TextButton(
                      onPressed: () => save(
                        g.placementSlot == 'foreground'
                            ? 'background'
                            : 'foreground',
                      ),
                      child: const Text('Move'),
                    ),
                  if (actions.contains(RewardGrantPermittedActionsEnum.remove))
                    TextButton(
                      onPressed: () => save(null),
                      child: const Text('Return to collection'),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

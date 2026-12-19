part of 'progress_entry_screen.dart';

class _Week extends ConsumerWidget {
  const _Week({required this.owner, required this.zone, required this.end});
  final String owner, zone;
  final Date end;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = weekProvider((owner: owner, zone: zone, end: end));
    return ref
        .watch(provider)
        .when(
          loading: () => const LinearProgressIndicator(
            semanticsLabel: 'Loading weekly statistics',
          ),
          error: (_, _) =>
              SyncNotice(failed: true, retry: () => ref.invalidate(provider)),
          data: (week) {
            final start = week.periodStart.toDateTime(utc: true);
            final values = {
              for (final point in week.xpSeries) point.day: point.xp,
            };
            final days = List.generate(7, (i) => start.add(Duration(days: i)));
            final peak = values.values.fold(
              1,
              (a, b) => a > b.abs() ? a : b.abs(),
            );
            final dates = MaterialLocalizations.of(context);
            final wide =
                MediaQuery.textScalerOf(context).scale(14) > 17 ||
                MediaQuery.sizeOf(context).width < 365 ||
                values.values.any((v) => v.abs() > 999);
            Widget day(DateTime date) {
              final amount = values[date.toDate()] ?? 0;
              final label = dates.formatMediumDate(date);
              final bar = DecoratedBox(
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(6),
                  gradient: date == days.last
                      ? MemoraColors.brandGradient
                      : null,
                  color: date == days.last ? null : MemoraColors.controlRest,
                ),
              );
              return Semantics(
                label: '$label, $amount XP',
                excludeSemantics: true,
                child: wide
                    ? Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('$label · $amount XP'),
                            FractionallySizedBox(
                              widthFactor: amount.abs() / peak,
                              child: SizedBox(height: 9, child: bar),
                            ),
                          ],
                        ),
                      )
                    : Column(
                        mainAxisAlignment: MainAxisAlignment.end,
                        children: [
                          Text('$amount', style: MemoraTypography.metadata),
                          SizedBox(
                            height: 100 * amount.abs() / peak,
                            width: 24,
                            child: bar,
                          ),
                          const SizedBox(height: 6),
                          Text(
                            const [
                              'Mon',
                              'Tue',
                              'Wed',
                              'Thu',
                              'Fri',
                              'Sat',
                              'Sun',
                            ][date.weekday - 1],
                            style: MemoraTypography.metadata,
                          ),
                        ],
                      ),
              );
            }

            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                MemoraCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Semantics(
                        header: true,
                        child: const Text(
                          'Weekly learning',
                          style: MemoraTypography.bodyStrong,
                        ),
                      ),
                      Text(
                        '${week.xpEarned} XP',
                        style: MemoraTypography.pageTitle,
                      ),
                      Text(
                        '${dates.formatMediumDate(start)} – ${dates.formatMediumDate(days.last)} · ${week.timezone}',
                        style: MemoraTypography.metadata,
                      ),
                      const SizedBox(height: 20),
                      const Text(
                        'Daily XP',
                        style: MemoraTypography.bodyStrong,
                      ),
                      const SizedBox(height: 8),
                      if (wide)
                        for (final d in days) day(d)
                      else
                        Row(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            for (final d in days) Expanded(child: day(d)),
                          ],
                        ),
                      const Divider(height: 30),
                      Text(week.summary),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    if (!wide)
                      const MoraPlacement(state: MoraState.encourage, size: 74),
                    Expanded(
                      child: MemoraCard(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Semantics(
                              header: true,
                              child: const Text(
                                'Statistics',
                                style: MemoraTypography.cardTitle,
                              ),
                            ),
                            const SizedBox(height: 8),
                            Text(
                              'Missions completed · ${week.missionsCompleted}',
                            ),
                            Text(
                              'Memories protected · ${week.memoriesProtected}',
                            ),
                            Text(
                              'Memories repaired · ${week.memoriesRepaired}',
                            ),
                            Text('Active days · ${week.activeDays}'),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 18),
                Semantics(
                  header: true,
                  child: const Text(
                    'Subject progress',
                    style: MemoraTypography.sectionTitle,
                  ),
                ),
              ],
            );
          },
        );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:memora_api_client/memora_api_client.dart'
    show HomeResponse, HomeResponseStateEnum, HomeMissionStatusEnum;

import '../../progress/application/progress_controller.dart';
import '../../progress/presentation/progress_entry_screen.dart';
import '../../progress/presentation/reef_scene.dart';

import '../../../design_system/components/app_header.dart';
import '../../../design_system/components/button.dart';
import '../../../design_system/components/card.dart';
import '../../../design_system/components/mora.dart';
import '../../../design_system/components/skeleton.dart';
import '../../../design_system/tokens/colors.dart';
import '../../../design_system/tokens/radii.dart';
import '../../../design_system/tokens/spacing.dart';
import '../../../design_system/tokens/typography.dart';
import '../../auth/application/session_controller.dart';
import '../../auth/domain/bootstrap_state.dart';
import '../../mission/presentation/mission_screen.dart';
import '../../../routing/app_routes.dart';

/// Bootstrap-backed authoritative Home screen matching UI/UX spec Section 9.7.
///
/// Prefer the owner-scoped Home read model and retain bootstrap navigation
/// when the API is unavailable.
class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final sessionState = ref.watch(sessionControllerProvider);
    final bootstrap = sessionState.bootstrapData;
    final owner = bootstrap?.profileSummary.userId;
    final live =
        owner != null &&
        ref.watch(appConfigurationProvider).supabaseUrl !=
            'https://placeholder.supabase.co';
    final read = live ? ref.watch(homeReadProvider(owner)) : null;
    final home = read?.valueOrNull?.data;
    final streakDays = home?.streakDays ?? bootstrap?.profileSummary.streakDays;
    Future<void> reload() => live
        ? ref.read(homeReadProvider(owner).notifier).reload()
        : ref.read(sessionControllerProvider.notifier).retryBootstrap();
    final activeMission = bootstrap?.activeMission;
    final hasSubjects = bootstrap?.hasSubjects ?? false;
    final pendingUpdates = bootstrap?.pendingUpdates ?? const [];

    return Scaffold(
      backgroundColor: MemoraColors.surfaceSoft,
      appBar: MemoraHeader.root(
        title: 'Memora',
        headingOnTitle: true,
        streakDays: streakDays,
        onMenuPressed: () => context.go(AppRoutes.profile),
        onProfilePressed: () => context.go(AppRoutes.profile),
      ),
      body: RefreshIndicator(
        onRefresh: reload,
        child: SingleChildScrollView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.symmetric(
            horizontal: MemoraSpacing.space16,
            vertical: MemoraSpacing.space16,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              // Pending work notification banner if any
              if (pendingUpdates.isNotEmpty) ...[
                Container(
                  padding: const EdgeInsets.all(MemoraSpacing.space12),
                  decoration: BoxDecoration(
                    color: const Color(0xFFE5F1FC),
                    borderRadius: MemoraRadii.compactCard,
                    border: Border.all(color: const Color(0xFFB0D2F2)),
                  ),
                  child: Row(
                    children: [
                      const Icon(
                        Icons.sync,
                        color: MemoraColors.actionText,
                        size: 20,
                      ),
                      const SizedBox(width: MemoraSpacing.space8),
                      Expanded(
                        child: Text(
                          '${pendingUpdates.length} learning update(s) currently processing.',
                          style: MemoraTypography.metadata.copyWith(
                            color: MemoraColors.textPrimary,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: MemoraSpacing.space16),
              ],

              // Daily Mission Hero Card
              if (read != null && (read.hasError || read.isLoading))
                SyncNotice(
                  failed: read.hasError,
                  synced: read.valueOrNull?.synced,
                  retry: reload,
                ),
              if (home != null) ...[
                _Daily(home: home, data: bootstrap!),
                if (home.reef != null) ...[
                  const SizedBox(height: 18),
                  _HomeReef(home: home, data: bootstrap),
                ],
              ] else if (read != null && read.isLoading) ...[
                const MemoraSkeleton(height: 140),
                const SizedBox(height: MemoraSpacing.space8),
                Semantics(
                  liveRegion: true,
                  child: const Text('Loading today’s mission…'),
                ),
              ] else if (activeMission != null) ...[
                _buildActiveMissionHero(context, activeMission),
              ] else if (!hasSubjects) ...[
                _buildSetupHero(context),
              ] else ...[
                _buildReadyHero(context, bootstrap!),
              ],

              const SizedBox(height: MemoraSpacing.space24),

              // Subject exploration section
              if (hasSubjects &&
                  (home == null || bootstrap!.subjects.length > 1)) ...[
                Semantics(
                  header: true,
                  child: const Text(
                    'Your subjects',
                    style: MemoraTypography.sectionTitle,
                  ),
                ),
                const SizedBox(height: MemoraSpacing.space12),
                ...bootstrap!.subjects.map((subject) {
                  return Padding(
                    padding: const EdgeInsets.only(
                      bottom: MemoraSpacing.space8,
                    ),
                    child: MemoraCard(
                      child: ListTile(
                        leading: const CircleAvatar(
                          backgroundColor: Color(0xFFE5F1FC),
                          child: Icon(
                            Icons.school,
                            color: MemoraColors.actionText,
                          ),
                        ),
                        title: Text(
                          subject.name,
                          style: MemoraTypography.cardTitle,
                        ),
                        subtitle: Text(
                          'Code: ${subject.code} · ${subject.curriculumEditionCode}',
                          style: MemoraTypography.metadata,
                        ),
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () => context.go(AppRoutes.learning),
                      ),
                    ),
                  );
                }),
              ],
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildActiveMissionHero(
    BuildContext context,
    ActiveMissionSummaryDomain activeMission,
  ) {
    return MemoraCard(
      variant: MemoraCardVariant.primary,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 8,
            runSpacing: 8,
            children: [
              Text(switch (activeMission.status) {
                'completed' => 'Mission complete',
                'planned' => 'Daily Mission ready',
                'paused' => 'Daily Mission paused',
                _ => 'Daily Mission in Progress',
              }, style: MemoraTypography.cardTitle),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(
                  color: const Color(0xFFE5F1FC),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Text(
                  activeMission.status.toUpperCase(),
                  style: const TextStyle(
                    fontFamily: 'Exo',
                    fontWeight: FontWeight.w700,
                    fontSize: 12,
                    color: MemoraColors.actionText,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: MemoraSpacing.space12),
          Text(
            'Mission for ${activeMission.missionDate}',
            style: MemoraTypography.sectionTitle,
          ),
          const SizedBox(height: MemoraSpacing.space8),
          Text(
            activeMission.status == 'completed'
                ? 'See how your review went.'
                : 'Keep your retention strong with today\'s review session.',
            style: MemoraTypography.body.copyWith(
              color: MemoraColors.textSecondary,
            ),
          ),
          const SizedBox(height: MemoraSpacing.space24),
          MemoraButton(
            label: activeMission.status == 'completed'
                ? 'View mission results'
                : 'Continue Daily Mission',
            onPressed: () => context.go(
              activeMission.status == 'completed'
                  ? '/missions/${activeMission.id}/results'
                  : AppRoutes.missionPreviewPath(activeMission.id),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildSetupHero(BuildContext context) {
    return MemoraCard(
      variant: MemoraCardVariant.primary,
      child: Column(
        children: [
          const MoraPlacement(
            state: MoraState.encourage,
            size: 80,
            speechBubbleText: 'Welcome to Memora!',
          ),
          const SizedBox(height: MemoraSpacing.space16),
          const Text(
            'Ready to start learning',
            textAlign: TextAlign.center,
            style: MemoraTypography.cardTitle,
          ),
          const SizedBox(height: MemoraSpacing.space8),
          const Text(
            'No learning material yet. Add notes or a PDF to build your first Physics learning path.',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 14,
              color: MemoraColors.textSecondary,
              height: 1.4,
            ),
          ),
          const SizedBox(height: MemoraSpacing.space24),
          MemoraButton(
            label: 'Add learning material',
            icon: const Icon(Icons.add),
            onPressed: () => context.go(AppRoutes.learning),
          ),
        ],
      ),
    );
  }

  Widget _buildReadyHero(BuildContext context, BootstrapData bootstrap) {
    return MemoraCard(
      variant: MemoraCardVariant.primary,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Today\'s Focus',
            style: TextStyle(
              fontFamily: 'Exo',
              fontWeight: FontWeight.w700,
              fontSize: 13,
              color: MemoraColors.actionText,
            ),
          ),
          const SizedBox(height: MemoraSpacing.space8),
          const Text(
            'Keep your memories fresh',
            style: MemoraTypography.sectionTitle,
          ),
          const SizedBox(height: MemoraSpacing.space8),
          const Text(
            'Explore your active subjects or add learning materials to schedule new retrieval practice.',
            style: TextStyle(
              fontSize: 14,
              color: MemoraColors.textSecondary,
              height: 1.4,
            ),
          ),
          const SizedBox(height: MemoraSpacing.space24),
          if (bootstrap.capabilities.canStartMission) ...[
            const TodayMissionButton(),
            const SizedBox(height: MemoraSpacing.space8),
          ],
          MemoraButton(
            label: 'Add learning material',
            icon: const Icon(Icons.add),
            onPressed: () => context.go(AppRoutes.learning),
          ),
        ],
      ),
    );
  }
}

class _Daily extends ConsumerWidget {
  const _Daily({required this.home, required this.data});
  final HomeResponse home;
  final BootstrapData data;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final m = home.mission;
    final subject = data.subjects
        .where(
          (s) =>
              s.id ==
              (m?.subjectId ??
                  home.reef?.subjectId ??
                  data.profileSummary.activeSubjectId ??
                  data.subjects.firstOrNull?.id),
        )
        .firstOrNull;
    final completed = m?.completedItemCount.orElse(null);
    final due = home.reef?.dueMemoryCount;
    final ready = m?.status == HomeMissionStatusEnum.planned;
    final done = m?.status == HomeMissionStatusEnum.completed;
    final running =
        m?.status == HomeMissionStatusEnum.started ||
        m?.status == HomeMissionStatusEnum.paused;
    final setup = home.state == HomeResponseStateEnum.setup;
    final canStart = data.capabilities.canStartMission;
    final earned = m?.completionSummary.orElse(null)?.xpDelta.orElse(null);
    return MemoraCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Row(
            children: [
              Icon(Icons.menu_book_rounded, color: MemoraColors.textSecondary),
              SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Daily Mission',
                  style: MemoraTypography.bodyStrong,
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Text(
            subject?.name ?? 'Your learning path',
            style: MemoraTypography.sectionTitle,
          ),
          const SizedBox(height: 8),
          if (m != null && subject != null && (ready || running || done)) ...[
            Text(
              done
                  ? 'Today’s reef care is complete.'
                  : 'Protect today’s memories and earn XP.',
            ),
            if (done && earned != null)
              Text('+$earned XP', style: MemoraTypography.cardTitle),
            if (!done) ...[
              const SizedBox(height: 8),
              Text(
                '${m.plannedItemCount} ${m.plannedItemCount == 1 ? "question" : "questions"} · about ${m.estimatedMinutes} min',
              ),
              if (due != null && home.reef?.subjectId == m.subjectId)
                Text(due == 1 ? '1 memory due' : '$due memories due'),
            ],
            if (running && completed != null) ...[
              Text('$completed of ${m.plannedItemCount} completed'),
              const SizedBox(height: 8),
              LinearProgressIndicator(
                value: (completed / m.plannedItemCount).clamp(0, 1),
                semanticsLabel: 'Mission progress',
                minHeight: 8,
                borderRadius: BorderRadius.circular(8),
                color: MemoraColors.actionText,
                backgroundColor: MemoraColors.progressTrack,
              ),
            ],
            const SizedBox(height: 18),
            MemoraButton(
              label: done
                  ? 'View today’s results'
                  : ready
                  ? 'Start Daily Mission'
                  : 'Continue Daily Mission',
              onPressed: !done && !canStart
                  ? null
                  : () {
                      ref
                          .read(sessionControllerProvider.notifier)
                          .setTodayMission(
                            data.profileSummary.userId,
                            ActiveMissionSummaryDomain(
                              id: m.id,
                              subjectId: m.subjectId,
                              missionDate: m.missionDate.toString(),
                              status: m.status.name,
                            ),
                          );
                      final path = AppRoutes.missionPreviewPath(m.id);
                      context.go(
                        done
                            ? '/missions/${m.id}/results'
                            : m.status == HomeMissionStatusEnum.started
                            ? '$path?resume=1'
                            : path,
                      );
                    },
            ),
          ] else if (setup) ...[
            const Text('Add notes or a PDF to build your first learning path.'),
            const SizedBox(height: 16),
            MemoraButton(
              label: 'Add learning material',
              onPressed: () => context.go(
                subject != null
                    ? AppRoutes.addMaterialPath(subject.id)
                    : AppRoutes.learning,
              ),
            ),
          ] else if (home.state == HomeResponseStateEnum.caredFor) ...[
            if (due != null && due > 0) ...[
              Text(due == 1 ? '1 memory due' : '$due memories due'),
              const SizedBox(height: 12),
              if (canStart)
                const TodayMissionButton(label: 'Start Daily Mission'),
            ] else
              const Text('Today’s reef care is complete.'),
          ] else
            const Text('Mission unavailable. Pull down to refresh.'),
        ],
      ),
    );
  }
}

class _HomeReef extends StatelessWidget {
  const _HomeReef({required this.home, required this.data});
  final HomeResponse home;
  final BootstrapData data;
  @override
  Widget build(BuildContext context) {
    final reef = home.reef!;
    final state = ReefState.from(reef.condition.name);
    final subject = data.subjects
        .where((s) => s.id == reef.subjectId)
        .firstOrNull;
    return Material(
      color: MemoraColors.surfaceOcean,
      borderRadius: MemoraRadii.primaryCard,
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => context.go(AppRoutes.progress),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            ReefScene(state),
            Padding(
              padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${subject?.name ?? "Your"} reef',
                    style: MemoraTypography.cardTitle,
                  ),
                  Row(
                    children: [
                      Icon(state.icon),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          state.label,
                          style: MemoraTypography.bodyStrong,
                        ),
                      ),
                      const Icon(Icons.chevron_right),
                    ],
                  ),
                  Text(state.description),
                  const SizedBox(height: 8),
                  Text(
                    '${home.xpBalance} XP earned',
                    style: MemoraTypography.bodyStrong,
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

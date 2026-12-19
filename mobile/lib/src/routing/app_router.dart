import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../design_system/catalog/component_catalog_screen.dart';
import '../design_system/components/app_header.dart';
import '../design_system/tokens/colors.dart';
import '../features/auth/application/session_controller.dart';
import '../features/auth/domain/app_session_state.dart';
import '../features/auth/domain/bootstrap_state.dart';
import '../features/auth/domain/route_access.dart';
import '../features/auth/presentation/account_recovery_screen.dart';
import '../features/auth/presentation/create_account_screen.dart';
import '../features/auth/presentation/onboarding_screen.dart';
import '../features/auth/presentation/recover_account_screen.dart';
import '../features/auth/presentation/sign_in_screen.dart';
import '../features/auth/presentation/splash_screen.dart';
import '../features/common/presentation/authorized_placeholder_screen.dart';
import '../features/common/presentation/feature_unavailable_screen.dart';
import '../features/consent/presentation/consent_review_screen.dart';
import '../features/home/presentation/home_screen.dart';
import '../features/ingestion/presentation/add_material_screen.dart';
import '../features/ingestion/presentation/material_status_screen.dart';
import '../features/ingestion/presentation/path_preview_screen.dart';
import '../features/ingestion/presentation/verify_concepts_screen.dart';
import '../features/learning/presentation/learning_path_screen.dart';
import '../features/privacy/presentation/privacy_delete_screen.dart';
import '../features/privacy/presentation/privacy_deletion_status_screen.dart';
import '../features/privacy/presentation/privacy_export_screen.dart';
import '../features/privacy/presentation/privacy_overview_screen.dart';
import '../features/privacy/presentation/privacy_reauth_screen.dart';
import '../features/profile/presentation/profile_entry_screen.dart';
import '../features/profile/application/profile_controller.dart';
import '../features/profile/presentation/profile_settings_screen.dart';
import '../features/progress/presentation/progress_entry_screen.dart';
import '../features/quiz/presentation/quiz_screen.dart';
import '../features/mission/presentation/mission_screen.dart';
import 'app_routes.dart';
import 'root_shell.dart';
import 'route_guard.dart';

/// Provider for managing route listener updates based on session state changes.
class RouterNotifier extends ChangeNotifier {
  final Ref _ref;
  bool _onboardingCompleted;

  RouterNotifier(this._ref, {bool initialOnboardingCompleted = false})
    : _onboardingCompleted = initialOnboardingCompleted {
    _ref.listen<AppSessionState>(
      sessionControllerProvider,
      (_, _) => notifyListeners(),
    );
    _loadOnboarding();
  }

  bool get onboardingCompleted => _onboardingCompleted;

  void setOnboardingCompleted(bool value) {
    if (_onboardingCompleted != value) {
      _onboardingCompleted = value;
      notifyListeners();
    }
  }

  Future<void> _loadOnboarding() async {
    _onboardingCompleted = await _ref
        .read(appLocalStorageProvider)
        .isOnboardingCompleted();
    notifyListeners();
  }
}

final routerNotifierProvider = Provider<RouterNotifier>((ref) {
  return RouterNotifier(ref);
});

final appRouterProvider = Provider<GoRouter>((ref) {
  final notifier = ref.watch(routerNotifierProvider);

  return GoRouter(
    initialLocation: AppRoutes.splash,
    refreshListenable: notifier,
    redirect: (BuildContext context, GoRouterState state) {
      final sessionState = ref.read(sessionControllerProvider);
      final controller = ref.read(sessionControllerProvider.notifier);

      // Capture at most one allowlisted internal return location while signed
      // out. Unsafe, external and credential-bearing candidates are discarded.
      if (sessionState.phase == AppSessionPhase.signedOut) {
        final safeLocation = SafeReturnLocation.parse(state.uri.toString());
        if (safeLocation != null) {
          controller.setSafeReturnLocation(safeLocation);
        }
      }

      final pendingReturn = controller.pendingReturnLocation;
      final result = evaluateRouteAccess(
        sessionPhase: sessionState.phase,
        currentLocation: state.uri.path,
        onboardingCompleted: notifier.onboardingCompleted,
        accountStatus: sessionState.bootstrapData?.accountStatus,
        consentRequiresReview:
            sessionState.bootstrapData?.consentStatus.requiresReview ?? false,
        pendingReturnLocation: pendingReturn,
        bootstrapData: sessionState.bootstrapData,
        failure: sessionState.failure,
      );

      if (!result.requiresRedirect) {
        return null;
      }

      final target = result.recoveryPath!;
      // Consume the return location only when it is actually used, so it can
      // never be replayed after sign-out, expiry or an account change.
      if (pendingReturn != null && target == pendingReturn.path) {
        controller.consumeSafeReturnLocation();
      }
      return target;
    },
    routes: <RouteBase>[
      // Public Splash Route
      GoRoute(
        path: AppRoutes.splash,
        name: 'splash',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const SplashScreen()),
      ),

      // Public Onboarding Flow
      GoRoute(
        path: AppRoutes.onboarding,
        name: 'onboarding',
        pageBuilder: (context, state) {
          final step = int.tryParse(state.pathParameters['step'] ?? '1') ?? 1;
          return _buildPage(context, state, OnboardingScreen(step: step));
        },
      ),

      // Public Auth Routes
      GoRoute(
        path: AppRoutes.signIn,
        name: 'signIn',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const SignInScreen()),
      ),
      GoRoute(
        path: AppRoutes.createAccount,
        name: 'createAccount',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const CreateAccountScreen()),
      ),
      GoRoute(
        path: AppRoutes.recoverAccount,
        name: 'recoverAccount',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const RecoverAccountScreen()),
      ),

      // Blocking Account Recovery Route
      GoRoute(
        path: AppRoutes.accountRecovery,
        name: 'accountRecovery',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const AccountRecoveryScreen()),
      ),

      // Authenticated Consent Destination (outside the root shell)
      GoRoute(
        path: AppRoutes.consent,
        name: 'consent',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const ConsentReviewScreen()),
      ),

      // Privacy destinations (outside the root shell so a deletion-pending
      // account can reach only the authoritative deletion status route).
      GoRoute(
        path: AppRoutes.privacy,
        name: 'privacy',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const PrivacyOverviewScreen()),
      ),
      GoRoute(
        path: AppRoutes.privacyReauth,
        name: 'privacyReauth',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const PrivacyReauthScreen()),
      ),
      GoRoute(
        path: AppRoutes.privacyExport,
        name: 'privacyExport',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const PrivacyExportScreen()),
      ),
      GoRoute(
        path: AppRoutes.privacyExportStatus,
        name: 'privacyExportStatus',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          PrivacyExportScreen(requestId: state.pathParameters['requestId']),
        ),
      ),
      GoRoute(
        path: AppRoutes.privacyDelete,
        name: 'privacyDelete',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const PrivacyDeleteScreen()),
      ),
      GoRoute(
        path: AppRoutes.privacyDeletionStatus,
        name: 'privacyDeletionStatus',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          PrivacyDeletionStatusScreen(
            requestId: state.pathParameters['requestId']!,
          ),
        ),
      ),

      // Generic not-found destination for malformed or wrong-owner resources
      GoRoute(
        path: AppRoutes.notFound,
        name: 'notFound',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const NotFoundScreen()),
      ),

      // Canonical authenticated detail routes owned by later feature tasks
      GoRoute(
        path: AppRoutes.materialStatus,
        name: 'materialStatus',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          MaterialStatusScreen(updateId: state.pathParameters['updateId']),
        ),
      ),
      GoRoute(
        path: AppRoutes.verifyConcepts,
        name: 'verifyConcepts',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          VerifyConceptsScreen(updateId: state.pathParameters['updateId']),
        ),
      ),
      GoRoute(
        path: AppRoutes.pathPreview,
        name: 'pathPreview',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          PathPreviewScreen(updateId: state.pathParameters['updateId']),
        ),
      ),
      GoRoute(
        path: AppRoutes.addMaterial,
        name: 'addMaterial',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          Consumer(
            builder: (context, ref, _) {
              final bootstrap = ref
                  .watch(sessionControllerProvider)
                  .bootstrapData;
              if (bootstrap == null) return const SizedBox.shrink();
              if (!bootstrap.capabilities.canAddLearningMaterial) {
                return const ConsentReviewScreen(forMaterial: true);
              }
              return AddMaterialScreen(
                subjectId: state.pathParameters['subjectId'],
              );
            },
          ),
        ),
      ),
      GoRoute(
        path: AppRoutes.learningDetail,
        name: 'learningDetail',
        pageBuilder: (context, state) {
          final subjectId = state.pathParameters['subjectId'] ?? '';
          return _buildPage(
            context,
            state,
            AuthorizedPlaceholderScreen(
              title: 'Learning path',
              message:
                  'This subject is authorized for your account. The full '
                  'learning path is owned by a later milestone.',
              actionLabel: 'Add material',
              onAction: () =>
                  context.push(AppRoutes.addMaterialPath(subjectId)),
              backLabel: 'Back to Learning',
              backPath: AppRoutes.learning,
            ),
          );
        },
      ),
      for (final route in const {
        'missionPreview': AppRoutes.missionPreview,
        'mission': AppRoutes.missionItem,
        'missionFeedback': AppRoutes.missionFeedback,
        'explanation': AppRoutes.missionExplanation,
        'missionResults': AppRoutes.missionResults,
      }.entries)
        GoRoute(
          path: route.value,
          name: route.key,
          pageBuilder: (context, state) => NoTransitionPage<void>(
            key: ValueKey('mission-${state.pathParameters['missionId']}'),
            child: MissionScreen(
              path: state.uri.path,
              itemId: state.pathParameters['itemId'],
            ),
          ),
        ),

      // Future/Placeholder Features
      GoRoute(
        path: AppRoutes.featureUnavailable,
        name: 'featureUnavailable',
        pageBuilder: (context, state) => _buildPage(
          context,
          state,
          FeatureUnavailableScreen(message: state.extra as String?),
        ),
      ),

      // Authenticated Four-Destination Root Shell
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) {
          return RootShell(navigationShell: navigationShell);
        },
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.home,
                name: 'home',
                pageBuilder: (context, state) =>
                    _buildPage(context, state, const HomeScreen()),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.learning,
                name: 'learning',
                pageBuilder: (context, state) {
                  final subject = _activeSubjectOf(
                    ref.read(sessionControllerProvider).bootstrapData,
                  );
                  return _buildPage(
                    context,
                    state,
                    Scaffold(
                      backgroundColor: MemoraColors.surfaceSoft,
                      appBar: const MemoraHeader.root(title: 'Learning'),
                      body: LearningPathScreen(
                        onAddMaterial: subject == null
                            ? null
                            : () => context.push(
                                AppRoutes.addMaterialPath(subject.id),
                              ),
                      ),
                    ),
                  );
                },
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.progress,
                name: 'progress',
                pageBuilder: (context, state) =>
                    _buildPage(context, state, const ProgressEntryScreen()),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.profile,
                name: 'profile',
                pageBuilder: (context, state) =>
                    _buildPage(context, state, const ProfileEntryScreen()),
                routes: [
                  GoRoute(
                    path: 'edit',
                    pageBuilder: (_, state) =>
                        _profileSettingsPage(state, SettingsSection.profile),
                  ),
                  GoRoute(
                    path: 'notifications',
                    pageBuilder: (_, state) => _profileSettingsPage(
                      state,
                      SettingsSection.notifications,
                    ),
                  ),
                  GoRoute(
                    path: 'accessibility',
                    pageBuilder: (_, state) => _profileSettingsPage(
                      state,
                      SettingsSection.accessibility,
                    ),
                  ),
                  GoRoute(
                    path: 'support',
                    pageBuilder: (context, state) => _buildPage(
                      context,
                      state,
                      const FeatureUnavailableScreen(
                        featureName: 'Support',
                        message:
                            'Memora support contact details are being finalized. '
                            'Keep any request ID shown with an error so support can '
                            'trace it when the pilot support channel opens.',
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ],
      ),

      // Catalog & Quiz routes for testing and development
      GoRoute(
        path: AppRoutes.catalog,
        name: 'catalog',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const ComponentCatalogScreen()),
      ),
      GoRoute(
        path: AppRoutes.quiz,
        name: 'quiz',
        pageBuilder: (context, state) =>
            _buildPage(context, state, const QuizScreen()),
      ),
    ],
    errorBuilder: (context, state) => const NotFoundScreen(),
  );
});

// Keep settings pages mounted while a reduced-motion draft changes MediaQuery.
Page<void> _profileSettingsPage(GoRouterState state, SettingsSection section) =>
    NoTransitionPage<void>(
      key: state.pageKey,
      child: ProfileSettingsScreen(section),
    );

/// Builds an immediate page when the platform requests reduced motion and a
/// standard platform transition otherwise.
///
/// Exposed for the reduced-motion acceptance test so the exact production page
/// decision is exercised rather than a duplicate helper.
@visibleForTesting
Page<void> buildRoutePage({
  required BuildContext context,
  required LocalKey key,
  required Widget child,
}) {
  final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
  if (reduceMotion) {
    return NoTransitionPage<void>(key: key, child: child);
  }
  return MaterialPage<void>(key: key, child: child);
}

Page<void> _buildPage(BuildContext context, GoRouterState state, Widget child) {
  return buildRoutePage(context: context, key: state.pageKey, child: child);
}

/// Prefers the account's active subject, otherwise the first authorized one.
SubjectSummaryDomain? _activeSubjectOf(BootstrapData? data) {
  final subjects = data?.subjects ?? const <SubjectSummaryDomain>[];
  if (subjects.isEmpty) return null;
  final activeId = data?.profileSummary.activeSubjectId;
  for (final subject in subjects) {
    if (subject.id == activeId) return subject;
  }
  return subjects.first;
}

/// Default global router reference maintained for backwards compatibility.
/// Tests or custom contexts should prefer `appRouterProvider`.
GoRouter get appRouter => GoRouter(
  initialLocation: AppRoutes.splash,
  routes: [
    GoRoute(
      path: AppRoutes.splash,
      builder: (context, state) => const SplashScreen(),
    ),
    GoRoute(
      path: AppRoutes.home,
      builder: (context, state) => const HomeScreen(),
    ),
  ],
);

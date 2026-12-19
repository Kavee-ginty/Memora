import '../features/auth/domain/app_session_state.dart';
import '../features/auth/domain/bootstrap_state.dart';
import '../features/auth/domain/route_access.dart';
import 'app_routes.dart';

/// Mission states that the approved contract allows the preview route to open.
const Set<String> _previewableMissionStatuses = <String>{
  'planned',
  'started',
  'paused',
};

final RegExp _canonicalUuid = RegExp(
  r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-'
  r'[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
);

/// True when [value] is canonical 8-4-4-4-12 UUID text.
bool isCanonicalUuid(String value) => _canonicalUuid.hasMatch(value);

/// Evaluates the approved guard order and returns a typed access result.
///
/// Order: session, account status, recent authentication, consent, resource
/// ownership, workflow state and active-mission constraints. The evaluation is
/// pure so the same inputs always resolve to the same destination and redirect
/// targets are stable.
RouteAccessResult evaluateRouteAccess({
  required AppSessionPhase sessionPhase,
  required String currentLocation,
  required bool onboardingCompleted,
  AccountStatusDomain? accountStatus,
  bool consentRequiresReview = false,
  SafeReturnLocation? pendingReturnLocation,
  BootstrapData? bootstrapData,
  AuthFailure? failure,
  bool requiresRecentAuthentication = false,
  bool recentAuthenticationSatisfied = true,
}) {
  final path = _pathOf(currentLocation);
  final isSplash = path == AppRoutes.splash;
  final isOnboarding = path == '/onboarding' || path.startsWith('/onboarding/');
  final isAuthRoute = path == '/auth' || path.startsWith('/auth/');
  final isRecovery = path == AppRoutes.accountRecovery;
  final isConsent = path == AppRoutes.consent;

  // A deletion-pending account may only reach the authoritative deletion
  // status route so it can inspect progress or cancel while the server still
  // permits cancellation. No other authenticated destination is exposed.
  final canViewDeletionStatus =
      accountStatus == AccountStatusDomain.deletionPending &&
      _isDeletionStatusPath(path);

  // 1. Session lifecycle.
  switch (sessionPhase) {
    case AppSessionPhase.unknown:
    case AppSessionPhase.bootstrapping:
      return isSplash
          ? const RouteAccessResult.allowed()
          : const RouteAccessResult.redirect(AppRoutes.splash);
    case AppSessionPhase.failure:
      return isSplash
          ? const RouteAccessResult.allowed()
          : const RouteAccessResult.redirect(AppRoutes.splash);
    case AppSessionPhase.blocked:
      if (isRecovery || canViewDeletionStatus) {
        return const RouteAccessResult.allowed();
      }
      return const RouteAccessResult.accountRecoveryRequired();
    case AppSessionPhase.signedOut:
    case AppSessionPhase.refreshRequired:
      if (isSplash) {
        return RouteAccessResult.redirect(
          onboardingCompleted ? AppRoutes.signIn : AppRoutes.onboardingStep(1),
        );
      }
      if (isOnboarding || isAuthRoute) {
        return const RouteAccessResult.allowed();
      }
      if (failure?.code == 'expired_session') {
        return const RouteAccessResult.sessionExpired();
      }
      return RouteAccessResult.signInRequired(SafeReturnLocation.parse(path));
    case AppSessionPhase.active:
      break;
  }

  // 2. Account status remains authoritative even if the phase lags.
  if (accountStatus?.isBlocked ?? false) {
    if (isRecovery || canViewDeletionStatus) {
      return const RouteAccessResult.allowed();
    }
    return const RouteAccessResult.accountRecoveryRequired();
  }

  // 3. Recent authentication when the destination requires it.
  if (requiresRecentAuthentication && !recentAuthenticationSatisfied) {
    return const RouteAccessResult.recentAuthRequired();
  }

  // 4. Consent before any authenticated destination.
  if (consentRequiresReview) {
    return isConsent
        ? const RouteAccessResult.allowed()
        : const RouteAccessResult.consentReviewRequired();
  }

  // 5-7. Ownership, workflow and active-mission constraints for detail routes.
  final detailResult = _evaluateDetailRoute(path, bootstrapData);
  if (detailResult != null) {
    return detailResult;
  }

  // Authenticated students must not revisit splash, onboarding, auth or the
  // blocking recovery screen.
  if (isSplash || isOnboarding || isAuthRoute || isRecovery) {
    return RouteAccessResult.redirect(
      pendingReturnLocation?.path ?? AppRoutes.home,
    );
  }

  return const RouteAccessResult.allowed();
}

/// Backwards-compatible string resolver used by existing call sites.
///
/// Returns `null` when the location is allowed, otherwise the stable redirect
/// target produced by [evaluateRouteAccess].
String? resolveRouteRedirect({
  required AppSessionPhase sessionPhase,
  required String currentLocation,
  required bool onboardingCompleted,
  AccountStatusDomain? accountStatus,
  bool consentRequiresReview = false,
  SafeReturnLocation? pendingReturnLocation,
  BootstrapData? bootstrapData,
  AuthFailure? failure,
  bool requiresRecentAuthentication = false,
  bool recentAuthenticationSatisfied = true,
}) {
  final result = evaluateRouteAccess(
    sessionPhase: sessionPhase,
    currentLocation: currentLocation,
    onboardingCompleted: onboardingCompleted,
    accountStatus: accountStatus,
    consentRequiresReview: consentRequiresReview,
    pendingReturnLocation: pendingReturnLocation,
    bootstrapData: bootstrapData,
    failure: failure,
    requiresRecentAuthentication: requiresRecentAuthentication,
    recentAuthenticationSatisfied: recentAuthenticationSatisfied,
  );

  return result.requiresRedirect ? result.recoveryPath : null;
}

/// Resolves ownership and workflow rules for canonical detail routes.
///
/// Returns `null` when [path] is not a canonical detail route.
RouteAccessResult? _evaluateDetailRoute(
  String path,
  BootstrapData? bootstrapData,
) {
  if (path == AppRoutes.learning) {
    return null;
  }

  // Material status and its review steps: /learning/updates/:updateId[/...].
  // Ownership and workflow state are confirmed by the server on entry (D13).
  if (path.startsWith('/learning/updates/')) {
    final segments = path.substring('/learning/updates/'.length).split('/');
    final validShape =
        segments.length == 1 ||
        (segments.length == 2 &&
            (segments[1] == 'verify' || segments[1] == 'preview'));
    if (!validShape || !isCanonicalUuid(segments[0])) {
      return const RouteAccessResult.malformedRoute();
    }
    return const RouteAccessResult.allowed();
  }

  if (path.startsWith('/learning/')) {
    final segments = path.substring('/learning/'.length).split('/');

    // Add-material destination: /learning/:subjectId/material/new.
    if (segments.length == 3 &&
        segments[1] == 'material' &&
        segments[2] == 'new') {
      return _evaluateSubjectOwnership(segments[0], bootstrapData);
    }

    // Any other extra segment is not a canonical learning route.
    if (segments.length != 1) {
      return const RouteAccessResult.malformedRoute();
    }

    return _evaluateSubjectOwnership(segments[0], bootstrapData);
  }

  if (path == '/missions' || path.startsWith('/missions/')) {
    final segments = path.split('/');
    final results = segments.length == 4 && segments[3] == 'results';
    final preview = segments.length == 4 && segments[3] == 'preview';
    final item =
        (segments.length == 5 ||
            (segments.length == 6 &&
                const {'feedback', 'explanation'}.contains(segments[5]))) &&
        segments[3] == 'item' &&
        isCanonicalUuid(segments[4]);
    if (!preview && !results && !item) {
      return const RouteAccessResult.malformedRoute();
    }

    final missionId = segments[2];
    if (!isCanonicalUuid(missionId)) {
      return const RouteAccessResult.malformedRoute();
    }
    if (bootstrapData == null) {
      return const RouteAccessResult.notFound();
    }

    final mission = bootstrapData.activeMission;
    // Missing and wrong-owner missions share the same generic result.
    if (mission == null || mission.id != missionId) {
      return const RouteAccessResult.notFound();
    }

    final ownsSubject = bootstrapData.subjects.any(
      (subject) => subject.id == mission.subjectId,
    );
    if (!ownsSubject) {
      return const RouteAccessResult.notFound();
    }

    // 7. Active-mission constraints: only approved previewable states open.
    if (!(results && mission.status == 'completed') &&
        !_previewableMissionStatuses.contains(mission.status)) {
      return const RouteAccessResult.invalidWorkflowState();
    }

    return const RouteAccessResult.allowed();
  }

  return null;
}

/// True only for the single-segment deletion status destination.
///
/// The exception deliberately excludes the privacy hub, export screens and the
/// deletion entry form. Those routes either expose unrelated data or invite a
/// second mutation that the server would reject while deletion is pending.
bool _isDeletionStatusPath(String path) {
  const String prefix = '/profile/privacy/delete/';
  if (!path.startsWith(prefix)) return false;
  final String requestId = path.substring(prefix.length);
  return requestId.isNotEmpty && !requestId.contains('/');
}

/// Validates a subject identifier and checks ownership.
///
/// Malformed identifiers resolve to the generic not-found result without a
/// lookup. Missing and wrong-owner subjects are intentionally indistinguishable.
RouteAccessResult _evaluateSubjectOwnership(
  String subjectId,
  BootstrapData? bootstrapData,
) {
  if (subjectId.isEmpty || !isCanonicalUuid(subjectId)) {
    return const RouteAccessResult.malformedRoute();
  }
  if (bootstrapData == null) {
    return const RouteAccessResult.notFound();
  }
  final ownsSubject = bootstrapData.subjects.any(
    (subject) => subject.id == subjectId,
  );
  return ownsSubject
      ? const RouteAccessResult.allowed()
      : const RouteAccessResult.notFound();
}

/// Returns the path portion of a location, without query or fragment, and
/// without a trailing slash (except the root path).
String _pathOf(String location) {
  var path = location;
  final queryIndex = path.indexOf('?');
  if (queryIndex >= 0) {
    path = path.substring(0, queryIndex);
  }
  final fragmentIndex = path.indexOf('#');
  if (fragmentIndex >= 0) {
    path = path.substring(0, fragmentIndex);
  }
  if (path.isEmpty) {
    return '/';
  }
  if (path.length > 1 && path.endsWith('/')) {
    path = path.substring(0, path.length - 1);
  }
  return path;
}

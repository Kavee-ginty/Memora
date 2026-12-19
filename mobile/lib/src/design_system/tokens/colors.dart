import 'package:flutter/material.dart';

/// Memora semantic color tokens as defined in Memora UI/UX Design Specification Section 4.2.
abstract final class MemoraColors {
  // Brand tokens
  static const Color brandPrimary = Color(0xFF00AFFF);
  static const Color brandAqua = Color(0xFF00E1FF);
  static const Color brandBlue = Color(0xFF067FFF);

  /// Accessible blue for interactive text, links, essential icons and progress
  /// fills on light/ocean surfaces (WCAG 2.2 AA: >= 6.21:1 on ocean, 7.34:1 on canvas).
  static const Color actionText = Color(0xFF0056A3);

  // Surface tokens
  static const Color surfaceCanvas = Color(0xFFFFFFFF);
  static const Color surfaceSoft = Color(0xFFF5F9FF);
  static const Color surfaceOcean = Color(0xFFDDEEFF);
  static const Color surfaceMint = Color(0xFFF6FBEF);
  static const Color surfaceLilac = Color(0xFFEFE7EF);

  // Text tokens
  static const Color textPrimary = Color(0xFF1D2228);
  static const Color textSecondary = Color(0xFF203F59);
  static const Color textMuted = Color(0xFF566B7D);

  // Border & divider tokens
  static const Color borderDefault = Color(0xFFAACFEA);

  /// Accessible non-text boundary for inputs and resting controls where the
  /// border identifies the interactive area (WCAG 2.2 SC 1.4.11: >= 4.73:1 on ocean).
  static const Color controlBorder = Color(0xFF4A6B88);

  /// Neutral track behind progress indicators paired with [actionText] fill (5.20:1).
  static const Color progressTrack = Color(0xFFC4DCF2);

  // Control tokens
  static const Color controlRest = Color(0xFF86BBE7);
  static const Color controlSelected = Color(0xFFD4F2FF);

  // Quiz Option tokens (matching docs/screens/quiz.png and UI mockups)
  static const Color quizOptionRest = Color(0xFF86BBE7);
  static const Color quizOptionCorrect = Color(0xFF1FE46B);
  static const Color quizOptionWeakMemory = Color(0xFFED8F91);
  static const Color quizOptionMint = Color(0xFF74EFA3);
  static const Color timerBadge = Color(0xFF00C7FF);

  // Feedback tokens
  static const Color feedbackPositive = Color(0xFF137A4B);
  static const Color feedbackAttention = Color(0xFF9A5B00);
  static const Color feedbackCritical = Color(0xFFB42318);

  // Focus ring token
  static const Color focus = Color(0xFF067FFF);

  // Brand gradient (cyan to aqua)
  static const LinearGradient brandGradient = LinearGradient(
    colors: <Color>[brandPrimary, brandAqua],
    begin: Alignment.centerLeft,
    end: Alignment.centerRight,
  );
}

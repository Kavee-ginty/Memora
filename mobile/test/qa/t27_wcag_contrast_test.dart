import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:memora_mobile/src/design_system/design_system.dart';

double _channelLuminance(double c) =>
    c <= 0.04045 ? c / 12.92 : math.pow((c + 0.055) / 1.055, 2.4).toDouble();

double _relativeLuminance(Color color) =>
    0.2126 * _channelLuminance(color.r) +
    0.7152 * _channelLuminance(color.g) +
    0.0722 * _channelLuminance(color.b);

double _contrastRatio(Color foreground, Color background) {
  final l1 = _relativeLuminance(foreground);
  final l2 = _relativeLuminance(background);
  return (math.max(l1, l2) + 0.05) / (math.min(l1, l2) + 0.05);
}

void main() {
  group('T27 WCAG 2.2 AA Contrast Matrix', () {
    const surfaces = <String, Color>{
      'surfaceCanvas': MemoraColors.surfaceCanvas,
      'surfaceSoft': MemoraColors.surfaceSoft,
      'surfaceOcean': MemoraColors.surfaceOcean,
      'controlSelected': MemoraColors.controlSelected,
    };

    test('primary, secondary, muted, and action text meet SC 1.4.3 (4.5:1)', () {
      const textTokens = <String, Color>{
        'textPrimary': MemoraColors.textPrimary,
        'textSecondary': MemoraColors.textSecondary,
        'textMuted': MemoraColors.textMuted,
        'actionText': MemoraColors.actionText,
      };

      for (final fg in textTokens.entries) {
        for (final bg in surfaces.entries) {
          final ratio = _contrastRatio(fg.value, bg.value);
          expect(
            ratio,
            greaterThanOrEqualTo(4.5),
            reason:
                '${fg.key} on ${bg.key} must be >= 4.5:1 (got ${ratio.toStringAsFixed(2)}:1)',
          );
        }
      }
    });

    test('brand button text and feedback text meet SC 1.4.3 (4.5:1)', () {
      final pairs = <String, (Color, Color)>{
        'textPrimary on brandPrimary': (
          MemoraColors.textPrimary,
          MemoraColors.brandPrimary,
        ),
        'textPrimary on brandAqua': (
          MemoraColors.textPrimary,
          MemoraColors.brandAqua,
        ),
        'textPrimary on quizOptionRest': (
          MemoraColors.textPrimary,
          MemoraColors.quizOptionRest,
        ),
        'textSecondary on quizOptionRest': (
          MemoraColors.textSecondary,
          MemoraColors.quizOptionRest,
        ),
        'feedbackPositive on surfaceMint': (
          MemoraColors.feedbackPositive,
          MemoraColors.surfaceMint,
        ),
        'feedbackPositive on surfaceCanvas': (
          MemoraColors.feedbackPositive,
          MemoraColors.surfaceCanvas,
        ),
        'feedbackPositive on surfaceOcean': (
          MemoraColors.feedbackPositive,
          MemoraColors.surfaceOcean,
        ),
        'feedbackAttention on surfaceCanvas': (
          MemoraColors.feedbackAttention,
          MemoraColors.surfaceCanvas,
        ),
        'feedbackAttention on surfaceSoft': (
          MemoraColors.feedbackAttention,
          MemoraColors.surfaceSoft,
        ),
        'feedbackAttention on surfaceOcean': (
          MemoraColors.feedbackAttention,
          MemoraColors.surfaceOcean,
        ),
        'feedbackAttention on amberBanner': (
          MemoraColors.feedbackAttention,
          const Color(0xFFFFF8E7),
        ),
        'feedbackCritical on surfaceCanvas': (
          MemoraColors.feedbackCritical,
          MemoraColors.surfaceCanvas,
        ),
        'feedbackCritical on surfaceSoft': (
          MemoraColors.feedbackCritical,
          MemoraColors.surfaceSoft,
        ),
        'feedbackCritical on surfaceOcean': (
          MemoraColors.feedbackCritical,
          MemoraColors.surfaceOcean,
        ),
        'feedbackCritical on errorContainer': (
          MemoraColors.feedbackCritical,
          const Color(0xFFFDE8E8),
        ),
      };

      for (final entry in pairs.entries) {
        final ratio = _contrastRatio(entry.value.$1, entry.value.$2);
        expect(
          ratio,
          greaterThanOrEqualTo(4.5),
          reason:
              '${entry.key} must be >= 4.5:1 (got ${ratio.toStringAsFixed(2)}:1)',
        );
      }
    });

    test('non-text controls, icons, and progress tracks meet SC 1.4.11 (3:1)', () {
      for (final bg in surfaces.entries) {
        final borderRatio = _contrastRatio(
          MemoraColors.controlBorder,
          bg.value,
        );
        expect(
          borderRatio,
          greaterThanOrEqualTo(3.0),
          reason:
              'controlBorder on ${bg.key} must be >= 3.0:1 (got ${borderRatio.toStringAsFixed(2)}:1)',
        );

        final iconRatio = _contrastRatio(MemoraColors.actionText, bg.value);
        expect(
          iconRatio,
          greaterThanOrEqualTo(3.0),
          reason:
              'actionText icon on ${bg.key} must be >= 3.0:1 (got ${iconRatio.toStringAsFixed(2)}:1)',
        );
      }

      final progressRatio = _contrastRatio(
        MemoraColors.actionText,
        MemoraColors.progressTrack,
      );
      expect(
        progressRatio,
        greaterThanOrEqualTo(3.0),
        reason:
            'actionText progress fill on progressTrack must be >= 3.0:1 (got ${progressRatio.toStringAsFixed(2)}:1)',
      );
    });

    test('learning path surfaces keep text and icon contrast (SC 1.4.3 / 1.4.11)', () {
      final textPairs = <String, (Color, Color)>{
        'actionText on path header card': (
          MemoraColors.actionText,
          const Color(0xFFE2F0FD),
        ),
        'actionText on active card badge': (
          MemoraColors.actionText,
          const Color(0xFFDDF1FE),
        ),
        'textSecondary on active card speech bubble': (
          MemoraColors.textSecondary,
          const Color(0xFFEAF5FE),
        ),
        'textPrimary on brand gradient start': (
          MemoraColors.textPrimary,
          MemoraColors.brandPrimary,
        ),
        'textPrimary on brand gradient end': (
          MemoraColors.textPrimary,
          MemoraColors.brandAqua,
        ),
        'textMuted on locked node surface': (
          MemoraColors.textMuted,
          const Color(0xFFE2EEF8),
        ),
        'textMuted on path canvas': (
          MemoraColors.textMuted,
          MemoraColors.surfaceCanvas,
        ),
      };
      for (final entry in textPairs.entries) {
        final ratio = _contrastRatio(entry.value.$1, entry.value.$2);
        expect(
          ratio,
          greaterThanOrEqualTo(4.5),
          reason:
              '${entry.key} must be >= 4.5:1 (got ${ratio.toStringAsFixed(2)}:1)',
        );
      }

      final nonTextPairs = <String, (Color, Color)>{
        'controlBorder on locked node surface': (
          MemoraColors.controlBorder,
          const Color(0xFFE2EEF8),
        ),
        'textMuted lock icon on locked node surface': (
          MemoraColors.textMuted,
          const Color(0xFFE2EEF8),
        ),
        'feedbackAttention review icon on review surface': (
          MemoraColors.feedbackAttention,
          const Color(0xFFFFF9F2),
        ),
        'actionText on reward row icon container': (
          MemoraColors.actionText,
          const Color(0xFFE2F0FD),
        ),
      };
      for (final entry in nonTextPairs.entries) {
        final ratio = _contrastRatio(entry.value.$1, entry.value.$2);
        expect(
          ratio,
          greaterThanOrEqualTo(3.0),
          reason:
              '${entry.key} must be >= 3.0:1 (got ${ratio.toStringAsFixed(2)}:1)',
        );
      }
    });

    test('MemoraTheme.light exposes WCAG-compliant secondary and TextButton colors', () {
      final theme = MemoraTheme.light();

      final onSecondaryRatio = _contrastRatio(
        theme.colorScheme.onSecondary,
        theme.colorScheme.secondary,
      );
      expect(
        onSecondaryRatio,
        greaterThanOrEqualTo(4.5),
        reason:
            'onSecondary on secondary must be >= 4.5:1 (got ${onSecondaryRatio.toStringAsFixed(2)}:1)',
      );

      final textButtonFg = theme.textButtonTheme.style?.foregroundColor
          ?.resolve(<WidgetState>{});
      expect(textButtonFg, isNotNull);
      for (final bg in surfaces.entries) {
        final ratio = _contrastRatio(textButtonFg!, bg.value);
        expect(
          ratio,
          greaterThanOrEqualTo(4.5),
          reason:
              'TextButton foreground on ${bg.key} must be >= 4.5:1 (got ${ratio.toStringAsFixed(2)}:1)',
        );
      }

      expect(
        theme.extension<MemoraColorTokens>()?.actionText,
        MemoraColors.actionText,
      );
      expect(
        theme.extension<MemoraColorTokens>()?.controlBorder,
        MemoraColors.controlBorder,
      );
      expect(
        theme.extension<MemoraColorTokens>()?.progressTrack,
        MemoraColors.progressTrack,
      );
    });
  });
}

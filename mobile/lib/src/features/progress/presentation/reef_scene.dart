import 'dart:math' as math;

import 'package:flutter/material.dart';

enum ReefState {
  young(
    'New',
    'Complete a first mission to start growing this reef.',
    Icons.spa_outlined,
  ),
  thriving(
    'Thriving',
    'Your reviews are current and your recall is strong.',
    Icons.auto_awesome,
  ),
  healthy('Healthy', 'Your reviews are generally up to date.', Icons.waves),
  care(
    'Needs care',
    'Some memories are due. A short mission can help.',
    Icons.volunteer_activism_outlined,
  ),
  dormant(
    'Dormant',
    'This reef is resting. Return when you’re ready.',
    Icons.bedtime_outlined,
  ),
  unknown(
    'Reef unavailable',
    'Refresh to check your reef.',
    Icons.help_outline,
  );

  const ReefState(this.label, this.description, this.icon);
  final String label, description;
  final IconData icon;

  static ReefState from(String name) {
    switch (name) {
      case 'new_':
      case 'new':
        return young;
      case 'thriving':
        return thriving;
      case 'healthy':
        return healthy;
      case 'needsCare':
      case 'needs_care':
        return care;
      case 'dormant':
        return dormant;
      default:
        debugPrint('Unsupported reef condition');
        return unknown;
    }
  }
}

class ReefScene extends StatelessWidget {
  const ReefScene(this.state, {super.key, this.slots = const {}});
  final ReefState state;
  final Set<String> slots;
  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: AspectRatio(
      aspectRatio: 2.1,
      child: CustomPaint(painter: _Seabed(state, slots)),
    ),
  );
}

class _Seabed extends CustomPainter {
  const _Seabed(this.state, this.slots);
  final ReefState state;
  final Set<String> slots;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    canvas.clipRect(Offset.zero & size);
    canvas.scale(size.width / 420, size.height / 200);
    const sea = Rect.fromLTWH(0, 0, 420, 200);
    final rest = state == ReefState.dormant;
    final bleached = state == ReefState.care;
    final rich = state == ReefState.thriving;
    final small = state == ReefState.young;
    final paint = Paint()..isAntiAlias = true;
    void fill(Path p, Color color) => canvas.drawPath(p, paint..color = color);
    void oval(double x, double y, double w, double h, Color c) =>
        canvas.drawOval(
          Rect.fromCenter(center: Offset(x, y), width: w, height: h),
          paint..color = c,
        );
    canvas.drawRect(
      sea,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: rest
              ? const [Color(0xff849ac8), Color(0xff304f81)]
              : bleached
              ? const [Color(0xff91beca), Color(0xff294f62)]
              : const [Color(0xff9cecf9), Color(0xff199bca)],
        ).createShader(sea),
    );
    for (final x in bleached ? [114.0] : [68.0, 114.0, 308.0]) {
      fill(
        Path()
          ..moveTo(x, 0)
          ..lineTo(x + 24, 0)
          ..lineTo(x - 32, 160)
          ..lineTo(x - 118, 160)
          ..close(),
        const Color(0x23ffffff),
      );
    }
    for (var i = 0; i < 14; i++) {
      oval(
        i * 34,
        156,
        74,
        34 + (i * 29 % 57).toDouble(),
        const Color(0x20124f75),
      );
    }
    fill(
      Path()
        ..moveTo(0, 150)
        ..cubicTo(105, 115, 260, 196, 420, 148)
        ..lineTo(420, 200)
        ..lineTo(0, 200)
        ..close(),
      bleached ? const Color(0xff687f83) : const Color(0xff70c5c5),
    );
    fill(
      Path()
        ..moveTo(0, 166)
        ..cubicTo(142, 190, 308, 134, 420, 166)
        ..lineTo(420, 200)
        ..lineTo(0, 200)
        ..close(),
      bleached
          ? const Color(0xffb9b7a8)
          : rest
          ? const Color(0xff93afc9)
          : const Color(0xffffe3b5),
    );
    oval(209, 169, 286, 23, const Color(0x221d5968));
    if (state == ReefState.unknown) {
      canvas.restore();
      return;
    }
    if (bleached) {
      _paintSkeletons(canvas);
    } else {
      void frond(double x, double y, double h, Color c) {
        for (var i = -2; i <= 2; i++) {
          final tip = x + i * h * .26;
          final top = y - h * (1 - i.abs() * .14);
          fill(
            Path()
              ..moveTo(x, y)
              ..quadraticBezierTo(tip - 18, y - h * .65, tip, top)
              ..quadraticBezierTo(tip + 14, y - h * .45, x + 4, y),
            c,
          );
        }
      }

      void coral(
        double x,
        double y,
        double length,
        double angle,
        int depth,
        Color color,
      ) {
        final end = Offset(
          x + math.sin(angle) * length,
          y - math.cos(angle) * length,
        );
        canvas.drawLine(
          Offset(x, y),
          end,
          Paint()
            ..strokeCap = StrokeCap.round
            ..strokeWidth = depth * 2.3 + 4
            ..color = color,
        );
        if (depth == 0) {
          oval(end.dx, end.dy, 5, 5, Color.lerp(color, Colors.white, .5)!);
        } else {
          for (final sign in [-1, 1]) {
            coral(
              end.dx,
              end.dy,
              length * .76,
              angle * .67 + sign * .58,
              depth - 1,
              color,
            );
          }
        }
      }

      final teal = rest ? const Color(0xff435d88) : const Color(0xff007d87);
      final red = rest ? const Color(0xff958cb5) : const Color(0xfff76469);
      frond(30, 169, rest ? 31 : 55, teal);
      frond(392, 165, rich ? 93 : 42, teal);
      if (!small) {
        frond(256, 157, 91, teal);
        if (!rest) {
          coral(132, 158, 33, -.2, 3, const Color(0xffffaf48));
        }
        coral(
          305,
          157,
          rest ? 18 : 30,
          .28,
          3,
          rest ? teal : const Color(0xff7960c7),
        );
      }
      if (rich) {
        coral(78, 168, 26, -.16, 3, red);
        frond(158, 155, 113, const Color(0xff13a997));
        coral(348, 161, 25, -.15, 3, const Color(0xffffbf44));
      }
      for (final x in [148.0, 245.0, 202.0]) {
        oval(
          x,
          158,
          small ? 46 : 96,
          small
              ? 18
              : x == 202
              ? 56
              : 35,
          rest ? const Color(0xff526584) : const Color(0xff225f85),
        );
      }
      coral(
        205,
        154,
        small
            ? 21
            : rest
            ? 18
            : 41,
        0,
        small
            ? 2
            : rest
            ? 2
            : 4,
        red,
      );
      frond(167, 170, small ? 25 : 44, const Color(0xff22b8a2));
      frond(240, 170, small ? 16 : 35, teal);
      if (!rest) {
        for (
          var i = 0;
          i <
              (rich
                  ? 5
                  : small
                  ? 1
                  : 2);
          i++
        ) {
          final x = [75.0, 301.0, 263.0, 108.0, 360.0][i],
              y = [63.0, 42.0, 27.0, 41.0, 62.0][i];
          final c = i.isEven
              ? const Color(0xffffae32)
              : const Color(0xff0867ae);
          fill(
            Path()
              ..moveTo(x - 7, y)
              ..lineTo(x - 20, y - 7)
              ..lineTo(x - 20, y + 7)
              ..close(),
            c,
          );
          oval(x, y, 25, 14, c);
          oval(x + 6, y - 1, 3, 3, const Color(0xff132e4d));
        }
        for (var i = 0; i < 5; i++) {
          canvas.drawCircle(
            Offset(345 + math.sin(i) * 8, 110 - i * 15),
            3 + i * .6,
            Paint()
              ..style = PaintingStyle.stroke
              ..strokeWidth = 1.5
              ..color = const Color(0xb3ffffff),
          );
        }
      }
    }
    for (var i = 0; i < 14; i++) {
      oval(
        (i * 73 % 420).toDouble(),
        179 + i % 4 * 5,
        5 + i % 3 * 3,
        3,
        const Color(0x50806155),
      );
    }
    for (final slot in slots) {
      canvas.save();
      if (slot == 'background') {
        canvas.translate(-93.0, 9.0);
        canvas.scale(.6);
      }
      final star = Path();
      for (var i = 0; i < 10; i++) {
        final a = math.pi * i / 5, r = i.isEven ? 17 : 8;
        if (i == 0) {
          star.moveTo(305, 152);
        } else {
          star.lineTo(305 + math.sin(a) * r, 169 - math.cos(a) * r);
        }
      }
      fill(star..close(), const Color(0xffff8840));
      oval(305, 168, 7, 7, const Color(0xffffe8aa));
      canvas.restore();
    }
    canvas.restore();
  }

  void _paintSkeletons(Canvas canvas) {
    // Irregular forks, broken tips and fallen branches remain legible in grayscale.
    final branches = Path()
      ..moveTo(0, 0)
      ..lineTo(-4, -32)
      ..lineTo(3, -62)
      ..lineTo(-2, -83)
      ..lineTo(3, -107)
      ..moveTo(-3, -30)
      ..lineTo(-28, -49)
      ..lineTo(-36, -74)
      ..lineTo(-33, -90)
      ..moveTo(-32, -62)
      ..lineTo(-53, -69)
      ..lineTo(-64, -88)
      ..moveTo(-53, -69)
      ..lineTo(-72, -69)
      ..moveTo(-34, -76)
      ..lineTo(-50, -94)
      ..lineTo(-48, -105)
      ..moveTo(2, -61)
      ..lineTo(-16, -74)
      ..lineTo(-19, -94)
      ..moveTo(-1, -82)
      ..lineTo(17, -97)
      ..lineTo(20, -118)
      ..moveTo(17, -97)
      ..lineTo(33, -101)
      ..moveTo(-2, -38)
      ..lineTo(27, -52)
      ..lineTo(40, -81)
      ..lineTo(39, -92)
      ..moveTo(33, -66)
      ..lineTo(55, -67)
      ..lineTo(72, -84)
      ..moveTo(55, -67)
      ..lineTo(55, -84)
      ..moveTo(28, -53)
      ..lineTo(17, -68);
    void colony(double x, double y, double scale, double lean, Color color) {
      canvas.save();
      canvas.translate(x, y);
      canvas.rotate(lean);
      canvas.scale(scale);
      final stroke = Paint()
        ..style = PaintingStyle.stroke
        ..strokeJoin = StrokeJoin.round
        ..strokeCap = StrokeCap.square;
      canvas.drawPath(
        branches.shift(const Offset(1.5, 2)),
        stroke
          ..strokeWidth = 8
          ..color = const Color(0x80425159),
      );
      canvas.drawPath(
        branches,
        stroke
          ..strokeWidth = 6
          ..color = color,
      );
      canvas.drawPath(
        Path()
          ..moveTo(-10, 0)
          ..lineTo(-6, -36)
          ..lineTo(2, -62)
          ..lineTo(3, -28)
          ..lineTo(10, 0)
          ..close(),
        Paint()..color = color,
      );
      canvas.restore();
    }

    colony(48, 157, .36, -.28, const Color(0xff849fa4));
    colony(354, 151, .56, .45, const Color(0xff94a8a7));
    colony(282, 158, .84, .18, const Color(0xffbec6bf));
    colony(120, 163, .67, -.34, const Color(0xffd4d3c9));
    colony(197, 157, 1.07, -.04, const Color(0xfff6f0df));
    final rock = Paint();
    for (final (x, y, w, h) in [
      (94.0, 163.0, 62.0, 17.0),
      (280.0, 159.0, 108.0, 29.0),
      (186.0, 154.0, 136.0, 46.0),
      (145.0, 169.0, 72.0, 22.0),
      (234.0, 167.0, 78.0, 20.0),
    ]) {
      canvas.drawOval(
        Rect.fromCenter(center: Offset(x, y), width: w, height: h),
        rock..color = const Color(0xff485c64),
      );
      canvas.drawOval(
        Rect.fromCenter(
          center: Offset(x - 3, y - h * .14),
          width: w * .89,
          height: h * .62,
        ),
        rock..color = const Color(0xff708084),
      );
    }
    final fragment = Path()
      ..moveTo(0, 0)
      ..lineTo(19, -5)
      ..lineTo(29, -17)
      ..moveTo(19, -5)
      ..lineTo(40, -3);
    for (final (x, y) in [(54.0, 185.0), (302.0, 179.0), (220.0, 189.0)]) {
      canvas.drawPath(
        fragment.shift(Offset(x, y)),
        Paint()
          ..color = const Color(0xffeee7d5)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 5,
      );
    }
  }

  @override
  bool shouldRepaint(_Seabed old) =>
      old.state != state ||
      old.slots.length != slots.length ||
      !old.slots.containsAll(slots);
}

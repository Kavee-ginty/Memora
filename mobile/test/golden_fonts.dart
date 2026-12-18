import 'dart:io';

import 'package:flutter/services.dart';

Future<void> loadGoldenFonts() async {
  for (final family in ['Exo', 'Inter']) {
    await (FontLoader(
      family,
    )..addFont(rootBundle.load('assets/fonts/$family-400.ttf'))).load();
  }
  var directory = File(Platform.resolvedExecutable).parent;
  while (!directory.path.toLowerCase().endsWith(
    '${Platform.pathSeparator}cache',
  )) {
    final parent = directory.parent;
    if (parent.path == directory.path) {
      throw StateError('Flutter cache not found');
    }
    directory = parent;
  }
  final icons = Directory('${directory.path}/artifacts/material_fonts')
      .listSync()
      .whereType<File>()
      .firstWhere(
        (file) => file.path.toLowerCase().endsWith('materialicons-regular.otf'),
      );
  final bytes = await icons.readAsBytes();
  await (FontLoader(
    'MaterialIcons',
  )..addFont(Future.value(ByteData.sublistView(bytes)))).load();
}

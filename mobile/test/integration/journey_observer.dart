import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:dio/dio.dart';

/// T26A test instrumentation. The only persisted fields are the catalog
/// version, event name and a stable fingerprint of the confirmed resource.
/// The file belongs to one isolated installation and survives process death.
class JourneyObserver extends Interceptor {
  JourneyObserver(this.output);

  final File output;
  static final _id = RegExp(r'^[0-9a-fA-F-]{36}$');

  @override
  void onResponse(
    Response<dynamic> response,
    ResponseInterceptorHandler handler,
  ) {
    final request = response.requestOptions;
    final status = response.statusCode ?? 0;
    final data = response.data;
    if (request.method == 'POST' &&
        status >= 200 &&
        status < 300 &&
        data is Map) {
      record(request.uri.path, data);
    }
    handler.next(response);
  }

  void record(String path, Map<dynamic, dynamic> data) {
    void emit(String name, Object? id) {
      if (id is! String || !_id.hasMatch(id)) return;
      final fingerprint = sha256.convert(utf8.encode('v1/$name/$id'));
      final line = 'v1 $name $fingerprint';
      if (output.existsSync() && output.readAsLinesSync().contains(line)) {
        return;
      }
      output.writeAsStringSync('$line\n', mode: FileMode.append, flush: true);
    }

    switch (Uri.parse(path).pathSegments) {
      case ['v1', 'learning-updates']:
        emit('material_submitted', data['id']);
      case ['v1', 'learning-updates', _, 'commit']:
        emit('path_committed', data['knowledge_commit_id']);
      case ['v1', 'missions', _, 'start']:
        final mission = data['mission'];
        if (mission is Map) emit('mission_started', mission['id']);
      case ['v1', 'missions', _, 'items', _, 'attempts']:
        emit('answer_acknowledged', data['attempt_id']);
        if (data['repair_action'] == 'repair_inserted') {
          emit('repair_offered', data['attempt_id']);
        }
      case ['v1', 'missions', _, 'complete']:
        emit('mission_completed', data['mission_id']);
      case ['v1', 'questions', _, 'reports']:
        emit('report_submitted', data['id']);
    }
  }
}

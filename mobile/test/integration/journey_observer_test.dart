import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'journey_observer.dart';

void main() {
  test('only successful mutations count, once across observers', () async {
    final folder = Directory.systemTemp.createTempSync('journey');
    addTearDown(() => folder.deleteSync(recursive: true));
    final file = File('${folder.path}/events');
    const id = '11111111-2222-4333-8444-555555555555';
    const path = '/v1/missions/$id/items/$id/attempts';
    for (final status in [403, 200, 200]) {
      final client = Dio();
      client.interceptors.add(
        InterceptorsWrapper(
          onRequest: (options, handler) => handler.resolve(
            Response<Map<String, dynamic>>(
              requestOptions: options,
              statusCode: status,
              data: {
                'attempt_id': id,
                'feedback': 'private',
                'repair_action': 'repair_inserted',
              },
            ),
            true,
          ),
        ),
      );
      client.interceptors.add(JourneyObserver(file));
      await client.post<dynamic>(path);
      client.close();
      if (status == 403) expect(file.existsSync(), isFalse);
    }
    final events = file.readAsLinesSync();
    expect(events, hasLength(2));
    expect(events.first, matches(r'^v1 answer_acknowledged [0-9a-f]{64}$'));
    expect(events.last, matches(r'^v1 repair_offered [0-9a-f]{64}$'));
    expect(file.readAsStringSync(), isNot(contains(id)));
  });
}

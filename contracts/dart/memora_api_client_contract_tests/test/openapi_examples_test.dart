import 'dart:convert';
import 'dart:io';

import 'package:memora_api_client/memora_api_client.dart';
import 'package:test/test.dart';

void main() {
  final contract = jsonDecode(
    File('../../openapi/memora-v1.json').readAsStringSync(),
  ) as Map<String, dynamic>;
  final schemas = contract['components']['schemas'] as Map<String, dynamic>;

  test('the reviewed contract includes a shared error example', () {
    expect(schemas['ErrorEnvelope']['examples'], isNotEmpty);
  });

  for (final entry in schemas.entries) {
    final schema = entry.value as Map<String, dynamic>;
    final examples = [
      if (schema.containsKey('example')) schema['example'],
      ...?schema['examples'] as List<dynamic>?,
    ];
    for (var i = 0; i < examples.length; i++) {
      test('reviewed ${entry.key} example ${i + 1} round-trips', () {
        final serializer = standardSerializers.serializerForWireName(entry.key);
        expect(serializer, isNotNull);
        final decoded =
            standardSerializers.deserializeWith(serializer!, examples[i]);
        final encoded = standardSerializers.serializeWith(serializer, decoded);
        expect(jsonDecode(jsonEncode(encoded)), equals(examples[i]));
      });
    }
  }
}

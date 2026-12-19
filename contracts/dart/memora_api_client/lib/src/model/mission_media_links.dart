//
// AUTO-GENERATED FILE, DO NOT MODIFY!
//

// ignore_for_file: unused_element
import 'package:built_collection/built_collection.dart';
import 'package:built_value/built_value.dart';
import 'package:built_value/serializer.dart';

part 'mission_media_links.g.dart';

/// MissionMediaLinks
///
/// Properties:
/// * [expiresInSeconds]
/// * [urls]
@BuiltValue()
abstract class MissionMediaLinks
    implements Built<MissionMediaLinks, MissionMediaLinksBuilder> {
  @BuiltValueField(wireName: r'expires_in_seconds')
  int get expiresInSeconds;

  @BuiltValueField(wireName: r'urls')
  BuiltMap<String, String> get urls;

  MissionMediaLinks._();

  factory MissionMediaLinks([void updates(MissionMediaLinksBuilder b)]) =
      _$MissionMediaLinks;

  @BuiltValueHook(initializeBuilder: true)
  static void _defaults(MissionMediaLinksBuilder b) => b;

  @BuiltValueSerializer(custom: true)
  static Serializer<MissionMediaLinks> get serializer =>
      _$MissionMediaLinksSerializer();
}

class _$MissionMediaLinksSerializer
    implements PrimitiveSerializer<MissionMediaLinks> {
  @override
  final Iterable<Type> types = const [MissionMediaLinks, _$MissionMediaLinks];

  @override
  final String wireName = r'MissionMediaLinks';

  Iterable<Object?> _serializeProperties(
    Serializers serializers,
    MissionMediaLinks object, {
    FullType specifiedType = FullType.unspecified,
  }) sync* {
    yield r'expires_in_seconds';
    yield serializers.serialize(
      object.expiresInSeconds,
      specifiedType: const FullType(int),
    );
    yield r'urls';
    yield serializers.serialize(
      object.urls,
      specifiedType:
          const FullType(BuiltMap, [FullType(String), FullType(String)]),
    );
  }

  @override
  Object serialize(
    Serializers serializers,
    MissionMediaLinks object, {
    FullType specifiedType = FullType.unspecified,
  }) {
    return _serializeProperties(serializers, object,
            specifiedType: specifiedType)
        .toList();
  }

  void _deserializeProperties(
    Serializers serializers,
    Object serialized, {
    FullType specifiedType = FullType.unspecified,
    required List<Object?> serializedList,
    required MissionMediaLinksBuilder result,
    required List<Object?> unhandled,
  }) {
    for (var i = 0; i < serializedList.length; i += 2) {
      final key = serializedList[i] as String;
      final value = serializedList[i + 1];
      switch (key) {
        case r'expires_in_seconds':
          final valueDes = serializers.deserialize(
            value,
            specifiedType: const FullType(int),
          ) as int;
          result.expiresInSeconds = valueDes;
          break;
        case r'urls':
          final valueDes = serializers.deserialize(
            value,
            specifiedType:
                const FullType(BuiltMap, [FullType(String), FullType(String)]),
          ) as BuiltMap<String, String>;
          result.urls.replace(valueDes);
          break;
        default:
          unhandled.add(key);
          unhandled.add(value);
          break;
      }
    }
  }

  @override
  MissionMediaLinks deserialize(
    Serializers serializers,
    Object serialized, {
    FullType specifiedType = FullType.unspecified,
  }) {
    final result = MissionMediaLinksBuilder();
    final serializedList = (serialized as Iterable<Object?>).toList();
    final unhandled = <Object?>[];
    _deserializeProperties(
      serializers,
      serialized,
      specifiedType: specifiedType,
      serializedList: serializedList,
      unhandled: unhandled,
      result: result,
    );
    return result.build();
  }
}

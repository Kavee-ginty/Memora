// GENERATED CODE - DO NOT MODIFY BY HAND

part of 'mission_media_links.dart';

// **************************************************************************
// BuiltValueGenerator
// **************************************************************************

class _$MissionMediaLinks extends MissionMediaLinks {
  @override
  final int expiresInSeconds;
  @override
  final BuiltMap<String, String> urls;

  factory _$MissionMediaLinks(
          [void Function(MissionMediaLinksBuilder)? updates]) =>
      (MissionMediaLinksBuilder()..update(updates))._build();

  _$MissionMediaLinks._({required this.expiresInSeconds, required this.urls})
      : super._();
  @override
  MissionMediaLinks rebuild(void Function(MissionMediaLinksBuilder) updates) =>
      (toBuilder()..update(updates)).build();

  @override
  MissionMediaLinksBuilder toBuilder() =>
      MissionMediaLinksBuilder()..replace(this);

  @override
  bool operator ==(Object other) {
    if (identical(other, this)) return true;
    return other is MissionMediaLinks &&
        expiresInSeconds == other.expiresInSeconds &&
        urls == other.urls;
  }

  @override
  int get hashCode {
    var _$hash = 0;
    _$hash = $jc(_$hash, expiresInSeconds.hashCode);
    _$hash = $jc(_$hash, urls.hashCode);
    _$hash = $jf(_$hash);
    return _$hash;
  }

  @override
  String toString() {
    return (newBuiltValueToStringHelper(r'MissionMediaLinks')
          ..add('expiresInSeconds', expiresInSeconds)
          ..add('urls', urls))
        .toString();
  }
}

class MissionMediaLinksBuilder
    implements Builder<MissionMediaLinks, MissionMediaLinksBuilder> {
  _$MissionMediaLinks? _$v;

  int? _expiresInSeconds;
  int? get expiresInSeconds => _$this._expiresInSeconds;
  set expiresInSeconds(int? expiresInSeconds) =>
      _$this._expiresInSeconds = expiresInSeconds;

  MapBuilder<String, String>? _urls;
  MapBuilder<String, String> get urls =>
      _$this._urls ??= MapBuilder<String, String>();
  set urls(MapBuilder<String, String>? urls) => _$this._urls = urls;

  MissionMediaLinksBuilder() {
    MissionMediaLinks._defaults(this);
  }

  MissionMediaLinksBuilder get _$this {
    final $v = _$v;
    if ($v != null) {
      _expiresInSeconds = $v.expiresInSeconds;
      _urls = $v.urls.toBuilder();
      _$v = null;
    }
    return this;
  }

  @override
  void replace(MissionMediaLinks other) {
    _$v = other as _$MissionMediaLinks;
  }

  @override
  void update(void Function(MissionMediaLinksBuilder)? updates) {
    if (updates != null) updates(this);
  }

  @override
  MissionMediaLinks build() => _build();

  _$MissionMediaLinks _build() {
    _$MissionMediaLinks _$result;
    try {
      _$result = _$v ??
          _$MissionMediaLinks._(
            expiresInSeconds: BuiltValueNullFieldError.checkNotNull(
                expiresInSeconds, r'MissionMediaLinks', 'expiresInSeconds'),
            urls: urls.build(),
          );
    } catch (_) {
      late String _$failedField;
      try {
        _$failedField = 'urls';
        urls.build();
      } catch (e) {
        throw BuiltValueNestedFieldError(
            r'MissionMediaLinks', _$failedField, e.toString());
      }
      rethrow;
    }
    replace(_$result);
    return _$result;
  }
}

// ignore_for_file: deprecated_member_use_from_same_package,type=lint

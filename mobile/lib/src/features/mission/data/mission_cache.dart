import 'dart:convert';

import 'package:memora_api_client/memora_api_client.dart';

import '../../auth/data/secure_auth_storage.dart';

typedef CachedQuestion = ({MissionManifest manifest, MissionItemResponse item});

/// Holds only the server-selected, ungraded question. The server can insert a
/// repair after each answer, so the next question cannot be predicted locally.
class MissionCache {
  MissionCache(this.storage, this.account, this.owner);

  final AppLocalStorage storage;
  final String account, owner;
  static const _limit = 256 * 1024;

  bool _valid(MissionManifest manifest, MissionItemResponse item) {
    final m = manifest.mission;
    return m.status == MissionSummaryStatusEnum.started &&
        DateTime.tryParse(m.expiresAt)?.isAfter(DateTime.now()) == true &&
        m.currentItemId == item.id &&
        m.id == item.missionId &&
        manifest.items.any(
          (entry) => entry.id == item.id && entry.position == item.position,
        ) &&
        (item.status == MissionItemResponseStatusEnum.presented ||
            item.status == MissionItemResponseStatusEnum.pending) &&
        item.result == null;
  }

  Future<void> save(MissionManifest manifest, MissionItemResponse item) {
    if (!_valid(manifest, item)) return clear();
    final question = Map<String, dynamic>.from(
      standardSerializers.serializeWith(MissionItemResponse.serializer, item)!
          as Map,
    )..remove('media_links');
    final raw = jsonEncode({
      'schema': 1,
      'owner': owner,
      'manifest': standardSerializers.serializeWith(
        MissionManifest.serializer,
        manifest,
      ),
      'item': question,
    });
    return storage.saveActiveQuestion(
      account,
      utf8.encode(raw).length <= _limit ? raw : null,
    );
  }

  Future<void> clear() => storage.saveActiveQuestion(account, null);

  Future<CachedQuestion?> read(String id, String subject) async {
    final raw = await storage.readActiveQuestion(account);
    if (raw == null) return null;
    try {
      final data = jsonDecode(raw) as Map<String, dynamic>;
      if (data['schema'] != 1 || data['owner'] != owner) return null;
      final manifest = standardSerializers.deserializeWith(
        MissionManifest.serializer,
        data['manifest'],
      )!;
      final item = standardSerializers.deserializeWith(
        MissionItemResponse.serializer,
        data['item'],
      )!;
      if (manifest.mission.id != id || manifest.mission.subjectId != subject) {
        return null;
      }
      if (_valid(manifest, item) && item.mediaLinks.orElse(null) == null) {
        return (manifest: manifest, item: item);
      }
    } catch (_) {
      // Corrupt cached questions are disposable. Pending answers are separate.
    }
    await clear();
    return null;
  }
}

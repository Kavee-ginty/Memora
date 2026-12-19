import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../../auth/application/session_controller.dart';
import '../../auth/data/secure_auth_storage.dart';
import '../data/progress_repository.dart';

class Snapshot<T> {
  Snapshot(this.data, [DateTime? at]) : synced = at ?? DateTime.now();
  final T data;
  final DateTime synced;
}

// Only confirmed, read-only projections are persisted. Never restore a
// snapshot into a different authenticated session or after an access denial.
class ProjectionCache<T> {
  ProjectionCache(
    this.storage,
    this.account,
    this.owner,
    this.view,
    this.encode,
    this.decode,
  );

  final AppLocalStorage storage;
  final String account, owner, view;
  final Object? Function(T) encode;
  final T Function(Object?) decode;

  Future<void> save(Snapshot<T>? snapshot) async {
    final raw = snapshot == null
        ? null
        : jsonEncode({
            'schema': 1,
            'owner': owner,
            'at': snapshot.synced.toUtc().toIso8601String(),
            'data': encode(snapshot.data),
          });
    await storage.writeSnapshot(account, view, raw);
  }

  Future<Snapshot<T>?> read() async {
    final raw = await storage.readSnapshot(account, view);
    if (raw == null) return null;
    final json = jsonDecode(raw) as Map<String, dynamic>;
    if (json['schema'] != 1 || json['owner'] != owner) return null;
    final at = DateTime.parse(json['at'] as String).toLocal();
    final age = DateTime.now().difference(at);
    if (age.isNegative || age >= const Duration(days: 1)) return null;
    return Snapshot(decode(json['data']), at);
  }
}

class ProgressRead<T> extends StateNotifier<AsyncValue<Snapshot<T>>> {
  final ProjectionCache<T>? cache;
  ProgressRead(this.fetch, {this.cache}) : super(const AsyncLoading()) {
    reload();
  }
  final Future<T> Function() fetch;
  int _latest = 0;
  Future<void> reload() async {
    final request = ++_latest;
    final prior = state;
    state = AsyncLoading<Snapshot<T>>().copyWithPrevious(prior);
    final next = await AsyncValue.guard(() => fetch().then(Snapshot<T>.new));
    if (mounted && request == _latest) {
      final error = next.error;
      final denied =
          error is DioException &&
          const {401, 403, 404}.contains(error.response?.statusCode);
      AsyncValue<Snapshot<T>> previous = prior;
      try {
        if (denied || next.hasValue) {
          await cache?.save(next.valueOrNull);
        } else if (!prior.hasValue &&
            error is DioException &&
            error.response == null &&
            error.type != DioExceptionType.cancel &&
            error.type != DioExceptionType.badCertificate) {
          final restored = await cache?.read();
          if (restored != null) previous = AsyncData(restored);
        }
      } catch (_) {
        // Device cache failures cannot invalidate a successful server read.
      }
      if (!mounted || request != _latest) return;
      state = next.hasError && !denied ? next.copyWithPrevious(previous) : next;
    }
  }
}

final homeReadProvider = StateNotifierProvider.autoDispose
    .family<
      ProgressRead<HomeResponse>,
      AsyncValue<Snapshot<HomeResponse>>,
      String
    >((ref, id) {
      final repo = ref.watch(progressRepositoryProvider(id));
      final account = repo.session()?.userId;
      return ProgressRead(
        repo.home,
        cache: account == null
            ? null
            : ProjectionCache<HomeResponse>(
                ref.watch(appLocalStorageProvider),
                account,
                id,
                'home',
                (value) => standardSerializers.serializeWith(
                  HomeResponse.serializer,
                  value,
                ),
                (raw) => standardSerializers.deserializeWith(
                  HomeResponse.serializer,
                  raw,
                )!,
              ),
      );
    });
final seabedProvider = StateNotifierProvider.autoDispose
    .family<
      ProgressRead<SeabedResponse>,
      AsyncValue<Snapshot<SeabedResponse>>,
      String
    >((ref, id) {
      final repo = ref.watch(progressRepositoryProvider(id));
      final account = repo.session()?.userId;
      return ProgressRead(
        repo.seabed,
        cache: account == null
            ? null
            : ProjectionCache<SeabedResponse>(
                ref.watch(appLocalStorageProvider),
                account,
                id,
                'seabed',
                (value) => standardSerializers.serializeWith(
                  SeabedResponse.serializer,
                  value,
                ),
                (raw) => standardSerializers.deserializeWith(
                  SeabedResponse.serializer,
                  raw,
                )!,
              ),
      );
    });
final rewardsProvider = StateNotifierProvider.autoDispose
    .family<
      ProgressRead<RewardInventoryResponse>,
      AsyncValue<Snapshot<RewardInventoryResponse>>,
      String
    >(
      (ref, id) =>
          ProgressRead(ref.watch(progressRepositoryProvider(id)).rewards),
    );
final reefProvider = FutureProvider.autoDispose
    .family<ReefDetail, ({String owner, String subject})>(
      (ref, key) =>
          ref.watch(progressRepositoryProvider(key.owner)).reef(key.subject),
    );
final weekProvider = FutureProvider.autoDispose
    .family<
      ProgressStatisticsResponse,
      ({String owner, Date end, String zone})
    >(
      (ref, key) => ref
          .watch(progressRepositoryProvider(key.owner))
          .week(key.end, key.zone),
    );

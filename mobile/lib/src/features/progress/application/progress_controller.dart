import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:memora_api_client/memora_api_client.dart';

import '../data/progress_repository.dart';

// Last confirmed data lives only in the current owner's mounted scope.
class Snapshot<T> {
  Snapshot(this.data) : synced = DateTime.now();
  final T data;
  final DateTime synced;
}

class ProgressRead<T> extends StateNotifier<AsyncValue<Snapshot<T>>> {
  ProgressRead(this.fetch) : super(const AsyncLoading()) {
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
      state = next.hasError && !denied ? next.copyWithPrevious(prior) : next;
    }
  }
}

final homeReadProvider = StateNotifierProvider.autoDispose
    .family<
      ProgressRead<HomeResponse>,
      AsyncValue<Snapshot<HomeResponse>>,
      String
    >(
      (ref, id) => ProgressRead(ref.watch(progressRepositoryProvider(id)).home),
    );
final seabedProvider = StateNotifierProvider.autoDispose
    .family<
      ProgressRead<SeabedResponse>,
      AsyncValue<Snapshot<SeabedResponse>>,
      String
    >(
      (ref, id) =>
          ProgressRead(ref.watch(progressRepositoryProvider(id)).seabed),
    );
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

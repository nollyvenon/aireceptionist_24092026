import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';
import 'package:voicedesk_mobile/features/deals/data/deals_repository.dart';

final dealsRepositoryProvider = Provider<DealsRepository>((ref) {
  return DealsRepository(api: ref.watch(apiClientProvider), reader: ref.watch(cachedReaderProvider));
});

/// The pipeline the deals screen is showing. Null means the first pipeline the workspace has.
final selectedPipelineIdProvider = StateProvider<String?>((ref) => null);

final pipelinesProvider = FutureProvider.autoDispose<CachedResult<List<Pipeline>>>((ref) {
  return ref.watch(dealsRepositoryProvider).listPipelines();
});

/// The deal list for one pipeline, filtered by status.
class DealsListController extends PagedListController<Deal> {
  DealsListController(this._repository, {super.filters});

  final DealsRepository _repository;

  @override
  Future<CachedResult<Page<Deal>>> fetchPage({required int page, required Map<String, String?> filters}) {
    return _repository.listDeals(
      page: page,
      pageSize: PagedListController.pageSize,
      pipelineId: filters['pipeline_id'],
      status: filters['status'],
    );
  }
}

/// The list query. A record, not a map: records compare by value, so the same query reuses one provider.
typedef DealsQuery = ({String pipelineId, String? status});

final dealsListProvider = StateNotifierProvider.autoDispose
    .family<DealsListController, PagedListState<Deal>, DealsQuery>((ref, query) {
  final filters = <String, String?>{'pipeline_id': query.pipelineId, 'status': query.status};
  return DealsListController(ref.watch(dealsRepositoryProvider), filters: filters)..loadFirstPage();
});

final dealDetailProvider = FutureProvider.autoDispose.family<CachedResult<Deal>, String>((ref, id) {
  return ref.watch(dealsRepositoryProvider).getDeal(id);
});

final forecastProvider = FutureProvider.autoDispose.family<CachedResult<Forecast>, String>((ref, pipelineId) {
  return ref.watch(dealsRepositoryProvider).getForecast(pipelineId);
});

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';
import 'package:voicedesk_mobile/features/leads/data/leads_repository.dart';

final leadsRepositoryProvider = Provider<LeadsRepository>((ref) {
  return LeadsRepository(api: ref.watch(apiClientProvider), reader: ref.watch(cachedReaderProvider));
});

/// The lead list, filtered by status and by a search term.
class LeadsListController extends PagedListController<Lead> {
  LeadsListController(this._repository, {super.filters});

  final LeadsRepository _repository;

  @override
  Future<CachedResult<Page<Lead>>> fetchPage({required int page, required Map<String, String?> filters}) {
    return _repository.listLeads(
      page: page,
      pageSize: PagedListController.pageSize,
      status: filters['status'],
      search: filters['search'],
    );
  }
}

final leadsListProvider = StateNotifierProvider.autoDispose<LeadsListController, PagedListState<Lead>>((ref) {
  return LeadsListController(ref.watch(leadsRepositoryProvider))..loadFirstPage();
});

final leadDetailProvider = FutureProvider.autoDispose.family<CachedResult<Lead>, String>((ref, id) {
  return ref.watch(leadsRepositoryProvider).getLead(id);
});

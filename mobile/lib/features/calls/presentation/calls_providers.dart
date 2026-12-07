import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';
import 'package:voicedesk_mobile/features/calls/data/calls_repository.dart';
import 'package:voicedesk_mobile/features/contacts/data/contacts_repository.dart';

final callsRepositoryProvider = Provider<CallsRepository>((ref) {
  return CallsRepository(api: ref.watch(apiClientProvider), reader: ref.watch(cachedReaderProvider));
});

final contactsRepositoryProvider = Provider<ContactsRepository>((ref) {
  return ContactsRepository(api: ref.watch(apiClientProvider));
});

/// The call list, filtered by status when the user picks a chip.
class CallsListController extends PagedListController<Call> {
  CallsListController(this._repository);

  final CallsRepository _repository;

  @override
  Future<CachedResult<Page<Call>>> fetchPage({required int page, required Map<String, String?> filters}) {
    return _repository.listCalls(
      page: page,
      pageSize: PagedListController.pageSize,
      status: filters['status'],
    );
  }
}

final callsListProvider = StateNotifierProvider.autoDispose<CallsListController, PagedListState<Call>>((ref) {
  return CallsListController(ref.watch(callsRepositoryProvider))..loadFirstPage();
});

final callDetailProvider = FutureProvider.autoDispose.family<CachedResult<Call>, String>((ref, id) {
  return ref.watch(callsRepositoryProvider).getCall(id);
});

final phoneNumbersProvider = FutureProvider.autoDispose<CachedResult<List<PhoneNumber>>>((ref) {
  return ref.watch(callsRepositoryProvider).listPhoneNumbers();
});

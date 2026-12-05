import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/inbox/data/inbox_repository.dart';

final inboxRepositoryProvider = Provider<InboxRepository>((ref) {
  return InboxRepository(api: ref.watch(apiClientProvider), reader: ref.watch(cachedReaderProvider));
});

/// The list query. A record, so the same query always reuses one provider.
typedef InboxQuery = ({String status, String queue, bool unreadOnly});

/// Conversations for one queue, status and unread setting.
class InboxListController extends PagedListController<Conversation> {
  InboxListController(this._repository, {required super.filters});

  final InboxRepository _repository;

  @override
  Future<CachedResult<Page<Conversation>>> fetchPage({required int page, required Map<String, String?> filters}) {
    return _repository.listConversations(
      page: page,
      pageSize: PagedListController.pageSize,
      status: filters['status'],
      queue: filters['queue'],
      unreadOnly: filters['unread_only'] == 'true',
    );
  }
}

final inboxListProvider = StateNotifierProvider.autoDispose
    .family<InboxListController, PagedListState<Conversation>, InboxQuery>((ref, query) {
  final filters = <String, String?>{
    'status': query.status,
    'queue': query.queue,
    'unread_only': query.unreadOnly ? 'true' : null,
  };
  return InboxListController(ref.watch(inboxRepositoryProvider), filters: filters)..loadFirstPage();
});

final conversationProvider = FutureProvider.autoDispose.family<CachedResult<ConversationDetail>, String>((ref, id) {
  return ref.watch(inboxRepositoryProvider).getConversation(id);
});

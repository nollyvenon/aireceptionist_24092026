import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/data/inbox_repository.dart';
import 'package:voicedesk_mobile/features/inbox/domain/inbox_models.dart';

final inboxRepositoryProvider = Provider<InboxRepository>(
    (ref) => InboxRepository(ref.watch(crmHttpProvider)));

final inboxQueueProvider = StateProvider<String>((ref) => 'all');

final inboxUnreadOnlyProvider = StateProvider<bool>((ref) => false);

final conversationsProvider =
    FutureProvider.autoDispose<ConversationPage>((ref) {
  final queue = ref.watch(inboxQueueProvider);
  final unreadOnly = ref.watch(inboxUnreadOnlyProvider);
  return ref
      .watch(inboxRepositoryProvider)
      .list(queue: queue, unreadOnly: unreadOnly);
});

final conversationDetailProvider =
    FutureProvider.autoDispose.family<ConversationDetail, String>(
  (ref, id) => ref.watch(inboxRepositoryProvider).detail(id),
);

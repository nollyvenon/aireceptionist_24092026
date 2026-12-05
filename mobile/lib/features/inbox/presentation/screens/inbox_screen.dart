import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/widgets/paged_list_body.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/inbox_providers.dart';

/// The query the inbox shows. Open conversations, all queues, until the user changes a chip.
final inboxQueryProvider = StateProvider.autoDispose<InboxQuery>((ref) {
  return (status: 'open', queue: InboxQueue.all.apiValue, unreadOnly: false);
});

/// Conversations with unread messages first. Choose a queue, the open or closed set, or unread only.
class InboxScreen extends ConsumerWidget {
  const InboxScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final query = ref.watch(inboxQueryProvider);
    final state = ref.watch(inboxListProvider(query));
    final controller = ref.read(inboxListProvider(query).notifier);
    final queries = ref.read(inboxQueryProvider.notifier);

    return Scaffold(
      appBar: AppBar(title: const Text('Inbox')),
      body: Column(
        children: [
          SizedBox(
            height: 56,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              children: [
                for (final queue in InboxQueue.values)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      key: Key('inbox-queue-${queue.apiValue}'),
                      label: Text(queue.label),
                      selected: query.queue == queue.apiValue,
                      onSelected: (_) => queries.state = (status: query.status, queue: queue.apiValue, unreadOnly: query.unreadOnly),
                    ),
                  ),
                const SizedBox(width: 8),
                for (final status in const ['open', 'closed'])
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      key: Key('inbox-status-$status'),
                      label: Text(labelize(status)),
                      selected: query.status == status,
                      onSelected: (_) => queries.state = (status: status, queue: query.queue, unreadOnly: query.unreadOnly),
                    ),
                  ),
                const SizedBox(width: 8),
                FilterChip(
                  key: const Key('inbox-unread-only'),
                  label: const Text('Unread only'),
                  selected: query.unreadOnly,
                  onSelected: (value) => queries.state = (status: query.status, queue: query.queue, unreadOnly: value),
                ),
              ],
            ),
          ),
          if (state.fromCache && state.savedAt != null) OfflineBanner(savedAt: state.savedAt!),
          Expanded(
            child: PagedListBody<Conversation>(
              state: state,
              onRefresh: controller.refresh,
              onLoadMore: controller.loadMore,
              emptyIcon: Icons.inbox_outlined,
              emptyMessage: 'No conversations in this view.',
              listKey: const Key('inbox-list'),
              itemBuilder: (context, conversation) => _ConversationTile(conversation: conversation),
            ),
          ),
        ],
      ),
    );
  }
}

class _ConversationTile extends StatelessWidget {
  const _ConversationTile({required this.conversation});

  final Conversation conversation;

  @override
  Widget build(BuildContext context) {
    final name = conversation.contactName.isEmpty ? 'Unknown contact' : conversation.contactName;
    final unread = conversation.unreadCount;
    return ListTile(
      key: Key('conversation-${conversation.id}'),
      leading: CircleAvatar(child: Text(name[0].toUpperCase())),
      title: Text(
        name,
        style: unread > 0 ? const TextStyle(fontWeight: FontWeight.bold) : null,
      ),
      subtitle: Text(
        '${labelize(conversation.channel)} · ${formatDateTime(conversation.lastMessageAt)}'
        '${conversation.isHighPriority ? ' · High priority' : ''}',
      ),
      trailing: unread > 0
          ? CircleAvatar(
              radius: 12,
              child: Text('$unread', key: Key('unread-${conversation.id}')),
            )
          : null,
      onTap: () => context.push('/inbox/${conversation.id}'),
    );
  }
}

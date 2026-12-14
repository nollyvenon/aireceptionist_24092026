import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/data/inbox_repository.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/providers/inbox_providers.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';

const Map<String, String> kInboxQueueLabels = {
  'all': 'All conversations',
  'unassigned': 'Unassigned',
  'mine': 'Assigned to me',
};

class InboxScreen extends ConsumerWidget {
  const InboxScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final queue = ref.watch(inboxQueueProvider);
    final unreadOnly = ref.watch(inboxUnreadOnlyProvider);
    final conversations = ref.watch(conversationsProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Inbox')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              children: [
                DropdownButton<String>(
                  value: queue,
                  items: [
                    for (final value in kInboxQueues)
                      DropdownMenuItem(
                          value: value,
                          child: Text(kInboxQueueLabels[value] ?? value)),
                  ],
                  onChanged: (value) {
                    if (value != null) {
                        ref.read(inboxQueueProvider.notifier).state = value;
                      }
                  },
                ),
                const Spacer(),
                FilterChip(
                  label: const Text('Unread only'),
                  selected: unreadOnly,
                  onSelected: (selected) => ref
                      .read(inboxUnreadOnlyProvider.notifier)
                      .state = selected,
                ),
              ],
            ),
          ),
          Expanded(
            child: conversations.when(
              loading: () => const CrmLoadingView(),
              error: (error, _) => CrmErrorView(
                message: crmErrorText(error),
                onRetry: () => ref.invalidate(conversationsProvider),
              ),
              data: (page) {
                if (page.items.isEmpty) {
                  return const CrmEmptyView(message: 'No conversations yet.');
                }
                return RefreshIndicator(
                  onRefresh: () async =>
                      ref.refresh(conversationsProvider.future),
                  child: ListView.separated(
                    itemCount: page.items.length,
                    separatorBuilder: (_, __) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final conversation = page.items[index];
                      return ListTile(
                        key: Key('conversation-${conversation.id}'),
                        title: Text(conversation.contactName),
                        subtitle: Text(
                          '${conversation.channel.toUpperCase()}${conversation.isOpen ? '' : ' · closed'}'
                          '${conversation.priority == 'high' ? ' · high priority' : ''}',
                        ),
                        trailing: conversation.unreadCount > 0
                            ? CircleAvatar(
                                radius: 12,
                                child: Text('${conversation.unreadCount}',
                                    style: const TextStyle(fontSize: 12)),
                              )
                            : null,
                        onTap: () => context.push('/inbox/${conversation.id}'),
                      );
                    },
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

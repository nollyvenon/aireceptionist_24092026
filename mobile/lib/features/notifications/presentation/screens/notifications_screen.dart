import 'package:flutter/material.dart' hide Page;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/push_registration_controller.dart';

/// Push settings for this device, and the feed of conversations with unread messages.
class NotificationsScreen extends ConsumerWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final feed = ref.watch(recentNotificationsProvider);
    final push = ref.watch(pushRegistrationProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Notifications')),
      body: RefreshIndicator(
        onRefresh: () async => ref.invalidate(recentNotificationsProvider),
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            _PushSection(state: push),
            const Divider(height: 32),
            Text('Unread conversations', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            feed.when(
              loading: () => const Padding(padding: EdgeInsets.all(24), child: LinearProgressIndicator()),
              error: (error, _) => ErrorView(
                message: ApiFailure.from(error).message,
                onRetry: () => ref.invalidate(recentNotificationsProvider),
              ),
              data: (result) => _FeedSection(result: result),
            ),
          ],
        ),
      ),
    );
  }
}

class _PushSection extends ConsumerWidget {
  const _PushSection({required this.state});

  final PushRegistrationState state;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final controller = ref.read(pushRegistrationProvider.notifier);
    final available = state.status != PushStatus.notConfigured;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('Push notifications', style: theme.textTheme.titleMedium),
        const SizedBox(height: 4),
        Text(
          'Get an alert on this device when a contact messages your workspace.',
          style: theme.textTheme.bodySmall,
        ),
        SwitchListTile(
          key: const Key('push-toggle'),
          contentPadding: EdgeInsets.zero,
          title: const Text('Alerts on this device'),
          value: state.isOn || state.isBusy,
          onChanged: !available || state.isBusy ? null : (on) => on ? controller.enable() : controller.disable(),
        ),
        if (state.message != null)
          Text(state.message!, key: const Key('push-message')),
        if (state.isOn) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('send-test-push'),
            onPressed: () => _sendTest(context, ref),
            icon: const Icon(Icons.send),
            label: const Text('Send test notification'),
          ),
        ],
      ],
    );
  }

  Future<void> _sendTest(BuildContext context, WidgetRef ref) async {
    try {
      final result = await ref.read(devicesRepositoryProvider).sendTest();
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Test sent to ${result.delivered} device(s).')),
        );
      }
    } on ApiFailure catch (failure) {
      if (context.mounted) {
        showFailure(context, failure.message);
      }
    }
  }
}

class _FeedSection extends StatelessWidget {
  const _FeedSection({required this.result});

  final CachedResult<Page<Conversation>> result;

  @override
  Widget build(BuildContext context) {
    final items = result.data.items;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (result.fromCache && result.savedAt != null) OfflineBanner(savedAt: result.savedAt!),
        if (items.isEmpty)
          const EmptyView(icon: Icons.notifications_none, message: 'No unread conversations.')
        else
          for (final conversation in items) _FeedTile(conversation: conversation),
      ],
    );
  }
}

class _FeedTile extends StatelessWidget {
  const _FeedTile({required this.conversation});

  final Conversation conversation;

  @override
  Widget build(BuildContext context) {
    final name = conversation.contactName.isEmpty ? 'Unknown contact' : conversation.contactName;
    return ListTile(
      key: Key('notification-${conversation.id}'),
      contentPadding: EdgeInsets.zero,
      leading: const CircleAvatar(child: Icon(Icons.mark_chat_unread_outlined)),
      title: Text(name),
      subtitle: Text(
        '${labelize(conversation.channel)} · ${conversation.unreadCount} unread · '
        '${formatDateTime(conversation.lastMessageAt)}',
      ),
      onTap: () => context.push('/inbox/${conversation.id}'),
    );
  }
}

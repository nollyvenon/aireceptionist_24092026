import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/domain/inbox_models.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/providers/inbox_providers.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

/// Matches the web inbox: replies are limited to one text message.
const int kReplyMaxLength = 1600;

class ConversationScreen extends ConsumerStatefulWidget {
  const ConversationScreen({super.key, required this.conversationId});

  final String conversationId;

  @override
  ConsumerState<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends ConsumerState<ConversationScreen> {
  final _replyController = TextEditingController();
  final _noteController = TextEditingController();
  String? _notice;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    // Opening a thread marks it read, as the web inbox does.
    WidgetsBinding.instance.addPostFrameCallback((_) => _markRead());
  }

  @override
  void dispose() {
    _replyController.dispose();
    _noteController.dispose();
    super.dispose();
  }

  Future<void> _markRead() async {
    try {
      await ref.read(inboxRepositoryProvider).markRead(widget.conversationId);
      if (!mounted) return;
      ref.invalidate(conversationsProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  void _refresh() {
    ref.invalidate(conversationDetailProvider(widget.conversationId));
    ref.invalidate(conversationsProvider);
  }

  Future<void> _perform(Future<String?> Function() action) async {
    setState(() {
      _busy = true;
      _notice = null;
      _error = null;
    });
    try {
      final notice = await action();
      if (!mounted) return;
      setState(() => _notice = notice);
      _refresh();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _sendReply() async {
    final body = _replyController.text.trim();
    if (body.isEmpty) return;
    await _perform(() async {
      final message = await ref
          .read(inboxRepositoryProvider)
          .reply(widget.conversationId, body);
      _replyController.clear();
      return message.status == 'failed'
          ? 'The message was not sent: ${message.error ?? 'unknown error'}'
          : 'Message sent.';
    });
  }

  Future<void> _addNote() async {
    final body = _noteController.text.trim();
    if (body.isEmpty) return;
    await _perform(() async {
      await ref
          .read(inboxRepositoryProvider)
          .addNote(widget.conversationId, body);
      _noteController.clear();
      return 'Note saved.';
    });
  }

  Future<void> _setStatus(String status) async {
    await _perform(() async {
      await ref
          .read(inboxRepositoryProvider)
          .setStatus(widget.conversationId, status: status);
      return status == 'closed'
          ? 'Conversation closed.'
          : 'Conversation reopened.';
    });
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final detail = ref.watch(conversationDetailProvider(widget.conversationId));

    return Scaffold(
      appBar: AppBar(
        title: Text(
            detail.valueOrNull?.conversation.contactName ?? 'Conversation'),
      ),
      body: detail.when(
        loading: () => const CrmLoadingView(),
        error: (error, _) => CrmErrorView(
          message: crmErrorText(error),
          onRetry: _refresh,
        ),
        data: (thread) {
          final conversation = thread.conversation;
          final canReply = access.canWrite && conversation.isOpen && !_busy;
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (_notice != null) CrmNotice(text: _notice!),
              if (_error != null) CrmNotice(text: _error!, isError: true),
              if (access.canWrite)
                Align(
                  alignment: Alignment.centerLeft,
                  child: OutlinedButton(
                    onPressed: _busy
                        ? null
                        : () =>
                            _setStatus(conversation.isOpen ? 'closed' : 'open'),
                    child: Text(conversation.isOpen
                        ? 'Close conversation'
                        : 'Reopen conversation'),
                  ),
                ),
              const SizedBox(height: 12),
              if (thread.messages.isEmpty)
                const Padding(
                    padding: EdgeInsets.all(16),
                    child: Text('No messages yet.')),
              for (final message in thread.messages)
                _MessageTile(message: message),
              const Divider(height: 32),
              if (access.canWrite) ...[
                TextField(
                  key: const Key('reply-field'),
                  controller: _replyController,
                  maxLength: kReplyMaxLength,
                  maxLines: 3,
                  enabled: conversation.isOpen,
                  decoration: InputDecoration(
                    labelText: 'Reply',
                    helperText: conversation.isOpen
                        ? null
                        : 'Reopen the conversation to reply.',
                  ),
                ),
                const SizedBox(height: 8),
                FilledButton(
                  key: const Key('send-reply'),
                  onPressed: canReply ? _sendReply : null,
                  child: const Text('Send reply'),
                ),
                const SizedBox(height: 16),
                TextField(
                  key: const Key('note-field'),
                  controller: _noteController,
                  maxLines: 2,
                  decoration: const InputDecoration(
                      labelText: 'Internal note (never sent)'),
                ),
                const SizedBox(height: 8),
                OutlinedButton(
                  key: const Key('add-note'),
                  onPressed: _busy ? null : _addNote,
                  child: const Text('Add note'),
                ),
              ],
            ],
          );
        },
      ),
    );
  }
}

class _MessageTile extends StatelessWidget {
  const _MessageTile({required this.message});

  final ConversationMessage message;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${message.directionLabel} · ${message.channel} · ${message.status}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 4),
            Text(message.body),
            if (message.error != null)
              Text(message.error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ],
        ),
      ),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/inbox_providers.dart';

/// One conversation: the thread, a reply or internal note composer, and the assignment and status actions.
class ConversationScreen extends ConsumerStatefulWidget {
  const ConversationScreen({required this.conversationId, super.key});

  final String conversationId;

  @override
  ConsumerState<ConversationScreen> createState() => _ConversationScreenState();
}

class _ConversationScreenState extends ConsumerState<ConversationScreen> {
  final _bodyController = TextEditingController();
  final _subjectController = TextEditingController();
  bool _noteMode = false;
  bool _busy = false;
  bool _markedRead = false;

  @override
  void dispose() {
    _bodyController.dispose();
    _subjectController.dispose();
    super.dispose();
  }

  /// Runs one change and reloads the thread and the list it came from.
  Future<void> _run(Future<void> Function() action, {String? success, bool clearComposer = false}) async {
    setState(() => _busy = true);
    try {
      await action();
      ref.invalidate(conversationProvider(widget.conversationId));
      ref.invalidate(inboxListProvider);
      if (clearComposer) {
        _bodyController.clear();
        _subjectController.clear();
      }
      if (success != null && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(success)));
      }
    } on ApiFailure catch (failure) {
      if (mounted) {
        showFailure(context, failure.message);
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _send(Conversation conversation) async {
    final body = _bodyController.text.trim();
    if (body.isEmpty) {
      return;
    }
    final repository = ref.read(inboxRepositoryProvider);
    final subject = _subjectController.text.trim();
    await _run(
      () async {
        if (_noteMode) {
          await repository.addNote(conversation.id, body);
        } else {
          await repository.reply(
            conversation.id,
            body: body,
            subject: conversation.channel == 'email' ? subject : null,
          );
        }
      },
      success: _noteMode ? 'Note saved.' : 'Message sent.',
      clearComposer: true,
    );
  }

  Future<void> _assignToMe(String userId) {
    return _run(
      () async => ref.read(inboxRepositoryProvider).update(widget.conversationId, assigneeId: userId),
      success: 'Assigned to you.',
    );
  }

  Future<void> _unassign() {
    return _run(
      () async => ref.read(inboxRepositoryProvider).update(widget.conversationId, unassign: true),
      success: 'Conversation unassigned.',
    );
  }

  Future<void> _setPriority(String priority) {
    return _run(
      () async => ref.read(inboxRepositoryProvider).update(widget.conversationId, priority: priority),
      success: priority == 'high' ? 'Marked high priority.' : 'Priority set to normal.',
    );
  }

  Future<void> _setStatus(String status) {
    return _run(
      () async => ref.read(inboxRepositoryProvider).update(widget.conversationId, status: status),
      success: status == 'closed' ? 'Conversation closed.' : 'Conversation reopened.',
    );
  }

  void _markReadOnce(Conversation conversation) {
    if (_markedRead || conversation.unreadCount == 0) {
      return;
    }
    _markedRead = true;
    // Reading the thread clears its unread count. The thread stays usable if this fails.
    ref.read(inboxRepositoryProvider).markRead(conversation.id).then(
      (_) => ref.invalidate(inboxListProvider),
      onError: (Object error) {
        if (mounted) {
          showFailure(context, ApiFailure.from(error).message);
        }
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final detail = ref.watch(conversationProvider(widget.conversationId));
    final role = ref.watch(currentRoleProvider);
    final currentUser = ref.watch(currentUserProvider).valueOrNull?.data;
    final title = detail.valueOrNull?.data.conversation.contactName;

    return Scaffold(
      appBar: AppBar(
        title: Text(title == null || title.isEmpty ? 'Conversation' : title),
        actions: [
          if (role.canWrite && detail.hasValue)
            PopupMenuButton<String>(
              key: const Key('conversation-actions'),
              onSelected: (action) => _onAction(action, detail.requireValue.data.conversation, currentUser?.id),
              itemBuilder: (context) => _actionItems(detail.requireValue.data.conversation, currentUser?.id),
            ),
        ],
      ),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(conversationProvider(widget.conversationId)),
        ),
        data: (result) {
          _markReadOnce(result.data.conversation);
          return Column(
            children: [
              if (result.fromCache && result.savedAt != null) OfflineBanner(savedAt: result.savedAt!),
              Expanded(child: _Thread(messages: result.data.messages)),
              _Composer(
                conversation: result.data.conversation,
                canWrite: role.canWrite,
                noteMode: _noteMode,
                busy: _busy || result.fromCache,
                bodyController: _bodyController,
                subjectController: _subjectController,
                onNoteModeChanged: (value) => setState(() => _noteMode = value),
                onSend: () => _send(result.data.conversation),
              ),
            ],
          );
        },
      ),
    );
  }

  List<PopupMenuEntry<String>> _actionItems(Conversation conversation, String? currentUserId) {
    return [
      if (currentUserId != null && conversation.assigneeId != currentUserId)
        const PopupMenuItem(value: 'assign-me', child: Text('Assign to me')),
      if (conversation.assigneeId != null)
        const PopupMenuItem(value: 'unassign', child: Text('Unassign')),
      PopupMenuItem(
        value: conversation.isHighPriority ? 'priority-normal' : 'priority-high',
        child: Text(conversation.isHighPriority ? 'Set normal priority' : 'Mark high priority'),
      ),
      PopupMenuItem(
        value: conversation.isOpen ? 'close' : 'reopen',
        child: Text(conversation.isOpen ? 'Close conversation' : 'Reopen conversation'),
      ),
    ];
  }

  void _onAction(String action, Conversation conversation, String? currentUserId) {
    switch (action) {
      case 'assign-me':
        if (currentUserId != null) {
          _assignToMe(currentUserId);
        }
      case 'unassign':
        _unassign();
      case 'priority-high':
        _setPriority('high');
      case 'priority-normal':
        _setPriority('normal');
      case 'close':
        _setStatus('closed');
      case 'reopen':
        _setStatus('open');
    }
  }
}

class _Thread extends StatelessWidget {
  const _Thread({required this.messages});

  final List<Message> messages;

  @override
  Widget build(BuildContext context) {
    if (messages.isEmpty) {
      return const EmptyView(icon: Icons.chat_bubble_outline, message: 'No messages yet.');
    }
    return ListView.builder(
      key: const Key('thread'),
      padding: const EdgeInsets.all(12),
      itemCount: messages.length,
      itemBuilder: (context, index) => _Bubble(message: messages[index]),
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.message});

  final Message message;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final isOutbound = !message.isInbound && !message.isNote;
    final color = message.isNote
        ? Colors.amber.withValues(alpha: 0.25)
        : (isOutbound ? scheme.primaryContainer : scheme.surfaceContainerHighest);
    final label = message.isNote
        ? 'Internal note'
        : '${labelize(message.direction)} · ${labelize(message.status)}${message.error == null ? '' : ' · ${message.error}'}';
    return Align(
      alignment: isOutbound ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        key: Key('message-${message.id}'),
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.all(12),
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.8),
        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(12)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (message.subject != null && message.subject!.isNotEmpty)
              Text(message.subject!, style: const TextStyle(fontWeight: FontWeight.bold)),
            Text(message.body),
            const SizedBox(height: 4),
            Text(
              '$label · ${formatDateTime(message.createdAt)}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}

class _Composer extends StatelessWidget {
  const _Composer({
    required this.conversation,
    required this.canWrite,
    required this.noteMode,
    required this.busy,
    required this.bodyController,
    required this.subjectController,
    required this.onNoteModeChanged,
    required this.onSend,
  });

  final Conversation conversation;
  final bool canWrite;
  final bool noteMode;
  final bool busy;
  final TextEditingController bodyController;
  final TextEditingController subjectController;
  final ValueChanged<bool> onNoteModeChanged;
  final VoidCallback onSend;

  @override
  Widget build(BuildContext context) {
    if (!canWrite) {
      return const _Notice(text: 'Your role can read this conversation but not reply to it.');
    }
    if (!conversation.isOpen && !noteMode) {
      return const _Notice(text: 'This conversation is closed. Reopen it from the menu to reply.');
    }
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            SwitchListTile(
              key: const Key('note-mode'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: const Text('Internal note (not sent to the contact)'),
              value: noteMode,
              onChanged: busy ? null : onNoteModeChanged,
            ),
            if (conversation.channel == 'email' && !noteMode)
              TextField(
                key: const Key('reply-subject'),
                controller: subjectController,
                decoration: const InputDecoration(labelText: 'Subject'),
              ),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('reply-body'),
                    controller: bodyController,
                    minLines: 1,
                    maxLines: 4,
                    decoration: InputDecoration(
                      labelText: noteMode ? 'Note' : 'Reply',
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  key: const Key('send-reply'),
                  tooltip: noteMode ? 'Save note' : 'Send reply',
                  onPressed: busy ? null : onSend,
                  icon: Icon(noteMode ? Icons.note_add : Icons.send),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Notice extends StatelessWidget {
  const _Notice({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      child: Text(text, key: const Key('composer-notice'), textAlign: TextAlign.center),
    );
  }
}

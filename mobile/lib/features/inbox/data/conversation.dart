import 'package:voicedesk_mobile/core/data/json_values.dart';

/// Which inbox queue the list shows. Matches the backend's `queue` query values.
enum InboxQueue {
  all('all', 'All'),
  unassigned('unassigned', 'Unassigned'),
  mine('mine', 'Mine');

  const InboxQueue(this.apiValue, this.label);

  final String apiValue;
  final String label;
}

/// A conversation in the inbox list.
class Conversation {
  const Conversation({
    required this.id,
    required this.contactId,
    required this.contactName,
    required this.channel,
    required this.status,
    required this.priority,
    required this.unreadCount,
    this.assigneeId,
    this.lastMessageAt,
  });

  final String id;
  final String contactId;
  final String contactName;
  final String channel;
  final String status;
  final String priority;
  final int unreadCount;
  final String? assigneeId;
  final DateTime? lastMessageAt;

  bool get isOpen => status == 'open';

  bool get isHighPriority => priority == 'high';

  factory Conversation.fromJson(Map<String, dynamic> json) {
    return Conversation(
      id: readString(json, 'id'),
      contactId: readString(json, 'contact_id'),
      contactName: readOptionalString(json, 'contact_name') ?? '',
      channel: readString(json, 'channel'),
      status: readString(json, 'status'),
      priority: readOptionalString(json, 'priority') ?? 'normal',
      unreadCount: readInt(json, 'unread_count'),
      assigneeId: readOptionalString(json, 'assignee_id'),
      lastMessageAt: readOptionalDateTime(json, 'last_message_at'),
    );
  }
}

/// One message in a thread. Notes are internal and never sent to the contact.
class Message {
  const Message({
    required this.id,
    required this.direction,
    required this.channel,
    required this.status,
    required this.body,
    this.subject,
    this.error,
    this.createdAt,
  });

  final String id;
  final String direction;
  final String channel;
  final String status;
  final String body;
  final String? subject;
  final String? error;
  final DateTime? createdAt;

  bool get isNote => direction == 'note';

  bool get isInbound => direction == 'inbound';

  factory Message.fromJson(Map<String, dynamic> json) {
    return Message(
      id: readString(json, 'id'),
      direction: readString(json, 'direction'),
      channel: readString(json, 'channel'),
      status: readString(json, 'status'),
      body: readOptionalString(json, 'body') ?? '',
      subject: readOptionalString(json, 'subject'),
      error: readOptionalString(json, 'error'),
      createdAt: readOptionalDateTime(json, 'created_at'),
    );
  }
}

/// A conversation with its full thread, as returned by `GET /v1/conversations/{id}`.
class ConversationDetail {
  const ConversationDetail({required this.conversation, required this.messages});

  final Conversation conversation;
  final List<Message> messages;

  factory ConversationDetail.fromJson(Map<String, dynamic> json) {
    final rawMessages = json['messages'];
    return ConversationDetail(
      conversation: Conversation.fromJson(json),
      messages: rawMessages is List
          ? rawMessages.map((item) => Message.fromJson(asJsonMap(item))).toList(growable: false)
          : const [],
    );
  }
}

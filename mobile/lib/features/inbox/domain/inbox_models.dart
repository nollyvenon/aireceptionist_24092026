import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class Conversation {
  const Conversation({
    required this.id,
    required this.contactName,
    required this.channel,
    required this.status,
    required this.priority,
    required this.unreadCount,
    required this.assigneeId,
    required this.lastMessageAt,
  });

  factory Conversation.fromJson(Map<String, dynamic> json) => Conversation(
        id: json['id'] as String,
        contactName: json['contact_name'] as String? ?? '',
        channel: json['channel'] as String? ?? '',
        status: json['status'] as String? ?? 'open',
        priority: json['priority'] as String? ?? 'normal',
        unreadCount: crmInt(json['unread_count']),
        assigneeId: json['assignee_id'] as String?,
        lastMessageAt: crmDateTime(json['last_message_at']),
      );

  final String id;
  final String contactName;
  final String channel;
  final String status;
  final String priority;
  final int unreadCount;
  final String? assigneeId;
  final DateTime? lastMessageAt;

  bool get isOpen => status == 'open';
}

class ConversationPage {
  const ConversationPage({required this.total, required this.items});

  factory ConversationPage.fromJson(Map<String, dynamic> json) =>
      ConversationPage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(Conversation.fromJson).toList(),
      );

  final int total;
  final List<Conversation> items;
}

class ConversationMessage {
  const ConversationMessage({
    required this.id,
    required this.direction,
    required this.channel,
    required this.status,
    required this.body,
    required this.error,
    required this.createdAt,
  });

  factory ConversationMessage.fromJson(Map<String, dynamic> json) =>
      ConversationMessage(
        id: json['id'] as String,
        direction: json['direction'] as String? ?? 'inbound',
        channel: json['channel'] as String? ?? '',
        status: json['status'] as String? ?? '',
        body: json['body'] as String? ?? '',
        error: json['error'] as String?,
        createdAt: crmDateTime(json['created_at']),
      );

  final String id;
  final String direction;
  final String channel;
  final String status;
  final String body;
  final String? error;
  final DateTime? createdAt;

  /// The label the web inbox uses for each direction.
  String get directionLabel => switch (direction) {
        'outbound' => 'Sent',
        'note' => 'Internal note',
        _ => 'Contact',
      };
}

class ConversationDetail {
  const ConversationDetail(
      {required this.conversation, required this.messages});

  factory ConversationDetail.fromJson(Map<String, dynamic> json) =>
      ConversationDetail(
        conversation: Conversation.fromJson(json),
        messages: crmItems(json['messages'])
            .map(ConversationMessage.fromJson)
            .toList(),
      );

  final Conversation conversation;
  final List<ConversationMessage> messages;
}

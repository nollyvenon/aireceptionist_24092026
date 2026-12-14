import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

/// A reusable message body that campaigns start from. Mirrors TemplateResponse on the server.
class MessageTemplate {
  const MessageTemplate({
    required this.id,
    required this.name,
    required this.channel,
    required this.subject,
    required this.body,
  });

  factory MessageTemplate.fromJson(Map<String, dynamic> json) => MessageTemplate(
        id: json['id'] as String,
        name: crmText(json['name']) ?? '',
        channel: crmText(json['channel']) ?? 'sms',
        subject: crmText(json['subject']),
        body: crmText(json['body']) ?? '',
      );

  final String id;
  final String name;
  final String channel;
  final String? subject;
  final String body;
}

class TemplatePage {
  const TemplatePage({required this.total, required this.items});

  factory TemplatePage.fromJson(Map<String, dynamic> json) => TemplatePage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(MessageTemplate.fromJson).toList(),
      );

  final int total;
  final List<MessageTemplate> items;
}

class TemplateDraft {
  const TemplateDraft({
    required this.name,
    required this.channel,
    required this.body,
    this.subject,
  });

  final String name;
  final String channel;
  final String body;
  final String? subject;

  /// Subject is only sent for email-style content, and only when the author filled it in.
  Map<String, dynamic> toJson() => {
        'name': name,
        'channel': channel,
        'body': body,
        if (subject != null && subject!.isNotEmpty) 'subject': subject,
      };
}

class TemplatesRepository {
  TemplatesRepository(this._http);

  final CrmHttp _http;

  Future<TemplatePage> list() async {
    return TemplatePage.fromJson(crmMap(
        await _http.get('/v1/message-templates', query: {'page_size': 100})));
  }

  Future<MessageTemplate> create(TemplateDraft draft) async {
    return MessageTemplate.fromJson(crmMap(
        await _http.post('/v1/message-templates', body: draft.toJson())));
  }

  Future<void> delete(String templateId) async {
    await _http.delete('/v1/message-templates/$templateId');
  }
}

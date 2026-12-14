import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/domain/inbox_models.dart';

/// Queue values accepted by GET /v1/conversations. "all" is the default and is not sent.
const List<String> kInboxQueues = ['all', 'unassigned', 'mine'];

class InboxRepository {
  InboxRepository(this._http);

  final CrmHttp _http;

  Future<ConversationPage> list(
      {required String queue, required bool unreadOnly}) async {
    final data = await _http.get(
      '/v1/conversations',
      query: {
        'page_size': 100,
        'unread_only': unreadOnly,
        if (queue != 'all') 'queue': queue,
      },
    );
    return ConversationPage.fromJson(crmMap(data));
  }

  Future<ConversationDetail> detail(String id) async {
    return ConversationDetail.fromJson(
        crmMap(await _http.get('/v1/conversations/$id')));
  }

  Future<void> markRead(String id) async {
    await _http.post('/v1/conversations/$id/read');
  }

  /// Returns the stored message. The status is "failed" when the provider refused it, with the reason in [ConversationMessage.error].
  Future<ConversationMessage> reply(String id, String body) async {
    final data = await _http
        .post('/v1/conversations/$id/messages', body: {'body': body});
    return ConversationMessage.fromJson(crmMap(data));
  }

  Future<ConversationMessage> addNote(String id, String body) async {
    final data =
        await _http.post('/v1/conversations/$id/notes', body: {'body': body});
    return ConversationMessage.fromJson(crmMap(data));
  }

  Future<Conversation> setStatus(String id, {required String status}) async {
    final data =
        await _http.patch('/v1/conversations/$id', body: {'status': status});
    return Conversation.fromJson(crmMap(data));
  }
}

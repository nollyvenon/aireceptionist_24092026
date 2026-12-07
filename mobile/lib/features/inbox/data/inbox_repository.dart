import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';

/// The inbox: conversation lists and threads (cached for offline use), and replies, notes and
/// assignment (sent straight to the server).
class InboxRepository {
  InboxRepository({required ApiClient api, required CachedReader reader})
      : _api = api,
        _reader = reader;

  final ApiClient _api;
  final CachedReader _reader;

  Future<CachedResult<Page<Conversation>>> listConversations({
    required int page,
    required int pageSize,
    String? status,
    String? queue,
    bool? unreadOnly,
  }) {
    final query = <String, dynamic>{
      'page': page,
      'page_size': pageSize,
      'status': status,
      'queue': queue,
      'unread_only': unreadOnly == true ? 'true' : null,
    };
    return _reader.read(
      key: cacheKey('/v1/conversations', query),
      fetch: () async => (await _api.get<Object?>('/v1/conversations', queryParameters: _withoutNulls(query))).data,
      parse: (json) => Page.fromJson(json, Conversation.fromJson),
    );
  }

  Future<CachedResult<ConversationDetail>> getConversation(String id) {
    return _reader.read(
      key: cacheKey('/v1/conversations/$id'),
      fetch: () async => (await _api.get<Object?>('/v1/conversations/$id')).data,
      parse: (json) => ConversationDetail.fromJson(asJsonMap(json)),
    );
  }

  /// Marks the thread read. Reading needs no write role, so every signed-in member may do it.
  Future<Conversation> markRead(String id) {
    return _conversationAction(() => _api.post<Object?>('/v1/conversations/$id/read'));
  }

  /// Sends a reply on the conversation's channel. The backend refuses it when the channel is blocked.
  Future<Message> reply(String id, {required String body, String? subject}) {
    return guardedCall(() async {
      final response = await _api.post<Object?>(
        '/v1/conversations/$id/messages',
        data: {'body': body, if (subject != null && subject.isNotEmpty) 'subject': subject},
      );
      return Message.fromJson(asJsonMap(response.data));
    });
  }

  Future<Message> addNote(String id, String body) {
    return guardedCall(() async {
      final response = await _api.post<Object?>('/v1/conversations/$id/notes', data: {'body': body});
      return Message.fromJson(asJsonMap(response.data));
    });
  }

  /// Changes status or priority, or assigns the conversation. Pass [unassign] to clear the assignee.
  Future<Conversation> update(
    String id, {
    String? status,
    String? priority,
    String? assigneeId,
    bool unassign = false,
  }) {
    return _conversationAction(() {
      final body = <String, dynamic>{
        if (status != null) 'status': status,
        if (priority != null) 'priority': priority,
        if (assigneeId != null) 'assignee_id': assigneeId,
        if (unassign) 'assignee_id': null,
      };
      return _api.patch<Object?>('/v1/conversations/$id', data: body);
    });
  }

  Future<Conversation> _conversationAction(Future<Response<Object?>> Function() request) {
    return guardedCall(() async {
      final response = await request();
      return Conversation.fromJson(asJsonMap(response.data));
    });
  }
}

Map<String, dynamic> _withoutNulls(Map<String, dynamic> source) {
  return {for (final entry in source.entries) if (entry.value != null) entry.key: entry.value};
}

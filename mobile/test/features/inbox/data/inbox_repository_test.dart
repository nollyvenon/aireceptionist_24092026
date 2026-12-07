import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/inbox/data/inbox_repository.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _conversationJson({String id = 'cv-1'}) {
  return {
    'id': id,
    'contact_id': 'ct-1',
    'contact_name': 'Grace Hopper',
    'channel': 'sms',
    'status': 'open',
    'priority': 'high',
    'unread_count': 2,
    'assignee_id': null,
    'last_message_at': '2026-12-04T09:30:00',
  };
}

Map<String, dynamic> _messageJson({String id = 'm-1', String direction = 'inbound'}) {
  return {
    'id': id,
    'direction': direction,
    'channel': 'sms',
    'status': 'delivered',
    'body': 'Can you call me back?',
    'subject': null,
    'error': null,
    'created_at': '2026-12-04T09:29:00Z',
  };
}

InboxRepository _repository(FakeAdapter adapter, {MemoryReadCache? cache}) {
  return InboxRepository(api: apiFor(adapter), reader: CachedReader(cache: cache ?? MemoryReadCache()));
}

void main() {
  group('InboxRepository reads', () {
    test('listConversations sends the queue and sends unread_only only when it is true', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_conversationJson()]}),
      );
      final repository = _repository(adapter);

      final result = await repository.listConversations(page: 1, pageSize: 20, queue: 'mine', unreadOnly: true);
      await repository.listConversations(page: 1, pageSize: 20, unreadOnly: false);

      expect(adapter.requests[0].queryParameters, {
        'page': 1,
        'page_size': 20,
        'queue': 'mine',
        'unread_only': 'true',
      });
      expect(adapter.requests[1].queryParameters, {'page': 1, 'page_size': 20});
      expect(result.data.items.single.contactName, 'Grace Hopper');
    });

    test('listConversations shows the saved copy offline', () async {
      var online = true;
      final cache = MemoryReadCache();
      final adapter = FakeAdapter(
        (options) => online
            ? jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_conversationJson()]})
            : unreachable(options),
      );
      final repository = _repository(adapter, cache: cache);
      await repository.listConversations(page: 1, pageSize: 20);
      online = false;

      final result = await repository.listConversations(page: 1, pageSize: 20);

      expect(result.fromCache, isTrue);
      expect(result.data.items.single.unreadCount, 2);
    });

    test('getConversation parses the thread with its messages', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({
          ..._conversationJson(id: 'cv-9'),
          'messages': [
            _messageJson(),
            _messageJson(id: 'm-2', direction: 'note'),
          ],
        }),
      );

      final result = await _repository(adapter).getConversation('cv-9');

      expect(adapter.requests.single.path, '/v1/conversations/cv-9');
      expect(result.data.conversation.id, 'cv-9');
      expect(result.data.messages.first.isInbound, isTrue);
      expect(result.data.messages.last.isNote, isTrue);
    });
  });

  group('InboxRepository changes', () {
    test('markRead posts to the read endpoint and returns the conversation', () async {
      final adapter = FakeAdapter((_) => jsonReply({..._conversationJson(), 'unread_count': 0}));

      final conversation = await _repository(adapter).markRead('cv-1');

      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.path, '/v1/conversations/cv-1/read');
      expect(conversation.unreadCount, 0);
    });

    test('reply sends the body and a subject only when one was written', () async {
      final adapter = FakeAdapter((_) => jsonReply(_messageJson(direction: 'outbound'), status: 201));
      final repository = _repository(adapter);

      await repository.reply('cv-1', body: 'On my way', subject: 'Re: visit');
      await repository.reply('cv-1', body: 'On my way', subject: '');

      expect(adapter.requests[0].path, '/v1/conversations/cv-1/messages');
      expect(adapter.requests[0].data, {'body': 'On my way', 'subject': 'Re: visit'});
      expect(adapter.requests[1].data, {'body': 'On my way'});
    });

    test('a reply to a blocked channel is refused with the server message', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'detail': 'This contact has opted out of SMS'}, status: 409),
      );

      await expectLater(
        _repository(adapter).reply('cv-1', body: 'Hi'),
        throwsA(
          isA<ApiFailure>()
              .having((failure) => failure.kind, 'kind', ApiFailureKind.conflict)
              .having((failure) => failure.message, 'message', 'This contact has opted out of SMS'),
        ),
      );
    });

    test('addNote posts the note body', () async {
      final adapter = FakeAdapter((_) => jsonReply(_messageJson(id: 'm-3', direction: 'note'), status: 201));

      final note = await _repository(adapter).addNote('cv-1', 'Follow up Monday');

      expect(adapter.requests.single.path, '/v1/conversations/cv-1/notes');
      expect(adapter.requests.single.data, {'body': 'Follow up Monday'});
      expect(note.isNote, isTrue);
    });

    test('update sends only the fields that change', () async {
      final adapter = FakeAdapter((_) => jsonReply(_conversationJson()));
      final repository = _repository(adapter);

      await repository.update('cv-1', status: 'closed', priority: 'low', assigneeId: 'u-2');
      await repository.update('cv-1', unassign: true);

      expect(adapter.requests[0].method, 'PATCH');
      expect(adapter.requests[0].data, {'status': 'closed', 'priority': 'low', 'assignee_id': 'u-2'});
      expect(adapter.requests[1].data, {'assignee_id': null});
    });
  });

  group('Inbox models', () {
    test('a high priority open conversation is flagged for the list', () {
      final conversation = Conversation.fromJson(_conversationJson());

      expect(conversation.isHighPriority, isTrue);
      expect(conversation.isOpen, isTrue);
      expect(conversation.lastMessageAt, isNotNull);
    });

    test('missing priority and contact name fall back to normal and empty', () {
      final conversation = Conversation.fromJson({
        ..._conversationJson(),
        'priority': null,
        'contact_name': null,
      });

      expect(conversation.priority, 'normal');
      expect(conversation.isHighPriority, isFalse);
      expect(conversation.contactName, '');
    });

    test('the queues carry the values the backend expects', () {
      expect(InboxQueue.all.apiValue, 'all');
      expect(InboxQueue.unassigned.apiValue, 'unassigned');
      expect(InboxQueue.mine.label, 'Mine');
    });
  });
}

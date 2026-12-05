import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/auth/data/app_user.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/conversation_screen.dart';

import '../../../support/fakes.dart';

const _signedIn = AppUser(id: 'u-1', email: 'ada@example.com', role: AppRole.manager, isActive: true);

Map<String, dynamic> _conversation({
  String status = 'open',
  String priority = 'normal',
  String? assigneeId,
  String channel = 'sms',
  int unread = 2,
}) {
  return {
    'id': 'cv-1',
    'contact_id': 'ct-1',
    'contact_name': 'Grace Hopper',
    'channel': channel,
    'status': status,
    'priority': priority,
    'unread_count': unread,
    'assignee_id': assigneeId,
    'last_message_at': '2026-12-04T09:30:00Z',
  };
}

Map<String, dynamic> _message(String id, String direction, {String body = 'Hello'}) {
  return {
    'id': id,
    'direction': direction,
    'channel': 'sms',
    'status': 'delivered',
    'body': body,
    'subject': null,
    'error': null,
    'created_at': '2026-12-04T09:29:00Z',
  };
}

Map<String, dynamic> _detail({
  String status = 'open',
  String priority = 'normal',
  String? assigneeId,
  String channel = 'sms',
  int unread = 2,
}) {
  return {
    ..._conversation(status: status, priority: priority, assigneeId: assigneeId, channel: channel, unread: unread),
    'messages': [
      _message('m-1', 'inbound', body: 'Can you call me back?'),
      _message('m-2', 'outbound', body: 'Yes, calling now'),
      _message('m-3', 'note', body: 'Chase the quote'),
    ],
  };
}

/// Answers one conversation the way the backend does. Writes answer with the record as it now stands.
FakeAdapter _thread({
  Map<String, dynamic>? detail,
  bool sendFails = false,
  bool detailFails = false,
}) {
  return FakeAdapter((options) {
    final path = options.path;
    if (path == '/v1/conversations/cv-1' && options.method == 'GET') {
      return detailFails ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(detail ?? _detail());
    }
    if (path == '/v1/conversations/cv-1/read') {
      return jsonReply(_conversation(unread: 0));
    }
    if (path == '/v1/conversations/cv-1/messages') {
      return sendFails
          ? jsonReply({'detail': 'This contact has opted out of SMS'}, status: 409)
          : jsonReply(_message('m-9', 'outbound', body: 'On my way'), status: 201);
    }
    if (path == '/v1/conversations/cv-1/notes') {
      return jsonReply(_message('m-8', 'note', body: 'Chase the quote'), status: 201);
    }
    if (path == '/v1/conversations/cv-1' && options.method == 'PATCH') {
      return jsonReply(_conversation(status: 'closed', assigneeId: 'u-1'));
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

Widget _app(ApiClient api, {AppRole role = AppRole.manager, MemoryReadCache? cache}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
      currentRoleProvider.overrideWithValue(role),
      currentUserProvider.overrideWith((ref) => Future.value(const CachedResult<AppUser>(data: _signedIn))),
    ],
    child: const MaterialApp(home: ConversationScreen(conversationId: 'cv-1')),
  );
}

void main() {
  group('ConversationScreen thread', () {
    testWidgets('shows inbound, outbound and internal note messages', (tester) async {
      await tester.pumpWidget(_app(apiFor(_thread())));
      await tester.pumpAndSettle();

      expect(find.text('Grace Hopper'), findsOneWidget);
      expect(find.byKey(const Key('message-m-1')), findsOneWidget);
      expect(find.byKey(const Key('message-m-2')), findsOneWidget);
      expect(find.byKey(const Key('message-m-3')), findsOneWidget);
      expect(find.textContaining('Internal note ·'), findsOneWidget);
      expect(find.text('Can you call me back?'), findsOneWidget);
    });

    testWidgets('marks the thread read when it is opened', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(
        adapter.requests.any((request) => request.method == 'POST' && request.path == '/v1/conversations/cv-1/read'),
        isTrue,
      );
    });

    testWidgets('sends a reply and clears the box', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('reply-body')), 'On my way');
      await tester.tap(find.byKey(const Key('send-reply')));
      await tester.pumpAndSettle();

      final post = adapter.requests.singleWhere((request) => request.path == '/v1/conversations/cv-1/messages');
      expect(post.data, {'body': 'On my way'});
      expect(find.text('Message sent.'), findsOneWidget);
      expect(find.text('On my way'), findsNothing);
    });

    testWidgets('saves an internal note instead of replying when note mode is on', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('note-mode')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('reply-body')), 'Chase the quote');
      await tester.tap(find.byKey(const Key('send-reply')));
      await tester.pumpAndSettle();

      final post = adapter.requests.singleWhere((request) => request.path == '/v1/conversations/cv-1/notes');
      expect(post.data, {'body': 'Chase the quote'});
      expect(find.text('Note saved.'), findsOneWidget);
    });

    testWidgets('does not send an empty reply', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('reply-body')), '   ');
      await tester.tap(find.byKey(const Key('send-reply')));
      await tester.pumpAndSettle();

      expect(adapter.requests.where((request) => request.path == '/v1/conversations/cv-1/messages'), isEmpty);
    });

    testWidgets('shows the refusal when the channel is blocked', (tester) async {
      await tester.pumpWidget(_app(apiFor(_thread(sendFails: true))));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('reply-body')), 'Hello');
      await tester.tap(find.byKey(const Key('send-reply')));
      await tester.pumpAndSettle();

      expect(find.text('This contact has opted out of SMS'), findsOneWidget);
    });

    testWidgets('asks for a subject on email replies', (tester) async {
      await tester.pumpWidget(_app(apiFor(_thread(detail: _detail(channel: 'email')))));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('reply-subject')), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the thread cannot load', (tester) async {
      final adapter = _thread(detailFails: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('The server could not complete this request. Try again shortly.'), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(
        adapter.requests.where((request) => request.method == 'GET' && request.path == '/v1/conversations/cv-1'),
        hasLength(2),
      );
    });
  });

  group('ConversationScreen actions', () {
    testWidgets('assigns the conversation to the signed-in user from the menu', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('conversation-actions')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Assign to me'));
      await tester.pumpAndSettle();

      final patch = adapter.requests.singleWhere((request) => request.method == 'PATCH');
      expect(patch.data, {'assignee_id': 'u-1'});
      expect(find.text('Assigned to you.'), findsOneWidget);
    });

    testWidgets('closes the conversation from the menu', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('conversation-actions')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Close conversation'));
      await tester.pumpAndSettle();

      final patch = adapter.requests.singleWhere((request) => request.method == 'PATCH');
      expect(patch.data, {'status': 'closed'});
      expect(find.text('Conversation closed.'), findsOneWidget);
    });

    testWidgets('offers unassign, high priority and reopen for an assigned, closed, high priority thread', (tester) async {
      final adapter = _thread(detail: _detail(status: 'closed', priority: 'high', assigneeId: 'u-2'));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('conversation-actions')));
      await tester.pumpAndSettle();

      expect(find.text('Assign to me'), findsOneWidget);
      expect(find.text('Unassign'), findsOneWidget);
      expect(find.text('Set normal priority'), findsOneWidget);
      expect(find.text('Reopen conversation'), findsOneWidget);
    });

    testWidgets('marks a normal thread high priority from the menu', (tester) async {
      final adapter = _thread();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('conversation-actions')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Mark high priority'));
      await tester.pumpAndSettle();

      final patch = adapter.requests.singleWhere((request) => request.method == 'PATCH');
      expect(patch.data, {'priority': 'high'});
      expect(find.text('Marked high priority.'), findsOneWidget);
    });

    testWidgets('a role that may only view gets no actions and a read-only notice', (tester) async {
      await tester.pumpWidget(_app(apiFor(_thread()), role: AppRole.viewer));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('conversation-actions')), findsNothing);
      expect(find.byKey(const Key('composer-notice')), findsOneWidget);
      expect(find.text('Your role can read this conversation but not reply to it.'), findsOneWidget);
    });

    testWidgets('a closed thread asks to be reopened before it takes a reply', (tester) async {
      await tester.pumpWidget(_app(apiFor(_thread(detail: _detail(status: 'closed')))));
      await tester.pumpAndSettle();

      expect(find.text('This conversation is closed. Reopen it from the menu to reply.'), findsOneWidget);
      expect(find.byKey(const Key('send-reply')), findsNothing);
    });
  });
}

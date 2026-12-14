import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/conversation_screen.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/inbox_screen.dart';

import 'crm_test_support.dart';

Map<String, dynamic> _conversation(String id,
        {String name = 'Alice Smith',
        String status = 'open',
        int unread = 0}) =>
    {
      'id': id,
      'contact_id': 'contact-$id',
      'contact_name': name,
      'channel': 'sms',
      'status': status,
      'priority': 'normal',
      'assignee_id': null,
      'unread_count': unread,
      'last_message_at': '2026-12-01T10:00:00',
    };

Map<String, dynamic> _thread(String id, {String status = 'open'}) => {
      ..._conversation(id, status: status),
      'messages': [
        {
          'id': 'm1',
          'direction': 'inbound',
          'channel': 'sms',
          'status': 'received',
          'body': 'Hello there',
          'error': null,
          'created_at': '2026-12-01T10:00:00',
        },
      ],
    };

List<GoRoute> get _threadRoutes => [
      GoRoute(
        path: '/inbox/:id',
        builder: (context, state) =>
            ConversationScreen(conversationId: state.pathParameters['id']!),
      ),
    ];

void main() {
  testWidgets('list renders each conversation with its unread count',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/conversations'] = pageOf([
        _conversation('c1', unread: 3),
        _conversation('c2', name: 'Bob Jones', status: 'closed'),
      ]);

    await tester.pumpWidget(crmTestApp(http: http, home: const InboxScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Alice Smith'), findsOneWidget);
    expect(find.text('Bob Jones'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);
    expect(textContaining('closed'), findsOneWidget);
    expect(
        http.queryFor('GET /v1/conversations'), containsPair('page_size', 100));
  });

  testWidgets('empty state shows when there are no conversations',
      (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/conversations'] = pageOf([]);

    await tester.pumpWidget(crmTestApp(http: http, home: const InboxScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No conversations yet.'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/conversations'] =
          const CrmException('Conversations are unavailable right now.');

    await tester.pumpWidget(crmTestApp(http: http, home: const InboxScreen()));
    await tester.pumpAndSettle();

    expect(
        find.text('Conversations are unavailable right now.'), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
  });

  testWidgets('changing the queue requests that queue from the server',
      (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/conversations'] = pageOf([]);

    await tester.pumpWidget(crmTestApp(http: http, home: const InboxScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Unassigned').last);
    await tester.pumpAndSettle();

    expect(http.queryFor('GET /v1/conversations'),
        containsPair('queue', 'unassigned'));
  });

  testWidgets('opening a conversation marks it read and a reply is sent',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/conversations'] =
          pageOf([_conversation('c1', unread: 1)])
      ..responses['GET /v1/conversations/c1'] = _thread('c1')
      ..responses['POST /v1/conversations/c1/read'] = _conversation('c1')
      ..responses['POST /v1/conversations/c1/messages'] = {
        'id': 'm2',
        'direction': 'outbound',
        'channel': 'sms',
        'status': 'sent',
        'body': 'Thanks!',
        'error': null,
        'created_at': '2026-12-01T10:05:00',
      };

    await tester.pumpWidget(
      crmTestApp(http: http, home: const InboxScreen(), routes: _threadRoutes),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('conversation-c1')));
    await tester.pumpAndSettle();

    expect(http.wasCalled('POST /v1/conversations/c1/read'), isTrue);
    expect(find.text('Hello there'), findsOneWidget);

    await tester.enterText(find.byKey(const Key('reply-field')), 'Thanks!');
    await tester.tap(find.byKey(const Key('send-reply')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/conversations/c1/messages'),
        {'body': 'Thanks!'});
    expect(find.text('Message sent.'), findsOneWidget);
  });

  testWidgets('viewers see the thread but no reply, note or status actions',
      (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/conversations'] = pageOf([_conversation('c1')])
      ..responses['GET /v1/conversations/c1'] = _thread('c1')
      ..responses['POST /v1/conversations/c1/read'] = _conversation('c1');

    await tester.pumpWidget(
      crmTestApp(http: http, home: const InboxScreen(), routes: _threadRoutes),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('conversation-c1')));
    await tester.pumpAndSettle();

    expect(find.text('Hello there'), findsOneWidget);
    expect(find.byKey(const Key('reply-field')), findsNothing);
    expect(find.text('Close conversation'), findsNothing);
  });

  testWidgets('closing a conversation patches its status', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/conversations'] = pageOf([_conversation('c1')])
      ..responses['GET /v1/conversations/c1'] = _thread('c1')
      ..responses['POST /v1/conversations/c1/read'] = _conversation('c1')
      ..responses['PATCH /v1/conversations/c1'] =
          _conversation('c1', status: 'closed');

    await tester.pumpWidget(
      crmTestApp(http: http, home: const InboxScreen(), routes: _threadRoutes),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('conversation-c1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Close conversation'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('PATCH /v1/conversations/c1'), {'status': 'closed'});
    expect(find.text('Conversation closed.'), findsOneWidget);
  });
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/inbox_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _conversationJson(String id, {String name = 'Grace Hopper', int unread = 2, String priority = 'normal'}) {
  return {
    'id': id,
    'contact_id': 'ct-$id',
    'contact_name': name,
    'channel': 'sms',
    'status': 'open',
    'priority': priority,
    'unread_count': unread,
    'assignee_id': null,
    'last_message_at': '2026-12-04T09:30:00Z',
  };
}

Map<String, dynamic> _page(List<Map<String, dynamic>> items) {
  return {'total': items.length, 'page': 1, 'page_size': 20, 'items': items};
}

GoRouter _router() {
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const InboxScreen()),
      GoRoute(path: '/inbox/:id', builder: (context, state) => Text('Thread ${state.pathParameters['id']}')),
    ],
  );
}

Widget _app(ApiClient api, {MemoryReadCache? cache}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
    ],
    child: MaterialApp.router(routerConfig: _router()),
  );
}

void main() {
  group('InboxScreen', () {
    testWidgets('lists conversations with unread counts and priority, and opens one on tap', (tester) async {
      final adapter = FakeAdapter(
        (_) => jsonReply(
          _page([
            _conversationJson('cv-1', priority: 'high'),
            _conversationJson('cv-2', name: '', unread: 0),
          ]),
        ),
      );

      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('conversation-cv-1')), findsOneWidget);
      expect(find.text('Grace Hopper'), findsOneWidget);
      expect(find.byKey(const Key('unread-cv-1')), findsOneWidget);
      expect(find.byKey(const Key('unread-cv-2')), findsNothing);
      expect(find.textContaining('High priority'), findsOneWidget);
      expect(find.text('Unknown contact'), findsOneWidget);

      await tester.tap(find.byKey(const Key('conversation-cv-1')));
      await tester.pumpAndSettle();

      expect(find.text('Thread cv-1'), findsOneWidget);
    });

    testWidgets('shows only the chosen queue', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('inbox-queue-mine')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['queue'], 'mine');
    });

    testWidgets('switches between open and closed conversations', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('inbox-status-closed')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['status'], 'closed');
    });

    testWidgets('limits the list to unread conversations when the filter is on', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('inbox-unread-only')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['unread_only'], 'true');
    });

    testWidgets('says so when the view has no conversations', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('No conversations in this view.'), findsOneWidget);
    });

    testWidgets('shows the saved list with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter(
        (options) => online ? jsonReply(_page([_conversationJson('cv-1')])) : unreachable(options),
      );
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.byKey(const Key('conversation-cv-1')), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the inbox cannot load', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'boom'}, status: 500));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(adapter.requests, hasLength(2));
    });
  });
}

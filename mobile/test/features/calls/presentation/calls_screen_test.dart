import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _callJson(String id, {String direction = 'inbound', String status = 'completed'}) {
  return {
    'id': id,
    'from_number': '+15550001',
    'to_number': '+15550002',
    'direction': direction,
    'status': status,
    'duration_seconds': 125,
    'appointment_scheduled': false,
    'started_at': '2026-12-04T09:30:00Z',
    'created_at': '2026-12-04T09:30:00Z',
  };
}

Map<String, dynamic> _page(List<Map<String, dynamic>> items, {int total = 0, int pageSize = 20, int page = 1}) {
  return {'total': total == 0 ? items.length : total, 'page': page, 'page_size': pageSize, 'items': items};
}

GoRouter _router() {
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const CallsScreen()),
      GoRoute(path: '/calls/new', builder: (context, state) => const Text('New call form')),
      GoRoute(path: '/calls/:id', builder: (context, state) => Text('Call ${state.pathParameters['id']}')),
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
  group('CallsScreen', () {
    testWidgets('lists calls and marks the one still ringing as live', (tester) async {
      final adapter = FakeAdapter(
        (_) => jsonReply(
          _page([
            _callJson('call-1'),
            _callJson('call-2', direction: 'outbound', status: 'ringing'),
          ]),
        ),
      );

      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('call-call-1')), findsOneWidget);
      expect(find.byKey(const Key('call-call-2')), findsOneWidget);
      expect(find.text('Live'), findsOneWidget);
      expect(find.textContaining('Ringing · 2:05'), findsOneWidget);
    });

    testWidgets('asks the server only for the status that was chosen', (tester) async {
      final adapter = FakeAdapter(
        (options) => jsonReply(
          _page(
            options.queryParameters['status'] == 'missed'
                ? [_callJson('call-9', status: 'missed')]
                : [_callJson('call-1')],
          ),
        ),
      );
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('call-filter-missed')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['status'], 'missed');
      expect(find.byKey(const Key('call-call-9')), findsOneWidget);
      expect(find.byKey(const Key('call-call-1')), findsNothing);
    });

    testWidgets('says so when there are no calls', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));

      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('No calls yet.'), findsOneWidget);
    });

    testWidgets('shows the saved calls with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter(
        (options) => online ? jsonReply(_page([_callJson('call-1')])) : unreachable(options),
      );
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.byKey(const Key('call-call-1')), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the list cannot load', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'boom'}, status: 500));

      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(adapter.requests, hasLength(2));
    });

    testWidgets('loads the next page from the Load more button', (tester) async {
      final adapter = FakeAdapter((options) {
        final page = options.queryParameters['page'] as int;
        return jsonReply(
          page == 1
              ? _page([_callJson('call-1'), _callJson('call-2')], total: 3, pageSize: 2, page: 1)
              : _page([_callJson('call-3')], total: 3, pageSize: 2, page: 2),
        );
      });
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('load-more')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('call-call-3')), findsOneWidget);
      expect(find.byKey(const Key('load-more')), findsNothing);
    });

    testWidgets('opens a call when its row is tapped', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([_callJson('call-1')])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('call-call-1')));
      await tester.pumpAndSettle();

      expect(find.text('Call call-1'), findsOneWidget);
    });

    testWidgets('the call button opens the outbound call form', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('start-call-button')));
      await tester.pumpAndSettle();

      expect(find.text('New call form'), findsOneWidget);
    });
  });
}

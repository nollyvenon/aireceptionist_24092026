import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/deals/presentation/screens/deal_detail_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _dealJson({String status = 'open', String? lostReason}) {
  return {
    'id': 'deal-1',
    'pipeline_id': 'pl-1',
    'title': 'Website rebuild',
    'stage_key': 'proposal',
    'currency': 'USD',
    'probability': 50,
    'status': status,
    'stage_history': [
      {'from': 'qualify', 'to': 'proposal', 'at': '2026-12-03T10:00:00Z'},
    ],
    'amount': 1200.5,
    'lost_reason': lostReason,
    'contact_id': null,
    'company_id': null,
    'expected_close_date': '2026-12-31',
    'closed_at': null,
    'created_at': '2026-12-01T09:00:00Z',
  };
}

Map<String, dynamic> _pipelineJson() {
  return {
    'id': 'pl-1',
    'name': 'Sales',
    'stages': [
      {'key': 'qualify', 'name': 'Qualify', 'probability': 20},
      {'key': 'proposal', 'name': 'Proposal', 'probability': 50},
      {'key': 'won', 'name': 'Won', 'probability': 100},
    ],
  };
}

/// Answers the deal routes the way the backend does. Changes answer with the deal as it now stands.
ResponseBody _dealReply(
  RequestOptions options, {
  Map<String, dynamic>? deal,
  bool detailFails = false,
  bool writeRefused = false,
}) {
  final path = options.path;
  final method = options.method;
  if (path == '/v1/pipelines' && method == 'GET') {
    return jsonReply([_pipelineJson()]);
  }
  if (path == '/v1/deals/deal-1' && method == 'GET') {
    return detailFails ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(deal ?? _dealJson());
  }
  if (path == '/v1/deals/deal-1/stage' || path == '/v1/deals/deal-1/won' || path == '/v1/deals/deal-1/lost') {
    return writeRefused
        ? jsonReply({'detail': 'This deal is locked by another change.'}, status: 409)
        : jsonReply(deal ?? _dealJson());
  }
  if (path == '/v1/deals/deal-1' && method == 'DELETE') {
    return ResponseBody.fromString('', 204);
  }
  return jsonReply({'detail': 'unexpected'}, status: 500);
}

FakeAdapter _dealServer({Map<String, dynamic>? deal, bool detailFails = false, bool writeRefused = false}) {
  return FakeAdapter(
    (options) => _dealReply(options, deal: deal, detailFails: detailFails, writeRefused: writeRefused),
  );
}

Widget _app(ApiClient api, {AppRole role = AppRole.manager, MemoryReadCache? cache}) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const DealDetailScreen(dealId: 'deal-1')),
      GoRoute(path: '/deals', builder: (context, state) => const Text('Deals list')),
    ],
  );
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
      currentRoleProvider.overrideWithValue(role),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

/// The detail screen is a lazily built ListView, so a control near the bottom (such as delete) is not in the
/// tree until it is scrolled into the build range. Scroll until the key exists, then bring it on screen.
Future<void> _tapInPage(WidgetTester tester, Key key) async {
  final target = find.byKey(key);
  await tester.scrollUntilVisible(target, 200, scrollable: find.byType(Scrollable).first);
  await tester.ensureVisible(target);
  await tester.tap(target);
  await tester.pumpAndSettle();
}

List<RequestOptions> _requests(FakeAdapter adapter, String method, String path) {
  return adapter.requests.where((request) => request.method == method && request.path == path).toList();
}

void main() {
  group('DealDetailScreen', () {
    testWidgets('shows the figures, the stage names and the stage history', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(tester.widget<Text>(find.byKey(const Key('deal-title'))).data, 'Website rebuild');
      expect(tester.widget<Text>(find.byKey(const Key('deal-status'))).data, 'Open');
      expect(tester.widget<Text>(find.byKey(const Key('deal-amount'))).data, 'USD 1200.50');
      expect(find.text('50%'), findsOneWidget);
      expect(find.text('31 Dec 2026'), findsOneWidget);
      expect(find.text('Qualify → Proposal'), findsOneWidget);
    });

    testWidgets('moves the deal to another stage and says so', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('stage-won'));

      expect(_requests(adapter, 'POST', '/v1/deals/deal-1/stage').single.data, {'stage_key': 'won'});
      expect(find.text('Moved to Won.'), findsOneWidget);
    });

    testWidgets('marks the deal as won once the change is confirmed', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('mark-won'));
      expect(find.text('Mark as won?'), findsOneWidget);
      await tester.tap(find.text('Mark won'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'POST', '/v1/deals/deal-1/won'), hasLength(1));
      expect(find.text('Deal marked as won.'), findsOneWidget);
    });

    testWidgets('marks the deal as lost with the reason given', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('mark-lost'));
      await tester.enterText(find.byKey(const Key('lost-reason-field')), '  Price too high ');
      await tester.tap(find.byKey(const Key('confirm-lost')));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'POST', '/v1/deals/deal-1/lost').single.data, {'reason': 'Price too high'});
      expect(find.text('Deal marked as lost.'), findsOneWidget);
    });

    testWidgets('asks for a reason before a deal is marked lost', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('mark-lost'));
      await tester.tap(find.byKey(const Key('confirm-lost')));
      await tester.pumpAndSettle();

      expect(find.text('Give a reason'), findsOneWidget);
      expect(_requests(adapter, 'POST', '/v1/deals/deal-1/lost'), isEmpty);
    });

    testWidgets('deletes the deal after confirmation and returns to the list', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('delete-deal'));
      expect(find.text('Delete this deal?'), findsOneWidget);
      await tester.tap(find.text('Delete'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'DELETE', '/v1/deals/deal-1'), hasLength(1));
      expect(find.text('Deals list'), findsOneWidget);
    });

    testWidgets('a lost deal offers no stage moves and shows why it was lost', (tester) async {
      final adapter = _dealServer(deal: _dealJson(status: 'lost', lostReason: 'Went with a competitor'));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('stage-won')), findsNothing);
      expect(find.byKey(const Key('mark-won')), findsNothing);
      expect(find.byKey(const Key('mark-lost')), findsNothing);
      expect(find.text('Lost because'), findsOneWidget);
      expect(find.text('Went with a competitor'), findsOneWidget);
      expect(find.byKey(const Key('delete-deal')), findsOneWidget);
    });

    testWidgets('a role that may only view sees no deal actions', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter), role: AppRole.viewer));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('stage-won')), findsNothing);
      expect(find.byKey(const Key('mark-won')), findsNothing);
      expect(find.byKey(const Key('delete-deal')), findsNothing);
    });

    testWidgets('shows the reason when the server refuses a change', (tester) async {
      final adapter = _dealServer(writeRefused: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('stage-won'));

      expect(find.text('This deal is locked by another change.'), findsOneWidget);
    });

    testWidgets('refresh asks the server for the deal again', (tester) async {
      final adapter = _dealServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('refresh-deal')));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'GET', '/v1/deals/deal-1'), hasLength(2));
    });

    testWidgets('shows the failure with a retry when the deal cannot load', (tester) async {
      final adapter = _dealServer(detailFails: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'GET', '/v1/deals/deal-1'), hasLength(2));
    });

    testWidgets('shows the saved deal with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter((options) => online ? _dealReply(options) : unreachable(options));
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.text('Website rebuild'), findsOneWidget);
    });
  });
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/leads_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _leadJson(String id, {String status = 'new'}) {
  return {
    'id': id,
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'email': 'ada@example.com',
    'phone': null,
    'company_name': 'Analytical',
    'source': 'web',
    'status': status,
    'owner_id': null,
    'contact_id': null,
    'score': 60,
    'score_override': null,
    'effective_score': 60,
    'score_factors': <Map<String, dynamic>>[],
    'created_at': '2026-12-04T09:30:00Z',
  };
}

Map<String, dynamic> _page(List<Map<String, dynamic>> items) {
  return {'total': items.length, 'page': 1, 'page_size': 20, 'items': items};
}

Widget _app(ApiClient api, {AppRole role = AppRole.manager}) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const LeadsScreen()),
      GoRoute(path: '/leads/new', builder: (context, state) => const Text('New lead form')),
      GoRoute(path: '/leads/:id', builder: (context, state) => Text('Lead ${state.pathParameters['id']}')),
    ],
  );
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
      currentRoleProvider.overrideWithValue(role),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

void main() {
  group('LeadsScreen', () {
    testWidgets('lists leads with their company, status and score, and opens one on tap', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([_leadJson('lead-1')])));

      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('Ada Lovelace'), findsOneWidget);
      expect(find.text('Analytical · New'), findsOneWidget);
      expect(find.byKey(const Key('lead-score-lead-1')), findsOneWidget);

      await tester.tap(find.byKey(const Key('lead-lead-1')));
      await tester.pumpAndSettle();

      expect(find.text('Lead lead-1'), findsOneWidget);
    });

    testWidgets('searches by the text submitted in the search box', (tester) async {
      final adapter = FakeAdapter((options) {
        final search = options.queryParameters['search'];
        return jsonReply(_page(search == 'ada' ? [_leadJson('lead-7')] : []));
      });
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('lead-search')), '  ada  ');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['search'], 'ada');
      expect(find.byKey(const Key('lead-lead-7')), findsOneWidget);
    });

    testWidgets('clears the search when the box is submitted empty', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([_leadJson('lead-1')])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('lead-search')), 'zzz');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('lead-search')), '   ');
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters.containsKey('search'), isFalse);
    });

    testWidgets('filters by status and asks the server for that status only', (tester) async {
      final adapter = FakeAdapter(
        (options) => jsonReply(
          _page(options.queryParameters['status'] == 'qualified' ? [_leadJson('lead-3', status: 'qualified')] : []),
        ),
      );
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('lead-filter-qualified')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['status'], 'qualified');
      expect(find.byKey(const Key('lead-lead-3')), findsOneWidget);
    });

    testWidgets('says so when no leads match', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('No leads match these filters.'), findsOneWidget);
    });

    testWidgets('offers new leads to a role that may write', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('new-lead-button')));
      await tester.pumpAndSettle();

      expect(find.text('New lead form'), findsOneWidget);
    });

    testWidgets('hides new leads from a role that may only view', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));
      await tester.pumpWidget(_app(apiFor(adapter), role: AppRole.viewer));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('new-lead-button')), findsNothing);
    });
  });
}

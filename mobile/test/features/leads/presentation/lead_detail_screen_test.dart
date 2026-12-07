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
import 'package:voicedesk_mobile/features/leads/presentation/screens/lead_detail_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _leadJson({
  String status = 'new',
  int? scoreOverride,
  String? contactId,
  List<Map<String, dynamic>> factors = const [],
}) {
  return {
    'id': 'lead-1',
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'email': 'ada@example.com',
    'phone': '+15550100',
    'company_name': 'Analytical',
    'source': 'web',
    'status': status,
    'owner_id': null,
    'contact_id': contactId,
    'score': 60,
    'score_override': scoreOverride,
    'effective_score': scoreOverride ?? 60,
    'score_factors': factors,
    'created_at': '2026-12-04T09:30:00Z',
  };
}

/// Answers the lead routes the way the backend does. Writes answer with the lead as it now stands.
ResponseBody _leadReply(
  RequestOptions options, {
  Map<String, dynamic>? lead,
  bool detailFails = false,
  bool writeRefused = false,
}) {
  final path = options.path;
  if (path == '/v1/leads/lead-1' && options.method == 'GET') {
    return detailFails ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(lead ?? _leadJson());
  }
  if (path == '/v1/leads/lead-1' && options.method == 'PATCH') {
    return writeRefused
        ? jsonReply({'detail': 'This lead is locked by another change.'}, status: 409)
        : jsonReply(lead ?? _leadJson());
  }
  if (path == '/v1/leads/lead-1/convert') {
    return jsonReply({'contact_id': 'ct-9'});
  }
  if (path == '/v1/leads/lead-1' && options.method == 'DELETE') {
    return ResponseBody.fromString('', 204);
  }
  return jsonReply({'detail': 'unexpected'}, status: 500);
}

FakeAdapter _leadServer({Map<String, dynamic>? lead, bool detailFails = false, bool writeRefused = false}) {
  return FakeAdapter(
    (options) => _leadReply(options, lead: lead, detailFails: detailFails, writeRefused: writeRefused),
  );
}

Widget _app(ApiClient api, {AppRole role = AppRole.manager, MemoryReadCache? cache}) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const LeadDetailScreen(leadId: 'lead-1')),
      GoRoute(path: '/leads', builder: (context, state) => const Text('Leads list')),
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

/// Scrolls the page until the control is on screen, then taps it.
Future<void> _tapInPage(WidgetTester tester, Key key) async {
  await tester.ensureVisible(find.byKey(key));
  await tester.tap(find.byKey(key));
  await tester.pumpAndSettle();
}

List<RequestOptions> _requests(FakeAdapter adapter, String method, String path) {
  return adapter.requests.where((request) => request.method == method && request.path == path).toList();
}

void main() {
  group('LeadDetailScreen', () {
    testWidgets('shows the contact details, the score and why it has that score', (tester) async {
      final adapter = _leadServer(
        lead: _leadJson(
          factors: [
            {'rule': 'Has an email address', 'points': 15},
          ],
        ),
      );
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(tester.widget<Text>(find.byKey(const Key('lead-name'))).data, 'Ada Lovelace');
      expect(tester.widget<Text>(find.byKey(const Key('lead-status'))).data, 'New');
      expect(find.text('ada@example.com'), findsOneWidget);
      expect(find.text('+15550100'), findsOneWidget);
      expect(find.text('Analytical'), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const Key('lead-effective-score'))).data, '60');
      expect(find.text('Why this score'), findsOneWidget);
      expect(find.text('Has an email address'), findsOneWidget);
      expect(find.text('+15'), findsOneWidget);
    });

    testWidgets('moves the lead to another status and says so', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('set-status-qualified'));

      expect(_requests(adapter, 'PATCH', '/v1/leads/lead-1').single.data, {'status': 'qualified'});
      expect(find.text('Status set to Qualified.'), findsOneWidget);
    });

    testWidgets('saves a score override entered in the dialog', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('edit-score-override'));
      await tester.enterText(find.byKey(const Key('score-override-field')), '75');
      await tester.tap(find.byKey(const Key('save-score-override')));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'PATCH', '/v1/leads/lead-1').single.data, {'score_override': 75});
      expect(find.text('Score override saved.'), findsOneWidget);
    });

    testWidgets('refuses a score outside 0 to 100 and sends nothing', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('edit-score-override'));
      await tester.enterText(find.byKey(const Key('score-override-field')), '150');
      await tester.tap(find.byKey(const Key('save-score-override')));
      await tester.pumpAndSettle();

      expect(find.text('Enter a whole number from 0 to 100'), findsOneWidget);
      expect(_requests(adapter, 'PATCH', '/v1/leads/lead-1'), isEmpty);
    });

    testWidgets('removes a score override and returns to the automatic score', (tester) async {
      final adapter = _leadServer(lead: _leadJson(scoreOverride: 40));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('edit-score-override'));
      await tester.tap(find.byKey(const Key('clear-score-override')));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'PATCH', '/v1/leads/lead-1').single.data, {'score_override': null});
      expect(find.text('Score override removed.'), findsOneWidget);
    });

    testWidgets('converts the lead to a contact once the change is confirmed', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('convert-lead'));
      expect(find.text('Convert to contact?'), findsOneWidget);
      await tester.tap(find.text('Convert'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'POST', '/v1/leads/lead-1/convert'), hasLength(1));
      expect(find.text('Converted to a contact.'), findsOneWidget);
    });

    testWidgets('does not convert the lead when the confirmation is cancelled', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('convert-lead'));
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'POST', '/v1/leads/lead-1/convert'), isEmpty);
    });

    testWidgets('deletes the lead after confirmation and returns to the list', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('delete-lead'));
      expect(find.text('Delete this lead?'), findsOneWidget);
      await tester.tap(find.text('Delete'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'DELETE', '/v1/leads/lead-1'), hasLength(1));
      expect(find.text('Leads list'), findsOneWidget);
    });

    testWidgets('a converted lead offers no status, score or conversion changes', (tester) async {
      final adapter = _leadServer(lead: _leadJson(status: 'converted', contactId: 'ct-9'));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('set-status-qualified')), findsNothing);
      expect(find.byKey(const Key('edit-score-override')), findsNothing);
      expect(find.byKey(const Key('convert-lead')), findsNothing);
      expect(find.byKey(const Key('delete-lead')), findsOneWidget);
    });

    testWidgets('a role that may only view gets no changes and no delete', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter), role: AppRole.viewer));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('set-status-qualified')), findsNothing);
      expect(find.byKey(const Key('convert-lead')), findsNothing);
      expect(find.byKey(const Key('delete-lead')), findsNothing);
    });

    testWidgets('a receptionist can change the lead but cannot delete it', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter), role: AppRole.receptionist));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('convert-lead')), findsOneWidget);
      expect(find.byKey(const Key('delete-lead')), findsNothing);
    });

    testWidgets('shows the reason when the server refuses a change', (tester) async {
      final adapter = _leadServer(writeRefused: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('set-status-qualified'));

      expect(find.text('This lead is locked by another change.'), findsOneWidget);
    });

    testWidgets('refresh asks the server for the lead again', (tester) async {
      final adapter = _leadServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('refresh-lead')));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'GET', '/v1/leads/lead-1'), hasLength(2));
    });

    testWidgets('shows the failure with a retry when the lead cannot load', (tester) async {
      final adapter = _leadServer(detailFails: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(_requests(adapter, 'GET', '/v1/leads/lead-1'), hasLength(2));
    });

    testWidgets('shows the saved lead with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter((options) => online ? _leadReply(options) : unreachable(options));
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.text('Ada Lovelace'), findsOneWidget);
    });
  });
}

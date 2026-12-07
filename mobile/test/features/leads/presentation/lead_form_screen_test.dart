import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/lead_form_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _createdLead() {
  return {
    'id': 'lead-9',
    'first_name': 'Grace',
    'last_name': null,
    'email': null,
    'phone': null,
    'company_name': null,
    'source': null,
    'status': 'new',
    'owner_id': null,
    'contact_id': null,
    'score': 0,
    'score_override': null,
    'effective_score': 0,
    'score_factors': <Map<String, dynamic>>[],
    'created_at': '2026-12-04T09:30:00Z',
  };
}

FakeAdapter _formServer({bool createRefused = false}) {
  return FakeAdapter((options) {
    if (options.method == 'POST' && options.path == '/v1/leads') {
      return createRefused
          ? jsonReply({'detail': 'A lead with this email already exists.'}, status: 409)
          : jsonReply(_createdLead(), status: 201);
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

Widget _app(ApiClient api) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const LeadFormScreen()),
      GoRoute(path: '/leads/:id', builder: (context, state) => Text('Lead ${state.pathParameters['id']}')),
    ],
  );
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

Future<void> _tapInPage(WidgetTester tester, Key key) async {
  await tester.ensureVisible(find.byKey(key));
  await tester.tap(find.byKey(key));
  await tester.pumpAndSettle();
}

List<RequestOptions> _posts(FakeAdapter adapter) {
  return adapter.requests.where((request) => request.method == 'POST' && request.path == '/v1/leads').toList();
}

void main() {
  group('LeadFormScreen', () {
    testWidgets('creates a lead from the trimmed fields and opens it', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('lead-first-name')), '  Grace ');
      await tester.enterText(find.byKey(const Key('lead-email')), 'grace@example.com');
      await tester.enterText(find.byKey(const Key('lead-company')), 'Navy');
      await _tapInPage(tester, const Key('save-lead-button'));

      final post = _posts(adapter).single;
      expect(post.data, {
        'first_name': 'Grace',
        'email': 'grace@example.com',
        'company_name': 'Navy',
      });
      expect(find.text('Lead lead-9'), findsOneWidget);
    });

    testWidgets('asks for a first name before saving', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('save-lead-button'));

      expect(find.text('Enter a first name'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('asks for an email address that contains an @ sign', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('lead-first-name')), 'Grace');
      await tester.enterText(find.byKey(const Key('lead-email')), 'grace.example.com');
      await _tapInPage(tester, const Key('save-lead-button'));

      expect(find.text('Enter a valid email address'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('shows the reason when the server refuses the lead', (tester) async {
      final adapter = _formServer(createRefused: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.enterText(find.byKey(const Key('lead-first-name')), 'Grace');
      await _tapInPage(tester, const Key('save-lead-button'));

      expect(find.text('A lead with this email already exists.'), findsOneWidget);
    });
  });
}

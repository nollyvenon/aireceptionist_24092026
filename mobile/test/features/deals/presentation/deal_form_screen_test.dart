import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/deals/presentation/screens/deal_form_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _pipeline(String id, String name, List<Map<String, dynamic>> stages) {
  return {'id': id, 'name': name, 'stages': stages};
}

/// Support is listed first so the form must find Sales, the pipeline it was opened for.
List<Map<String, dynamic>> _pipelines() {
  return [
    _pipeline('pl-2', 'Support', [
      {'key': 'triage', 'name': 'Triage', 'probability': 0},
    ]),
    _pipeline('pl-1', 'Sales', [
      {'key': 'qualify', 'name': 'Qualify', 'probability': 20},
      {'key': 'proposal', 'name': 'Proposal', 'probability': 50},
      {'key': 'won', 'name': 'Won', 'probability': 100},
    ]),
  ];
}

Map<String, dynamic> _createdDeal() {
  return {
    'id': 'd-9',
    'pipeline_id': 'pl-1',
    'title': 'Website rebuild',
    'stage_key': 'qualify',
    'currency': 'EUR',
    'probability': 20,
    'status': 'open',
    'stage_history': <Map<String, dynamic>>[],
    'amount': 1200.5,
    'lost_reason': null,
    'contact_id': null,
    'company_id': null,
    'expected_close_date': null,
    'closed_at': null,
    'created_at': '2026-12-04T09:30:00Z',
  };
}

ResponseBody _formReply(
  RequestOptions options, {
  required List<Map<String, dynamic>> pipelines,
  bool pipelinesFail = false,
  bool createRefused = false,
}) {
  if (options.method == 'GET' && options.path == '/v1/pipelines') {
    return pipelinesFail ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(pipelines);
  }
  if (options.method == 'POST' && options.path == '/v1/deals') {
    return createRefused
        ? jsonReply({'detail': 'This pipeline is archived.'}, status: 409)
        : jsonReply(_createdDeal(), status: 201);
  }
  return jsonReply({'detail': 'unexpected'}, status: 500);
}

FakeAdapter _formServer({
  List<Map<String, dynamic>>? pipelines,
  bool pipelinesFail = false,
  bool createRefused = false,
}) {
  return FakeAdapter(
    (options) => _formReply(
      options,
      pipelines: pipelines ?? _pipelines(),
      pipelinesFail: pipelinesFail,
      createRefused: createRefused,
    ),
  );
}

Widget _app(ApiClient api) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const DealFormScreen(pipelineId: 'pl-1')),
      GoRoute(path: '/deals/:id', builder: (context, state) => Text('Deal ${state.pathParameters['id']}')),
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

Future<void> _fill(
  WidgetTester tester, {
  String title = 'Website rebuild',
  String amount = '1200.5',
  String currency = 'eur',
}) async {
  await tester.enterText(find.byKey(const Key('deal-title-field')), title);
  await tester.enterText(find.byKey(const Key('deal-amount-field')), amount);
  await tester.enterText(find.byKey(const Key('deal-currency-field')), currency);
}

List<RequestOptions> _posts(FakeAdapter adapter) {
  return adapter.requests.where((request) => request.method == 'POST' && request.path == '/v1/deals').toList();
}

void main() {
  group('DealFormScreen', () {
    testWidgets('creates the deal in the pipeline it was opened for and opens it', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(tester.widget<Text>(find.byKey(const Key('form-pipeline'))).data, 'Pipeline: Sales');
      await _fill(tester);
      await _tapInPage(tester, const Key('save-deal-button'));

      final post = _posts(adapter).single;
      expect(post.data['pipeline_id'], 'pl-1');
      expect(post.data['title'], 'Website rebuild');
      expect(post.data['currency'], 'EUR');
      expect(post.data['stage_key'], 'qualify');
      expect(post.data['amount'], 1200.5);
      expect(post.data['expected_close_date'], isNull);
      expect(find.text('Deal d-9'), findsOneWidget);
    });

    testWidgets('creates the deal at the stage chosen from the list', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('deal-stage-field')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Proposal').last);
      await tester.pumpAndSettle();
      await _fill(tester);
      await _tapInPage(tester, const Key('save-deal-button'));

      expect(_posts(adapter).single.data['stage_key'], 'proposal');
    });

    testWidgets('sends the expected close date the user picks', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('deal-close-date'));
      await tester.tap(find.text('OK'));
      await tester.pumpAndSettle();
      await _fill(tester);
      await _tapInPage(tester, const Key('save-deal-button'));

      expect(_posts(adapter).single.data['expected_close_date'], matches(RegExp(r'^\d{4}-\d{2}-\d{2}$')));
    });

    testWidgets('explains each field that is not valid and sends nothing', (tester) async {
      final adapter = _formServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _fill(tester, title: '', amount: '-5', currency: 'US');
      await _tapInPage(tester, const Key('save-deal-button'));

      expect(find.text('Enter a title'), findsOneWidget);
      expect(find.text('Enter an amount of zero or more'), findsOneWidget);
      expect(find.text('Use a three-letter code such as USD'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('shows the reason when the server refuses the deal', (tester) async {
      final adapter = _formServer(createRefused: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _fill(tester);
      await _tapInPage(tester, const Key('save-deal-button'));

      expect(find.text('This pipeline is archived.'), findsOneWidget);
    });

    testWidgets('asks for a pipeline before any deal can be added', (tester) async {
      final adapter = _formServer(pipelines: []);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('Create a pipeline before adding deals.'), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the pipelines cannot load', (tester) async {
      final adapter = _formServer(pipelinesFail: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(adapter.requests.where((request) => request.path == '/v1/pipelines'), hasLength(2));
    });
  });
}

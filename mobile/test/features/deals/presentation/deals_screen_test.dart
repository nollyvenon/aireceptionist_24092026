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
import 'package:voicedesk_mobile/features/deals/presentation/screens/deals_screen.dart';

import '../../../support/fakes.dart';

final _pipelines = <Map<String, dynamic>>[
  {
    'id': 'pl-1',
    'name': 'Sales',
    'stages': [
      {'key': 'new', 'name': 'New', 'probability': 10},
      {'key': 'proposal', 'name': 'Proposal sent', 'probability': 50},
    ],
  },
  {'id': 'pl-2', 'name': 'Support', 'stages': <Object>[]},
];

const _forecast = {
  'currency': 'USD',
  'open_deals': 2,
  'open_amount': '4500.00',
  'weighted_open_amount': '2100.00',
  'won_deals': 2,
  'won_amount': '3000.00',
  'lost_deals': 1,
  'win_rate_percent': '66.67',
};

Map<String, dynamic> _deal(String id, {String status = 'open', String pipelineId = 'pl-1'}) {
  return {
    'id': id,
    'pipeline_id': pipelineId,
    'title': 'Deal $id',
    'stage_key': 'proposal',
    'currency': 'USD',
    'probability': 50,
    'status': status,
    'amount': '1200.00',
    'lost_reason': null,
    'contact_id': null,
    'company_id': null,
    'expected_close_date': null,
    'closed_at': null,
    'created_at': '2026-12-04T09:30:00Z',
    'stage_history': <Object>[],
  };
}

/// Answers the deals workspace the way the backend does: pipelines, deals filtered by pipeline and
/// status, and the forecast. A refused forecast answers 422, as it does for mixed currencies.
ResponseBody _respondWorkspace(
  RequestOptions options, {
  required List<Map<String, dynamic>> pipelines,
  bool forecastRejected = false,
}) {
  final path = options.path;
  if (path == '/v1/pipelines') {
    if (options.method == 'POST') {
      return jsonReply({'id': 'pl-9', 'name': 'Sales', 'stages': <Object>[]}, status: 201);
    }
    return jsonReply(pipelines);
  }
  if (path == '/v1/deals/forecast') {
    return forecastRejected
        ? jsonReply({'detail': 'Pipeline holds deals in several currencies'}, status: 422)
        : jsonReply(_forecast);
  }
  if (path == '/v1/deals') {
    final pipelineId = options.queryParameters['pipeline_id'];
    final status = options.queryParameters['status'];
    final items = <Map<String, dynamic>>[];
    if (pipelineId == 'pl-1' && (status == null || status == 'open')) {
      items.add(_deal('d-1'));
    }
    if (pipelineId == 'pl-1' && status == 'won') {
      items.add(_deal('d-9', status: 'won'));
    }
    if (pipelineId == 'pl-2') {
      items.add(_deal('d-5', pipelineId: 'pl-2'));
    }
    return jsonReply({'total': items.length, 'page': 1, 'page_size': 20, 'items': items});
  }
  return jsonReply({'detail': 'unexpected'}, status: 500);
}

FakeAdapter _workspace({
  List<Map<String, dynamic>> pipelines = const [],
  bool forecastRejected = false,
}) {
  return FakeAdapter(
    (options) => _respondWorkspace(options, pipelines: pipelines, forecastRejected: forecastRejected),
  );
}

GoRouter _router() {
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const DealsScreen()),
      GoRoute(
        path: '/deals/new',
        builder: (context, state) => Text('New deal form for ${state.uri.queryParameters['pipelineId']}'),
      ),
      GoRoute(path: '/deals/:id', builder: (context, state) => Text('Deal ${state.pathParameters['id']}')),
    ],
  );
}

Widget _app(ApiClient api, {AppRole role = AppRole.manager, MemoryReadCache? cache}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
      currentRoleProvider.overrideWithValue(role),
    ],
    child: MaterialApp.router(routerConfig: _router()),
  );
}

void main() {
  group('DealsScreen', () {
    testWidgets('shows the forecast and the open deals of the first pipeline', (tester) async {
      await tester.pumpWidget(_app(apiFor(_workspace(pipelines: _pipelines))));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('forecast-card')), findsOneWidget);
      expect(find.text('Open: 2 deals, USD 4500.00'), findsOneWidget);
      expect(find.text('Weighted: USD 2100.00'), findsOneWidget);
      expect(find.text('Won: 2 deals, USD 3000.00 · Win rate: 67%'), findsOneWidget);
      expect(find.byKey(const Key('deal-d-1')), findsOneWidget);
      expect(find.text('Proposal sent · open'), findsOneWidget);
    });

    testWidgets('filters the deals by status', (tester) async {
      final adapter = _workspace(pipelines: _pipelines);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('deal-filter-won')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters['status'], 'won');
      expect(find.byKey(const Key('deal-d-9')), findsOneWidget);
      expect(find.byKey(const Key('deal-d-1')), findsNothing);
    });

    testWidgets('shows every status when All is chosen', (tester) async {
      final adapter = _workspace(pipelines: _pipelines);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('deal-filter-all')));
      await tester.pumpAndSettle();

      expect(adapter.requests.last.queryParameters.containsKey('status'), isFalse);
    });

    testWidgets('switches to another pipeline from the picker', (tester) async {
      final adapter = _workspace(pipelines: _pipelines);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('pipeline-picker')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Support').last);
      await tester.pumpAndSettle();

      expect(adapter.requests.any((request) => request.queryParameters['pipeline_id'] == 'pl-2'), isTrue);
      expect(find.byKey(const Key('deal-d-5')), findsOneWidget);
    });

    testWidgets('new deal opens the form for the pipeline on screen', (tester) async {
      await tester.pumpWidget(_app(apiFor(_workspace(pipelines: _pipelines))));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('new-deal-button')));
      await tester.pumpAndSettle();

      expect(find.text('New deal form for pl-1'), findsOneWidget);
    });

    testWidgets('hides new deals from a role that may only view', (tester) async {
      await tester.pumpWidget(_app(apiFor(_workspace(pipelines: _pipelines)), role: AppRole.viewer));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('new-deal-button')), findsNothing);
    });

    testWidgets('opens a deal on tap', (tester) async {
      await tester.pumpWidget(_app(apiFor(_workspace(pipelines: _pipelines))));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('deal-d-1')));
      await tester.pumpAndSettle();

      expect(find.text('Deal d-1'), findsOneWidget);
    });

    testWidgets('offers to create a Sales pipeline when the workspace has none', (tester) async {
      final adapter = _workspace();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('no-pipeline-message')), findsOneWidget);
      expect(find.byKey(const Key('new-deal-button')), findsNothing);

      await tester.tap(find.byKey(const Key('create-pipeline-button')));
      await tester.pumpAndSettle();

      final post = adapter.requests.singleWhere((request) => request.method == 'POST');
      expect(post.path, '/v1/pipelines');
      expect(post.data, {'name': 'Sales'});
    });

    testWidgets('shows the forecast refusal in place of the totals', (tester) async {
      await tester.pumpWidget(
        _app(apiFor(_workspace(pipelines: _pipelines, forecastRejected: true))),
      );
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('forecast-error')), findsOneWidget);
      expect(find.text('Pipeline holds deals in several currencies'), findsOneWidget);
      expect(find.byKey(const Key('deal-d-1')), findsOneWidget);
    });

    testWidgets('says so when the filter matches no deals', (tester) async {
      await tester.pumpWidget(_app(apiFor(_workspace(pipelines: _pipelines))));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('deal-filter-lost')));
      await tester.pumpAndSettle();

      expect(find.text('No deals match this filter.'), findsOneWidget);
    });

    testWidgets('shows the saved pipeline with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter(
        (options) => online ? _respondWorkspace(options, pipelines: _pipelines) : unreachable(options),
      );
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.byKey(const Key('pipeline-picker')), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the pipelines cannot load', (tester) async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'boom'}, status: 500));
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(adapter.requests.where((request) => request.path == '/v1/pipelines'), hasLength(2));
    });
  });
}

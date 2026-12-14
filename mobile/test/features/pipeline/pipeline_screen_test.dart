import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/pipeline/presentation/screens/pipeline_screen.dart';

import '../inbox/crm_test_support.dart';

const _pipelineId = 'pipe-1';

Map<String, dynamic> _pipeline({List<Map<String, dynamic>>? stages}) => {
      'id': _pipelineId,
      'name': 'Sales',
      'stages': stages ??
          [
            {'key': 'new', 'name': 'New', 'probability': 10},
            {'key': 'qualified', 'name': 'Qualified', 'probability': 25},
          ],
      'created_at': '2026-12-01T10:00:00',
    };

Map<String, dynamic> _deal(
        {String id = 'deal-1',
        String title = 'Premium plan',
        String? amount = '250.00',
        String stage = 'new'}) =>
    {
      'id': id,
      'pipeline_id': _pipelineId,
      'title': title,
      'stage_key': stage,
      'amount': amount,
      'currency': 'USD',
      'status': 'open',
      'probability': 10,
    };

const Map<String, dynamic> _forecast = {
  'pipeline_id': _pipelineId,
  'currency': 'USD',
  'open_deals': 1,
  'open_amount': '250.00',
  'weighted_open_amount': '25.00',
  'won_deals': 0,
  'won_amount': '0.00',
  'lost_deals': 0,
  'lost_amount': '0.00',
  'win_rate_percent': null,
  'by_stage': <Object>[],
};

FakeCrmHttp _withBoard(
    {String role = 'tenant_owner', List<Map<String, dynamic>>? deals}) {
  return FakeCrmHttp(role: role)
    ..responses['GET /v1/pipelines'] = [_pipeline()]
    ..responses['GET /v1/deals'] = pageOf(deals ?? [_deal()])
    ..responses['GET /v1/deals/forecast'] = _forecast;
}

void main() {
  testWidgets('list renders the stages, deals and forecast', (tester) async {
    final http = _withBoard();

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();

    expect(find.text('New (10%)'), findsOneWidget);
    expect(find.text('Qualified (25%)'), findsOneWidget);
    expect(find.text('Premium plan'), findsOneWidget);
    expect(find.text('250.00 USD'), findsOneWidget);
    expect(find.text('Open pipeline: 250.00'), findsOneWidget);
    expect(find.text('Win rate: -'), findsOneWidget);
    expect(http.queryFor('GET /v1/deals'), containsPair('status', 'open'));
  });

  testWidgets('empty state offers to create a sales pipeline', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/pipelines'] = <Map<String, dynamic>>[];

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Create a sales pipeline to start tracking deals.'),
        findsOneWidget);
    expect(find.text('Create sales pipeline'), findsOneWidget);
  });

  testWidgets('creating the sales pipeline posts the default name',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/pipelines'] = <Map<String, dynamic>>[]
      ..responses['POST /v1/pipelines'] = _pipeline();
    // After creation the board loads for the new pipeline.
    http
      ..responses['GET /v1/deals'] = pageOf([])
      ..responses['GET /v1/deals/forecast'] = _forecast;

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Create sales pipeline'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/pipelines'), {'name': 'Sales'});
    expect(find.text('Sales pipeline created.'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/pipelines'] =
          const CrmException('The CRM module is not enabled for this account.');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();

    expect(find.text('The CRM module is not enabled for this account.'),
        findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
  });

  testWidgets('adding a deal posts the title and amount', (tester) async {
    final http = _withBoard()
      ..responses['POST /v1/deals'] =
          _deal(id: 'deal-2', title: 'Enterprise', amount: '900');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextField, 'Deal name'), 'Enterprise');
    await tester.enterText(find.widgetWithText(TextField, 'Amount'), '900');
    await tester.tap(find.text('Add deal'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/deals'),
        {'pipeline_id': _pipelineId, 'title': 'Enterprise', 'amount': '900'});
    expect(find.text('Deal added.'), findsOneWidget);
  });

  testWidgets('marking a deal lost asks for a reason and sends it',
      (tester) async {
    final http = _withBoard()
      ..responses['POST /v1/deals/deal-1/lost'] = _deal();

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Lost'));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextField, 'Reason'), 'Went with a competitor');
    await tester.tap(find.text('Mark lost'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/deals/deal-1/lost'),
        {'reason': 'Went with a competitor'});
    expect(find.text('Deal marked lost.'), findsOneWidget);
  });

  testWidgets('viewers see the board but cannot add or move deals',
      (tester) async {
    final http = _withBoard(role: 'viewer');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Premium plan'), findsOneWidget);
    expect(find.text('Add deal'), findsNothing);
    expect(find.text('Won'), findsNothing);
    expect(find.text('Lost'), findsNothing);
  });
}

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/companies/presentation/screens/companies_screen.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/leads_screen.dart';
import 'package:voicedesk_mobile/features/pipeline/presentation/screens/pipeline_screen.dart';
import 'package:voicedesk_mobile/features/tasks/presentation/screens/tasks_screen.dart';

import 'inbox/crm_test_support.dart';

Map<String, dynamic> _lead() => {
      'id': 'lead-1',
      'first_name': 'Jane',
      'last_name': 'Doe',
      'email': null,
      'phone': null,
      'company_name': null,
      'source': 'website_form',
      'status': 'new',
      'owner_id': null,
      'contact_id': null,
      'score': 10,
      'score_override': null,
      'effective_score': 10,
      'score_factors': <Object>[],
      'custom_fields': <String, dynamic>{},
      'created_at': '2026-12-01T10:00:00',
    };

Map<String, dynamic> _company() => {
      'id': 'co-1',
      'name': 'Globex',
      'industry': null,
      'website': null,
    };

Map<String, dynamic> _task() => {
      'id': 'task-1',
      'title': 'Call back',
      'due_at': null,
      'status': 'open',
    };

const _pipelineId = 'pipe-1';

Map<String, dynamic> _pipeline() => {
      'id': _pipelineId,
      'name': 'Sales',
      'stages': [
        {'key': 'new', 'name': 'New', 'probability': 10},
      ],
      'created_at': '2026-12-01T10:00:00',
    };

Map<String, dynamic> _deal() => {
      'id': 'deal-1',
      'pipeline_id': _pipelineId,
      'title': 'Premium plan',
      'stage_key': 'new',
      'amount': '250.00',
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

Future<void> _confirmDelete(WidgetTester tester, {required String title}) async {
  expect(find.text('Delete $title?'), findsOneWidget);
  await tester.tap(find.byKey(const Key('confirm-delete')));
  await tester.pumpAndSettle();
}

void main() {
  group('lead delete', () {
    testWidgets('an owner deletes a lead after confirming', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/leads'] = pageOf([_lead()])
        ..responses['DELETE /v1/leads/lead-1'] = null;

      await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-lead-lead-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Jane Doe');

      expect(http.wasCalled('DELETE /v1/leads/lead-1'), isTrue);
      expect(find.text('Lead deleted.'), findsOneWidget);
    });

    testWidgets('cancelling the confirmation sends nothing', (tester) async {
      final http = FakeCrmHttp()..responses['GET /v1/leads'] = pageOf([_lead()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-lead-lead-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();

      expect(http.wasCalled('DELETE /v1/leads/lead-1'), isFalse);
      expect(find.text('Jane Doe  ·  Score 10'), findsOneWidget);
    });

    testWidgets('a receptionist, who can write but not delete, sees no delete control', (tester) async {
      final http = FakeCrmHttp(role: 'receptionist')
        ..responses['GET /v1/leads'] = pageOf([_lead()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('delete-lead-lead-1')), findsNothing);
      expect(find.text('Convert'), findsOneWidget);
    });

    testWidgets('a server refusal is shown and the lead stays', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/leads'] = pageOf([_lead()])
        ..responses['DELETE /v1/leads/lead-1'] =
            const CrmException('Only managers can delete leads.');

      await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-lead-lead-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Jane Doe');

      expect(find.text('Only managers can delete leads.'), findsOneWidget);
      expect(find.text('Jane Doe  ·  Score 10'), findsOneWidget);
    });
  });

  group('company delete', () {
    testWidgets('an owner deletes a company after confirming', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/companies'] = pageOf([_company()])
        ..responses['DELETE /v1/companies/co-1'] = null;

      await tester.pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-company-co-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Globex');

      expect(http.wasCalled('DELETE /v1/companies/co-1'), isTrue);
      expect(find.text('Deleted Globex.'), findsOneWidget);
    });

    testWidgets('a receptionist sees companies without a delete icon', (tester) async {
      final http = FakeCrmHttp(role: 'receptionist')
        ..responses['GET /v1/companies'] = pageOf([_company()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('company-co-1')), findsOneWidget);
      expect(find.byKey(const Key('delete-company-co-1')), findsNothing);
    });

    testWidgets('a server refusal is shown', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/companies'] = pageOf([_company()])
        ..responses['DELETE /v1/companies/co-1'] =
            const CrmException('Company still has contacts.');

      await tester.pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-company-co-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Globex');

      expect(find.text('Company still has contacts.'), findsOneWidget);
    });
  });

  group('task delete', () {
    testWidgets('an owner deletes a task after confirming', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/tasks'] = pageOf([_task()])
        ..responses['DELETE /v1/tasks/task-1'] = null;

      await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-task-task-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Call back');

      expect(http.wasCalled('DELETE /v1/tasks/task-1'), isTrue);
      expect(find.text('Task deleted.'), findsOneWidget);
    });

    testWidgets('a receptionist can complete a task but not delete it', (tester) async {
      final http = FakeCrmHttp(role: 'receptionist')
        ..responses['GET /v1/tasks'] = pageOf([_task()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
      await tester.pumpAndSettle();

      expect(find.text('Complete'), findsOneWidget);
      expect(find.byKey(const Key('delete-task-task-1')), findsNothing);
    });

    testWidgets('a server refusal is shown', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/tasks'] = pageOf([_task()])
        ..responses['DELETE /v1/tasks/task-1'] = const CrmException('Task not found');

      await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-task-task-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Call back');

      expect(find.text('Task not found'), findsOneWidget);
    });
  });

  group('deal delete', () {
    testWidgets('an owner deletes a deal after confirming', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/pipelines'] = [_pipeline()]
        ..responses['GET /v1/deals'] = pageOf([_deal()])
        ..responses['GET /v1/deals/forecast'] = _forecast
        ..responses['DELETE /v1/deals/deal-1'] = null;

      await tester.pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-deal-deal-1')));
      await tester.pumpAndSettle();
      await _confirmDelete(tester, title: 'Premium plan');

      expect(http.wasCalled('DELETE /v1/deals/deal-1'), isTrue);
      expect(find.text('Deal deleted.'), findsOneWidget);
    });

    testWidgets('a sales member, who can move deals but not delete them, sees no delete control', (tester) async {
      final http = FakeCrmHttp(role: 'sales')
        ..responses['GET /v1/pipelines'] = [_pipeline()]
        ..responses['GET /v1/deals'] = pageOf([_deal()])
        ..responses['GET /v1/deals/forecast'] = _forecast;

      await tester.pumpWidget(crmTestApp(http: http, home: const PipelineScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('delete-deal-deal-1')), findsNothing);
      expect(find.text('Won'), findsOneWidget);
    });
  });
}

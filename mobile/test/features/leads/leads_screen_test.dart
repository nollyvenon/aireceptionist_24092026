import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/leads_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/new_lead_screen.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _lead({
  String id = 'lead-1',
  String firstName = 'Jane',
  String? lastName = 'Doe',
  String? email = 'jane@example.com',
  String? companyName = 'Acme',
  String status = 'new',
  String? contactId,
  int score = 70,
}) =>
    {
      'id': id,
      'first_name': firstName,
      'last_name': lastName,
      'email': email,
      'phone': null,
      'company_name': companyName,
      'source': 'website_form',
      'status': status,
      'owner_id': null,
      'contact_id': contactId,
      'score': score,
      'score_override': null,
      'effective_score': score,
      'score_factors': [
        {'rule': 'has_email', 'points': 20},
        {'rule': 'called_twice', 'points': 50},
      ],
      'custom_fields': <String, dynamic>{},
      'created_at': '2026-12-01T10:00:00',
    };

void main() {
  testWidgets('list renders each lead with its score and why', (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/leads'] = pageOf([_lead()]);

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Jane Doe  ·  Score 70'), findsOneWidget);
    expect(textContaining('jane@example.com · Acme'), findsOneWidget);
    expect(textContaining('has_email (+20)'), findsOneWidget);
    expect(find.text('Add lead'), findsOneWidget);
  });

  testWidgets('empty state shows when there are no leads', (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/leads'] = pageOf([]);

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No leads yet'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/leads'] =
          const CrmException('Leads are unavailable right now.');

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Leads are unavailable right now.'), findsOneWidget);
  });

  testWidgets(
      'adding a lead posts only the filled fields and returns to the list',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/leads'] = pageOf([])
      ..responses['POST /v1/leads'] =
          _lead(id: 'lead-2', firstName: 'Sam', email: null, companyName: null);

    await tester.pumpWidget(
      crmTestApp(
        http: http,
        home: const LeadsScreen(),
        routes: [
          GoRoute(
              path: '/leads/new',
              builder: (context, state) => const NewLeadScreen())
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Add lead'));
    await tester.pumpAndSettle();

    await tester.enterText(find.byKey(const Key('lead-first-name')), '  Sam ');
    await tester.tap(find.byKey(const Key('save-lead')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/leads'), {'first_name': 'Sam'});
    // Back on the list, which reloads after the save.
    expect(find.text('Add lead'), findsOneWidget);
    expect(find.text('Save lead'), findsNothing);
  });

  testWidgets('a lead can be moved to another status', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/leads'] = pageOf([_lead()])
      ..responses['PATCH /v1/leads/lead-1'] = _lead(status: 'qualified');

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButton<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('qualified').last);
    await tester.pumpAndSettle();

    expect(http.bodyFor('PATCH /v1/leads/lead-1'), {'status': 'qualified'});
    expect(find.text('Status updated.'), findsOneWidget);
  });

  testWidgets('converting a lead posts to the convert endpoint',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/leads'] = pageOf([_lead()])
      ..responses['POST /v1/leads/lead-1/convert'] = {
        'lead': _lead(status: 'converted', contactId: 'contact-1'),
        'contact_id': 'contact-1',
        'company_id': null,
      };

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Convert'));
    await tester.pumpAndSettle();

    expect(http.wasCalled('POST /v1/leads/lead-1/convert'), isTrue);
    expect(find.text('Lead converted into a contact.'), findsOneWidget);
  });

  testWidgets('viewers see leads without add, status or convert controls',
      (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/leads'] = pageOf([_lead()]);

    await tester.pumpWidget(crmTestApp(http: http, home: const LeadsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Jane Doe  ·  Score 70'), findsOneWidget);
    expect(find.text('Add lead'), findsNothing);
    expect(find.text('Convert'), findsNothing);
    expect(find.byType(DropdownButton<String>), findsNothing);
  });
}

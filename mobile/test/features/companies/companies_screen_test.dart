import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/companies/presentation/screens/companies_screen.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _company(
        {String id = 'co-1',
        String name = 'Acme Ltd',
        String? industry = 'Retail',
        String? website}) =>
    {
      'id': id,
      'name': name,
      'industry': industry,
      'website': website,
      'phone': null,
      'email': null,
      'city': null,
      'country': null,
      'employee_count': null,
      'annual_revenue': null,
      'tags': <String>[],
      'custom_fields': <String, dynamic>{},
      'is_active': true,
      'created_at': '2026-12-01T10:00:00',
    };

void main() {
  testWidgets('list renders companies with industry and website',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/companies'] = pageOf([
        _company(),
        _company(
            id: 'co-2',
            name: 'Globex',
            industry: null,
            website: 'globex.example')
      ]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Acme Ltd'), findsOneWidget);
    expect(find.text('Retail · -'), findsOneWidget);
    expect(find.text('Globex'), findsOneWidget);
    expect(find.text('- · globex.example'), findsOneWidget);
  });

  testWidgets('empty state shows when there are no companies', (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/companies'] = pageOf([]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No companies yet'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/companies'] =
          const CrmException('Companies are unavailable right now.');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Companies are unavailable right now.'), findsOneWidget);
  });

  testWidgets('typing in search requests the matching companies',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/companies'] = pageOf([_company()]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('company-search')), 'Acme');
    await tester.pumpAndSettle();

    expect(http.queries.last, containsPair('search', 'Acme'));
  });

  testWidgets('saving a company posts its name', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/companies'] = pageOf([])
      ..responses['POST /v1/companies'] = _company(name: 'Initech');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('company-name')), 'Initech');
    await tester.tap(find.byKey(const Key('save-company')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/companies'), {'name': 'Initech'});
    expect(find.text('Added Initech.'), findsOneWidget);
  });

  testWidgets('viewers see companies without the create form', (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/companies'] = pageOf([_company()]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CompaniesScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Acme Ltd'), findsOneWidget);
    expect(find.byKey(const Key('save-company')), findsNothing);
  });
}

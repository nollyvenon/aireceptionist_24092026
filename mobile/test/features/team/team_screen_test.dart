import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/team/presentation/screens/team_screen.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _member({
  String id = 'member-1',
  String email = 'sam@example.com',
  String role = 'sales',
  bool isActive = true,
}) =>
    {
      'id': id,
      'email': email,
      'first_name': 'Sam',
      'last_name': 'Lee',
      'role': role,
      'is_active': isActive,
      'email_verified': true,
      'created_at': '2026-12-01T10:00:00',
    };

Map<String, dynamic> _invitation(
        {String id = 'inv-1', String email = 'new@example.com'}) =>
    {
      'id': id,
      'email': email,
      'role': 'support',
      'expires_at': '2026-12-20T10:00:00',
    };

void main() {
  testWidgets('members list shows each member with name, email and role',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = [
        _member(),
        _member(id: 'user-self', email: 'me@example.com', role: 'tenant_owner')
      ]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[];

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();

    expect(textContaining('sam@example.com · sales'), findsOneWidget);
    expect(textContaining('me@example.com · tenant_owner'), findsOneWidget);
    expect(find.text('No pending invitations.'), findsOneWidget);
  });

  testWidgets('empty state shows when the team has no members', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = <Map<String, dynamic>>[]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[];

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No team members yet.'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] =
          const CrmException('The team could not be loaded.');

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();

    expect(find.text('The team could not be loaded.'), findsOneWidget);
  });

  testWidgets('inviting someone posts the email and role', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = <Map<String, dynamic>>[]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[]
      ..responses['POST /v1/users/invitations'] = _invitation();

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextField, 'Email'), 'new@example.com');
    await tester.tap(find.text('Send invitation'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/users/invitations'),
        {'email': 'new@example.com', 'role': 'manager'});
    expect(find.text('Invitation sent to new@example.com.'), findsOneWidget);
  });

  testWidgets('an invitation needs an email address before it is sent',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = <Map<String, dynamic>>[]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[];

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Send invitation'));
    await tester.pumpAndSettle();

    expect(find.text('Enter an email address.'), findsOneWidget);
    expect(http.wasCalled('POST /v1/users/invitations'), isFalse);
  });

  testWidgets('changing a member role patches the role', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = [_member()]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[]
      ..responses['PATCH /v1/users/member-1/role'] = _member(role: 'support');

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();
    // The member's role dropdown is the one showing "sales".
    await tester.tap(find.widgetWithText(DropdownButton<String>, 'sales'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('support').last);
    await tester.pumpAndSettle();

    expect(http.bodyFor('PATCH /v1/users/member-1/role'), {'role': 'support'});
    expect(find.text('sam@example.com is now support.'), findsOneWidget);
  });

  testWidgets('deactivating a member patches the active flag', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = [_member()]
      ..responses['GET /v1/users/invitations'] = <Map<String, dynamic>>[]
      ..responses['PATCH /v1/users/member-1/active'] = _member(isActive: false);

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Deactivate'));
    await tester.pumpAndSettle();

    expect(
        http.bodyFor('PATCH /v1/users/member-1/active'), {'is_active': false});
    expect(find.text('sam@example.com was deactivated.'), findsOneWidget);
  });

  testWidgets('revoking an invitation deletes it', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/users'] = <Map<String, dynamic>>[]
      ..responses['GET /v1/users/invitations'] = [_invitation()]
      ..responses['DELETE /v1/users/invitations/inv-1'] = null;

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Revoke'));
    await tester.pumpAndSettle();

    expect(http.wasCalled('DELETE /v1/users/invitations/inv-1'), isTrue);
  });

  testWidgets(
      'viewers see the members without management controls or invitations',
      (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/users'] = [_member()];

    await tester.pumpWidget(crmTestApp(http: http, home: const TeamScreen()));
    await tester.pumpAndSettle();

    expect(textContaining('Sam Lee'), findsOneWidget);
    expect(find.text('Send invitation'), findsNothing);
    expect(find.text('Deactivate'), findsNothing);
    expect(http.wasCalled('GET /v1/users/invitations'), isFalse);
  });
}

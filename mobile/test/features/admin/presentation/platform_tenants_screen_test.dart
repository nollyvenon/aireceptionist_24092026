import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_admin_exception.dart';
import 'package:voicedesk_mobile/features/admin/presentation/providers/platform_tenants_provider.dart';
import 'package:voicedesk_mobile/features/admin/presentation/screens/platform_tenants_screen.dart';

import '../support/platform_admin_fakes.dart';

Future<void> _pumpScreen(WidgetTester tester, FakePlatformTenantRepository repository) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [platformTenantRepositoryProvider.overrideWithValue(repository)],
      child: const MaterialApp(home: PlatformTenantsScreen()),
    ),
  );
  await tester.pumpAndSettle();
}

Finder get _searchField => find.byKey(const Key('tenant-search'));
Finder get _suspendReasonField => find.byKey(const Key('suspend-reason'));
Finder get _confirmSuspendButton => find.widgetWithText(ElevatedButton, 'Suspend tenant');

void main() {
  testWidgets('lists each tenant with its status and the reason for a suspension', (tester) async {
    await _pumpScreen(tester, FakePlatformTenantRepository());

    expect(find.text('Acme Dental'), findsOneWidget);
    expect(find.text('Globex'), findsOneWidget);
    expect(find.text('Active'), findsOneWidget);
    expect(find.text('Suspended'), findsOneWidget);
    expect(find.text('Reason: Fraud review'), findsOneWidget);
    expect(find.text('1–2 of 2'), findsOneWidget);
  });

  testWidgets('says when no tenant matches and shows no paging', (tester) async {
    await _pumpScreen(tester, FakePlatformTenantRepository(tenants: const [], total: 0));

    expect(find.text('No tenants match.'), findsOneWidget);
    expect(find.text('Next'), findsNothing);
  });

  testWidgets('shows a spinner while the first page loads', (tester) async {
    final gate = Completer<void>();
    final repository = FakePlatformTenantRepository()..listGate = gate;
    await tester.pumpWidget(
      ProviderScope(
        overrides: [platformTenantRepositoryProvider.overrideWithValue(repository)],
        child: const MaterialApp(home: PlatformTenantsScreen()),
      ),
    );
    await tester.pump();

    expect(find.byType(CircularProgressIndicator), findsOneWidget);

    gate.complete();
    await tester.pumpAndSettle();

    expect(find.text('Acme Dental'), findsOneWidget);
  });

  testWidgets('shows the reason the tenants could not be loaded', (tester) async {
    final repository = FakePlatformTenantRepository()
      ..listError = const PlatformAdminException('Not enough permissions');
    await _pumpScreen(tester, repository);

    expect(find.byKey(const Key('tenant-error')), findsOneWidget);
    expect(find.text('Not enough permissions'), findsOneWidget);
    expect(find.text('No tenants match.'), findsNothing);
  });

  testWidgets('searches for the text in the search box when Search is pressed', (tester) async {
    final repository = FakePlatformTenantRepository();
    await _pumpScreen(tester, repository);

    await tester.enterText(_searchField, '  globex ');
    await tester.tap(find.text('Search'));
    await tester.pumpAndSettle();

    expect(repository.listCalls.last.query, 'globex');
  });

  testWidgets('searches when the keyboard search action is used', (tester) async {
    final repository = FakePlatformTenantRepository();
    await _pumpScreen(tester, repository);

    await tester.enterText(_searchField, 'acme');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();

    expect(repository.listCalls.last.query, 'acme');
  });

  testWidgets('suspends a tenant with a trimmed reason and announces it', (tester) async {
    final repository = FakePlatformTenantRepository();
    await _pumpScreen(tester, repository);

    await tester.tap(find.widgetWithText(OutlinedButton, 'Suspend'));
    await tester.pumpAndSettle();

    expect(tester.widget<ElevatedButton>(_confirmSuspendButton).onPressed, isNull);

    await tester.enterText(_suspendReasonField, '  Chargeback  ');
    await tester.pump();
    await tester.tap(_confirmSuspendButton);
    await tester.pumpAndSettle();

    expect(repository.actions, ['suspend:t1:Chargeback']);
    expect(
      find.text('Acme Dental is suspended. Its users are signed out and cannot sign in until it is reactivated.'),
      findsOneWidget,
    );
  });

  testWidgets('keeps Suspend tenant disabled until the reason has at least three characters', (tester) async {
    await _pumpScreen(tester, FakePlatformTenantRepository());

    await tester.tap(find.widgetWithText(OutlinedButton, 'Suspend'));
    await tester.pumpAndSettle();
    await tester.enterText(_suspendReasonField, 'ab');
    await tester.pump();
    expect(tester.widget<ElevatedButton>(_confirmSuspendButton).onPressed, isNull);

    await tester.enterText(_suspendReasonField, 'abc');
    await tester.pump();
    expect(tester.widget<ElevatedButton>(_confirmSuspendButton).onPressed, isNotNull);
  });

  testWidgets('closes the suspension dialog without suspending when cancelled', (tester) async {
    final repository = FakePlatformTenantRepository();
    await _pumpScreen(tester, repository);

    await tester.tap(find.widgetWithText(OutlinedButton, 'Suspend'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(_suspendReasonField, findsNothing);
    expect(repository.actions, isEmpty);
  });

  testWidgets('shows the reason a suspension was refused', (tester) async {
    final repository = FakePlatformTenantRepository()
      ..actionError = const PlatformAdminException('You cannot suspend the workspace you administer the platform from');
    await _pumpScreen(tester, repository);

    await tester.tap(find.widgetWithText(OutlinedButton, 'Suspend'));
    await tester.pumpAndSettle();
    await tester.enterText(_suspendReasonField, 'Fraud');
    await tester.pump();
    await tester.tap(_confirmSuspendButton);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('tenant-error')), findsOneWidget);
    expect(
      find.text('You cannot suspend the workspace you administer the platform from'),
      findsOneWidget,
    );
  });

  testWidgets('reactivates a suspended tenant and announces it', (tester) async {
    final repository = FakePlatformTenantRepository();
    await _pumpScreen(tester, repository);

    await tester.tap(find.widgetWithText(ElevatedButton, 'Reactivate'));
    await tester.pumpAndSettle();

    expect(repository.actions, ['reactivate:t2']);
    expect(find.text('Globex is active again.'), findsOneWidget);
  });

  testWidgets('disables the action on a tenant while its action is pending', (tester) async {
    final gate = Completer<void>();
    final repository = FakePlatformTenantRepository()..actionGate = gate;
    await _pumpScreen(tester, repository);

    await tester.tap(find.widgetWithText(ElevatedButton, 'Reactivate'));
    await tester.pump();

    expect(tester.widget<ElevatedButton>(find.widgetWithText(ElevatedButton, 'Reactivate')).onPressed, isNull);

    gate.complete();
    await tester.pumpAndSettle();
  });

  testWidgets('pages forward and back through the tenants', (tester) async {
    final repository = FakePlatformTenantRepository(tenants: const [acmeTenant], total: 60);
    await _pumpScreen(tester, repository);

    expect(find.text('1–25 of 60'), findsOneWidget);
    expect(tester.widget<TextButton>(find.widgetWithText(TextButton, 'Previous')).onPressed, isNull);

    await tester.tap(find.widgetWithText(TextButton, 'Next'));
    await tester.pumpAndSettle();

    expect(find.text('26–50 of 60'), findsOneWidget);
    expect(repository.listCalls.last.offset, 25);

    await tester.tap(find.widgetWithText(TextButton, 'Previous'));
    await tester.pumpAndSettle();

    expect(find.text('1–25 of 60'), findsOneWidget);
  });
}

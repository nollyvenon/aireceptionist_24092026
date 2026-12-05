import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/features/appointments/presentation/screens/appointments_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automations_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';
import 'package:voicedesk_mobile/features/contacts/presentation/screens/contacts_screen.dart';
import 'package:voicedesk_mobile/features/dashboard/presentation/screens/dashboard_screen.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';

import '../automations/automations_test_support.dart';

Future<void> pumpDashboard(WidgetTester tester) async {
  final get = RecordingGet((path, query) async => pageOf([]));
  final router = GoRouter(initialLocation: '/dashboard', routes: appRoutes);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [automationsRepositoryProvider.overrideWithValue(get.repository())],
      child: MaterialApp.router(routerConfig: router),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('shows the dashboard with its key figures', (tester) async {
    await pumpDashboard(tester);

    expect(find.byType(DashboardScreen), findsOneWidget);
    expect(find.text('Welcome Back!'), findsOneWidget);
    expect(find.text('Qualified Leads'), findsOneWidget);
  });

  testWidgets('opens the automations screen from the app bar', (tester) async {
    await pumpDashboard(tester);

    await tester.tap(find.byIcon(Icons.bolt));
    await tester.pumpAndSettle();

    expect(find.byType(AutomationsScreen), findsOneWidget);
  });

  testWidgets('routes each bottom navigation item to its screen', (tester) async {
    await pumpDashboard(tester);

    await tester.tap(find.text('Calls'));
    await tester.pumpAndSettle();
    expect(find.byType(CallsScreen), findsOneWidget);

    await pumpDashboard(tester);
    await tester.tap(find.text('Contacts'));
    await tester.pumpAndSettle();
    expect(find.byType(ContactsScreen), findsOneWidget);

    await pumpDashboard(tester);
    await tester.tap(find.text('Calendar'));
    await tester.pumpAndSettle();
    expect(find.byType(AppointmentsScreen), findsOneWidget);

    await pumpDashboard(tester);
    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    expect(find.byType(SettingsScreen), findsOneWidget);
  });

  testWidgets('keeps the dashboard for the home item', (tester) async {
    await pumpDashboard(tester);

    await tester.tap(find.text('Home'));
    await tester.pumpAndSettle();

    expect(find.byType(DashboardScreen), findsOneWidget);
  });
}

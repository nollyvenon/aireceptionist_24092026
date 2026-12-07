import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';

void main() {
  testWidgets('the Billing entry opens the billing page', (tester) async {
    final router = GoRouter(
      initialLocation: '/settings',
      routes: [
        GoRoute(path: '/settings', builder: (context, state) => const SettingsScreen()),
        GoRoute(
          path: '/billing',
          builder: (context, state) => const Scaffold(body: Text('Billing page')),
        ),
      ],
    );

    await tester.pumpWidget(ProviderScope(child: MaterialApp.router(routerConfig: router)));
    await tester.tap(find.text('Billing'));
    await tester.pumpAndSettle();

    expect(find.text('Billing page'), findsOneWidget);
  });
}

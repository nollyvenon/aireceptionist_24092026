import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/providers/integrations_provider.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/screens/integrations_screen.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';

void main() {
  test('the app router registers the integrations status route under settings', () {
    final paths = appRoutes.whereType<GoRoute>().map((route) => route.path);

    expect(paths, contains('/settings/integrations'));
  });

  testWidgets('the Integrations tile in settings opens the status view', (tester) async {
    final router = GoRouter(
      initialLocation: '/settings',
      routes: [
        GoRoute(path: '/settings', builder: (context, state) => const SettingsScreen()),
        GoRoute(
          path: '/settings/integrations',
          builder: (context, state) => const IntegrationsScreen(),
        ),
      ],
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          integrationsProvider.overrideWith((ref) async => const <IntegrationStatus>[]),
        ],
        child: MaterialApp.router(routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Integrations'));
    await tester.pumpAndSettle();

    expect(find.text('No integrations are available yet.'), findsOneWidget);
  });
}

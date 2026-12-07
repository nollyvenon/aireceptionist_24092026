import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_repository.dart';
import 'package:voicedesk_mobile/features/billing/presentation/providers/billing_providers.dart';

void main() {
  test('the app router registers the billing route', () {
    expect(appRoutes.map((route) => route.path), contains('/billing'));
  });

  testWidgets('opening the billing route shows the billing summary', (tester) async {
    final repository = BillingRepository(get: (path) async => throw StateError('offline'));
    final router = GoRouter(routes: appRoutes, initialLocation: '/billing');

    await tester.pumpWidget(
      ProviderScope(
        overrides: [billingRepositoryProvider.overrideWithValue(repository)],
        child: MaterialApp.router(routerConfig: router),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Billing'), findsOneWidget);
    expect(find.text('Billing could not be loaded.'), findsOneWidget);
  });
}

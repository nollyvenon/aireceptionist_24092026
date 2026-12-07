import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/login_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automations_screen.dart';
import 'package:voicedesk_mobile/main.dart' as app;

import '../features/automations/automations_test_support.dart';

// Channel used by flutter_secure_storage. AuthNotifier reads it on construction.
const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Starts with a fixed auth state so the router's redirect sees it at launch.
class _FixedAuthNotifier extends AuthNotifier {
  _FixedAuthNotifier(AuthState initial) {
    state = initial;
  }
}

void main() {
  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      _secureStorageChannel,
      (call) async => null,
    );
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(
      _secureStorageChannel,
      null,
    );
  });

  testWidgets('sends a signed-out visitor from automations to login', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = '/automations';
    addTearDown(tester.platformDispatcher.clearAllTestValues);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authProvider.overrideWith((ref) => _FixedAuthNotifier(const AuthState.initial())),
        ],
        child: const app.MyApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(AutomationsScreen), findsNothing);
  });

  testWidgets('opens automations for a signed-in user', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = '/automations';
    addTearDown(tester.platformDispatcher.clearAllTestValues);
    final get = RecordingGet((path, query) async => pageOf([ruleJson()]));

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authProvider.overrideWith((ref) => _FixedAuthNotifier(const AuthState.authenticated('token'))),
          automationsRepositoryProvider.overrideWithValue(get.repository()),
        ],
        child: const app.MyApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(AutomationsScreen), findsOneWidget);
    expect(find.text('Welcome'), findsOneWidget);
  });

  testWidgets('starts the real app through main() and applies the signed-out redirect', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = '/automations';
    addTearDown(tester.platformDispatcher.clearAllTestValues);

    app.main();
    await tester.pumpAndSettle();

    expect(find.byType(LoginScreen), findsOneWidget);
  });
}

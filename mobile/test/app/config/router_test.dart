import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';

import '../../support/fakes.dart';

const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

const _user = {
  'id': 'u-1',
  'email': 'ada@example.com',
  'role': 'manager',
  'is_active': true,
  'first_name': 'Ada',
  'last_name': 'Lovelace',
};

/// Every screen the router can show. Each one is opened once so its builder runs.
const _protectedPaths = [
  '/calls',
  '/calls/new',
  '/calls/call-1',
  '/leads',
  '/leads/new',
  '/leads/lead-1',
  '/deals',
  '/deals/new?pipelineId=pl-1',
  '/deals/deal-1',
  '/inbox',
  '/inbox/cv-1',
  '/contacts',
  '/appointments',
  '/settings',
  '/settings/notifications',
];

/// Answers the account lookup for a signed-in user and logout; every other request fails loudly.
FakeAdapter _backend() {
  return FakeAdapter((options) {
    if (options.path == '/v1/auth/me') {
      return jsonReply(_user);
    }
    if (options.path == '/v1/auth/logout') {
      return ResponseBody.fromString('', 204);
    }
    return jsonReply({'detail': 'not stubbed'}, status: 500);
  });
}

ProviderContainer _containerFor(MemorySessionStore store, FakeAdapter adapter) {
  return ProviderContainer(
    overrides: [
      apiClientProvider.overrideWithValue(apiFor(adapter, store: store)),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
      sessionStoreProvider.overrideWithValue(store),
    ],
  );
}

/// Builds the app's real router, as main.dart does, so redirects and routes are the ones users get.
class _RouterHost extends ConsumerWidget {
  const _RouterHost();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return MaterialApp.router(routerConfig: ref.watch(routerProvider));
  }
}

Future<void> _pumpApp(WidgetTester tester, ProviderContainer container) async {
  await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const _RouterHost()));
  await _settleFrames(tester);
}

/// Advances fake time in steps. Loading indicators animate without end, so waiting for the tree to go idle
/// (pumpAndSettle) would never return on a signed-in screen.
Future<void> _settleFrames(WidgetTester tester) async {
  for (var step = 0; step < 10; step++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, (call) async => null);
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, null);
  });

  group('routerProvider redirects', () {
    testWidgets('a visitor who is not signed in is sent to the sign-in screen', (tester) async {
      final container = _containerFor(MemorySessionStore(), _backend());
      addTearDown(container.dispose);

      await _pumpApp(tester, container);

      expect(find.text('Sign In'), findsOneWidget);
    });

    testWidgets('the sign-up page stays open to a visitor', (tester) async {
      final container = _containerFor(MemorySessionStore(), _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      container.read(routerProvider).go('/register');
      await _settleFrames(tester);

      expect(find.text('Sign Up for VoiceDesk'), findsOneWidget);
    });

    testWidgets('a signed-in user who opens the sign-in page lands on the dashboard', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      container.read(routerProvider).go('/login');
      await _settleFrames(tester);

      expect(find.byType(NavigationBar), findsOneWidget);
    });

    testWidgets('signing out returns the user to the sign-in screen and clears the stored session', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);
      expect(find.byType(NavigationBar), findsOneWidget);

      // Sign-out awaits real async steps (the device and cache clean-up, then the server call), so it runs on
      // the real event loop rather than the test's fake clock.
      await tester.runAsync(() => container.read(authProvider.notifier).logout());
      await _settleFrames(tester);

      expect(find.text('Sign In'), findsOneWidget);
      expect(store.values.containsKey(SessionKeys.accessToken), isFalse);
    });
  });

  group('signed-in navigation', () {
    testWidgets('every section opens without an unhandled error', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      final router = container.read(routerProvider);
      for (final path in _protectedPaths) {
        router.go(path);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 100));
        expect(tester.takeException(), isNull, reason: 'while opening $path');
      }
    });

    testWidgets('the bottom bar opens the calls section', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      await tester.tap(find.descendant(of: find.byType(NavigationBar), matching: find.text('Calls')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.byType(CallsScreen), findsOneWidget);

      // The section opens on top of Home, so its back button returns to the bottom bar.
      await tester.tap(find.byTooltip('Back'));
      await _settleFrames(tester);

      expect(find.byType(CallsScreen), findsNothing);
      expect(find.byType(NavigationBar), findsOneWidget);
    });

    testWidgets('pulling the dashboard down asks the server again without an error', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      await tester.fling(find.byType(ListView).first, const Offset(0, 300), 1000);
      await tester.pump();
      // The refresh makes real requests through the fake adapter; let them finish on the real event loop.
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
      await _settleFrames(tester);

      expect(tester.takeException(), isNull);
      expect(find.byType(NavigationBar), findsOneWidget);
    });

    testWidgets('the settings entries that are not built yet leave the settings screen in place', (tester) async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final container = _containerFor(store, _backend());
      addTearDown(container.dispose);
      await _pumpApp(tester, container);

      container.read(routerProvider).go('/settings');
      await _settleFrames(tester);
      for (final label in ['Profile', 'Security', 'Language']) {
        await tester.tap(find.text(label));
        await tester.pump();
      }

      expect(find.text('Settings'), findsWidgets);
      expect(tester.takeException(), isNull);
    });
  });
}

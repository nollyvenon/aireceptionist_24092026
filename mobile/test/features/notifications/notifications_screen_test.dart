import 'package:dio/dio.dart';
import 'package:flutter/material.dart' hide Page;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/notifications/data/devices_repository.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/push_registration_controller.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/screens/notifications_screen.dart';

import '../../support/fakes.dart';

/// A push platform that always grants permission and issues one token.
class _StubGateway implements PushGateway {
  @override
  Future<void> initialize() async {}

  @override
  Future<bool> requestPermission() async => true;

  @override
  Future<String?> currentToken() async => 'token-1';

  @override
  Stream<String> get tokenRefreshes => const Stream<String>.empty();

  @override
  Stream<PushMessage> get foregroundMessages => const Stream<PushMessage>.empty();

  @override
  Stream<PushMessage> get openedMessages => const Stream<PushMessage>.empty();

  @override
  Future<void> deleteToken() async {}
}

/// Answers the device endpoints the way the backend does for a workspace with push configured.
FakeAdapter _devicesServer({bool testAvailable = true}) {
  return FakeAdapter((options) {
    if (options.method == 'POST' && options.path == '/v1/devices') {
      return jsonReply({'id': 'device-1', 'platform': 'android'}, status: 201);
    }
    if (options.method == 'DELETE' && options.path == '/v1/devices/device-1') {
      return ResponseBody.fromString('', 204);
    }
    if (options.method == 'POST' && options.path == '/v1/devices/test') {
      return testAvailable
          ? jsonReply({'delivered': 2, 'removed': 0, 'failed': 0})
          : jsonReply({'detail': 'Push notifications are not configured on this server.'}, status: 503);
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

Conversation _conversation({String id = 'cv-1', String name = 'Grace Hopper', int unread = 2}) {
  return Conversation(
    id: id,
    contactId: 'ct-$id',
    contactName: name,
    channel: 'sms',
    status: 'open',
    priority: 'normal',
    unreadCount: unread,
    lastMessageAt: DateTime.utc(2026, 12, 4, 9, 30),
  );
}

CachedResult<Page<Conversation>> _feed(List<Conversation> items, {bool fromCache = false}) {
  return CachedResult<Page<Conversation>>(
    data: Page<Conversation>(total: items.length, page: 1, pageSize: 20, items: items),
    fromCache: fromCache,
    savedAt: fromCache ? DateTime.utc(2026, 12, 4, 8) : DateTime.utc(2026, 12, 4, 9),
  );
}

Future<void> _pump(
  WidgetTester tester, {
  required PushRegistrationController push,
  required DevicesRepository devices,
  required Future<CachedResult<Page<Conversation>>> Function() feed,
  GoRouter? router,
}) async {
  final routerConfig = router ??
      GoRouter(
        routes: [GoRoute(path: '/', builder: (context, state) => const NotificationsScreen())],
      );
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        pushRegistrationProvider.overrideWith((ref) => push),
        devicesRepositoryProvider.overrideWithValue(devices),
        recentNotificationsProvider.overrideWith((ref) => feed()),
      ],
      child: MaterialApp.router(routerConfig: routerConfig),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  group('NotificationsScreen push settings', () {
    testWidgets('explains that push is not set up and keeps the switch off', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final push = PushRegistrationController(
        gateway: null,
        devices: devices,
        store: MemorySessionStore(),
        platform: null,
      );

      await _pump(tester, push: push, devices: devices, feed: () async => _feed([]));

      expect(find.text(PushRegistrationController.notConfiguredMessage), findsOneWidget);
      expect(tester.widget<SwitchListTile>(find.byKey(const Key('push-toggle'))).onChanged, isNull);
      expect(find.byKey(const Key('send-test-push')), findsNothing);
    });

    testWidgets('turns push on, sends a test notification, and turns it off again', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final store = MemorySessionStore();
      final push = PushRegistrationController(
        gateway: _StubGateway(),
        devices: devices,
        store: store,
        platform: 'android',
      );
      await _pump(tester, push: push, devices: devices, feed: () async => _feed([]));

      await tester.tap(find.byKey(const Key('push-toggle')));
      await tester.pumpAndSettle();

      expect(find.text(PushRegistrationController.enabledMessage), findsOneWidget);
      expect(store.values[SessionKeys.deviceId], 'device-1');

      await tester.tap(find.byKey(const Key('send-test-push')));
      await tester.pumpAndSettle();

      expect(find.text('Test sent to 2 device(s).'), findsOneWidget);

      await tester.tap(find.byKey(const Key('push-toggle')));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('send-test-push')), findsNothing);
      expect(store.values.containsKey(SessionKeys.deviceId), isFalse);
    });

    testWidgets('shows the server message when the test notification cannot be sent', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer(testAvailable: false)));
      final push = PushRegistrationController(
        gateway: _StubGateway(),
        devices: devices,
        store: MemorySessionStore(),
        platform: 'android',
      );
      await _pump(tester, push: push, devices: devices, feed: () async => _feed([]));
      await tester.tap(find.byKey(const Key('push-toggle')));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('send-test-push')));
      await tester.pumpAndSettle();

      expect(find.text('Push notifications are not configured on this server.'), findsOneWidget);
    });
  });

  group('NotificationsScreen unread feed', () {
    testWidgets('lists unread conversations and opens the thread on tap', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final push = PushRegistrationController(
        gateway: null,
        devices: devices,
        store: MemorySessionStore(),
        platform: null,
      );
      final router = GoRouter(
        routes: [
          GoRoute(path: '/', builder: (context, state) => const NotificationsScreen()),
          GoRoute(
            path: '/inbox/:id',
            builder: (context, state) => Text('Thread ${state.pathParameters['id']}'),
          ),
        ],
      );
      await _pump(
        tester,
        push: push,
        devices: devices,
        feed: () async => _feed([_conversation(), _conversation(id: 'cv-2', name: '', unread: 1)]),
        router: router,
      );

      expect(find.text('Grace Hopper'), findsOneWidget);
      expect(find.text('Unknown contact'), findsOneWidget);
      expect(find.textContaining('2 unread'), findsOneWidget);

      await tester.tap(find.byKey(const Key('notification-cv-1')));
      await tester.pumpAndSettle();

      expect(find.text('Thread cv-1'), findsOneWidget);
    });

    testWidgets('says so when there are no unread conversations', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final push = PushRegistrationController(
        gateway: null,
        devices: devices,
        store: MemorySessionStore(),
        platform: null,
      );

      await _pump(tester, push: push, devices: devices, feed: () async => _feed([]));

      expect(find.text('No unread conversations.'), findsOneWidget);
    });

    testWidgets('marks the list as saved data when the server could not be reached', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final push = PushRegistrationController(
        gateway: null,
        devices: devices,
        store: MemorySessionStore(),
        platform: null,
      );

      await _pump(
        tester,
        push: push,
        devices: devices,
        feed: () async => _feed([_conversation()], fromCache: true),
      );

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(find.byKey(const Key('notification-cv-1')), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the feed cannot load', (tester) async {
      final devices = DevicesRepository(api: apiFor(_devicesServer()));
      final push = PushRegistrationController(
        gateway: null,
        devices: devices,
        store: MemorySessionStore(),
        platform: null,
      );

      await _pump(
        tester,
        push: push,
        devices: devices,
        feed: () async => throw const ApiFailure(kind: ApiFailureKind.server, message: 'Server is down'),
      );

      expect(find.text('Server is down'), findsOneWidget);
      expect(find.text('Try again'), findsOneWidget);
    });
  });
}

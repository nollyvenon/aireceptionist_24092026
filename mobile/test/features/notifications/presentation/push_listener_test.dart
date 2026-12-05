import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/push_listener.dart';

import '../../../support/fakes.dart';

/// A push platform whose messages the test sends by hand.
class _ControlledGateway implements PushGateway {
  final _foreground = StreamController<PushMessage>.broadcast();
  final _opened = StreamController<PushMessage>.broadcast();
  final _refreshes = StreamController<String>.broadcast();

  void foreground(PushMessage message) => _foreground.add(message);

  void opened(PushMessage message) => _opened.add(message);

  void close() {
    unawaited(_foreground.close());
    unawaited(_opened.close());
    unawaited(_refreshes.close());
  }

  @override
  Future<void> initialize() async {}

  @override
  Future<bool> requestPermission() async => true;

  @override
  Future<String?> currentToken() async => null;

  @override
  Stream<String> get tokenRefreshes => _refreshes.stream;

  @override
  Stream<PushMessage> get foregroundMessages => _foreground.stream;

  @override
  Stream<PushMessage> get openedMessages => _opened.stream;

  @override
  Future<void> deleteToken() async {}
}

GoRouter _router() {
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const Scaffold(body: Text('Home'))),
      GoRoute(path: '/inbox/:id', builder: (context, state) => Text('Thread ${state.pathParameters['id']}')),
    ],
  );
}

/// Mirrors the app's own wiring: the listener wraps the router's child inside the MaterialApp builder.
Widget _app({required GoRouter router, required PushGateway? gateway}) {
  final api = apiFor(FakeAdapter((options) => jsonReply([])));
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
      sessionStoreProvider.overrideWithValue(MemorySessionStore()),
      pushGatewayProvider.overrideWithValue(gateway),
      routerProvider.overrideWithValue(router),
    ],
    child: MaterialApp.router(
      routerConfig: router,
      builder: (context, child) => PushListener(child: child ?? const SizedBox.shrink()),
    ),
  );
}

PushMessage _push({String title = 'New message', String body = 'Ada wrote back', String? conversationId}) {
  return PushMessage(
    title: title,
    body: body,
    data: {if (conversationId != null) 'conversation_id': conversationId},
  );
}

void main() {
  group('PushListener', () {
    testWidgets('shows a banner for a push that arrives while the app is open', (tester) async {
      final gateway = _ControlledGateway();
      addTearDown(gateway.close);
      await tester.pumpWidget(_app(router: _router(), gateway: gateway));
      await tester.pumpAndSettle();

      gateway.foreground(_push());
      await tester.pumpAndSettle();

      expect(find.text('New message: Ada wrote back'), findsOneWidget);
    });

    testWidgets('a banner with no body shows only its title', (tester) async {
      final gateway = _ControlledGateway();
      addTearDown(gateway.close);
      await tester.pumpWidget(_app(router: _router(), gateway: gateway));
      await tester.pumpAndSettle();

      gateway.foreground(_push(title: 'Reminder', body: ''));
      await tester.pumpAndSettle();

      expect(find.text('Reminder'), findsOneWidget);
    });

    testWidgets('a banner about a conversation opens that thread from its Open action', (tester) async {
      final gateway = _ControlledGateway();
      addTearDown(gateway.close);
      await tester.pumpWidget(_app(router: _router(), gateway: gateway));
      await tester.pumpAndSettle();

      gateway.foreground(_push(conversationId: 'cv-7'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();

      expect(find.text('Thread cv-7'), findsOneWidget);
    });

    testWidgets('a tapped push opens the conversation it is about', (tester) async {
      final gateway = _ControlledGateway();
      addTearDown(gateway.close);
      await tester.pumpWidget(_app(router: _router(), gateway: gateway));
      await tester.pumpAndSettle();

      gateway.opened(_push(conversationId: 'cv-9'));
      await tester.pumpAndSettle();

      expect(find.text('Thread cv-9'), findsOneWidget);
    });

    testWidgets('a tapped push about no conversation keeps the current screen', (tester) async {
      final gateway = _ControlledGateway();
      addTearDown(gateway.close);
      await tester.pumpWidget(_app(router: _router(), gateway: gateway));
      await tester.pumpAndSettle();

      gateway.opened(_push());
      await tester.pumpAndSettle();

      expect(find.text('Home'), findsOneWidget);
    });

    testWidgets('shows the app unchanged when push is not set up on this platform', (tester) async {
      await tester.pumpWidget(_app(router: _router(), gateway: null));
      await tester.pumpAndSettle();

      expect(find.text('Home'), findsOneWidget);
      expect(find.byType(SnackBar), findsNothing);
    });
  });
}

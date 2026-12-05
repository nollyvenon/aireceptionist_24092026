import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/read_cache.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';

import '../../../support/fakes.dart';

Widget _app({
  required GoRouter router,
  required ApiClient api,
  required SessionStore store,
  required ReadCache cache,
}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache),
      sessionStoreProvider.overrideWithValue(store),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

GoRouter _settingsRouter() {
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const SettingsScreen()),
      GoRoute(path: '/settings/notifications', builder: (context, state) => const Text('Push settings')),
      GoRoute(path: '/login', builder: (context, state) => const Text('Sign in page')),
    ],
  );
}

void main() {
  group('SettingsScreen', () {
    testWidgets('shows the app version and opens the notification settings', (tester) async {
      final api = apiFor(FakeAdapter((options) => jsonReply({'detail': 'unexpected'}, status: 500)));
      await tester.pumpWidget(
        _app(router: _settingsRouter(), api: api, store: MemorySessionStore(), cache: MemoryReadCache()),
      );
      await tester.pumpAndSettle();

      expect(find.text('1.0.0'), findsOneWidget);

      await tester.tap(find.text('Notifications'));
      await tester.pumpAndSettle();

      expect(find.text('Push settings'), findsOneWidget);
    });

    testWidgets('logout ends the session on the server, clears saved reads and goes to sign-in', (tester) async {
      final adapter = FakeAdapter((options) {
        if (options.method == 'POST' && options.path == '/v1/auth/logout') {
          return ResponseBody.fromString('', 204);
        }
        return jsonReply({'detail': 'unexpected'}, status: 500);
      });
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final cache = MemoryReadCache()
        ..entries['/v1/conversations'] = CachedEntry(body: '{}', savedAt: DateTime.utc(2026, 12, 4));

      await tester.pumpWidget(
        _app(router: _settingsRouter(), api: apiFor(adapter, store: store), store: store, cache: cache),
      );
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Logout'));
      await tester.tap(find.text('Logout'));
      await tester.pumpAndSettle();

      expect(adapter.requests.where((request) => request.path == '/v1/auth/logout'), hasLength(1));
      expect(cache.entries, isEmpty);
      expect(store.values.containsKey(SessionKeys.accessToken), isFalse);
      expect(find.text('Sign in page'), findsOneWidget);
    });
  });
}

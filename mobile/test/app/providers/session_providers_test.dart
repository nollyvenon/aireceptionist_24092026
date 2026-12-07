import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';

import '../../support/fakes.dart';

ProviderContainer _containerFor(MemorySessionStore store, FakeAdapter adapter) {
  return ProviderContainer(
    overrides: [
      apiClientProvider.overrideWithValue(apiFor(adapter, store: store)),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
      sessionStoreProvider.overrideWithValue(store),
    ],
  );
}

/// Lets the session restore from the store finish before a test reads the signed-in user.
Future<void> _settle() async {
  for (var turn = 0; turn < 10; turn++) {
    await Future<void>.delayed(Duration.zero);
  }
}

void main() {
  group('currentUserProvider and currentRoleProvider', () {
    test('there is no user to load without a session, and the role stays unknown', () async {
      final container = _containerFor(MemorySessionStore(), FakeAdapter((_) => jsonReply({})));
      addTearDown(container.dispose);

      expect(container.read(currentRoleProvider), AppRole.unknown);
      await expectLater(container.read(currentUserProvider.future), throwsStateError);
    });

    test('a signed-in user loads once and their role is exposed to the screens', () async {
      final store = MemorySessionStore()..values[SessionKeys.accessToken] = 'access-1';
      final adapter = FakeAdapter((options) {
        if (options.path == '/v1/auth/me') {
          return jsonReply({'id': 'u-1', 'email': 'ada@example.com', 'role': 'manager', 'is_active': true});
        }
        return jsonReply({'detail': 'not stubbed'}, status: 500);
      });
      final container = _containerFor(store, adapter);
      addTearDown(container.dispose);
      container.listen(authProvider, (_, __) {});
      await _settle();
      container.listen(currentUserProvider, (_, __) {});

      final loaded = await container.read(currentUserProvider.future);

      expect(loaded.data.email, 'ada@example.com');
      expect(container.read(currentRoleProvider), AppRole.manager);
    });
  });
}

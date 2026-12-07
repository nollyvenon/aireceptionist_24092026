import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';

import '../../support/fakes.dart';

/// A backend that signs in with a second factor when the account has one, and refuses a wrong code.
FakeAdapter _backend({required bool requiresSecondFactor}) {
  return FakeAdapter((options) {
    if (options.path != '/v1/auth/login') {
      return jsonReply({'detail': 'not stubbed'}, status: 500);
    }
    final body = options.data as Map;
    if (!requiresSecondFactor) {
      return jsonReply({'access_token': 'access-1', 'refresh_token': 'refresh-1'});
    }
    if (body['mfa_code'] == '123456') {
      return jsonReply({'access_token': 'access-2', 'refresh_token': 'refresh-2'});
    }
    if (body['mfa_code'] == null) {
      return jsonReply({'detail': 'Two-factor code required'}, status: 401);
    }
    return jsonReply({'detail': 'Invalid two-factor code'}, status: 401);
  });
}

void main() {
  test('a sign-in stores both tokens so later requests and refreshes can use them', () async {
    final store = MemorySessionStore();
    final notifier = AuthNotifier(apiClient: apiFor(_backend(requiresSecondFactor: false), store: store));

    await notifier.login('ada@example.com', 'Secret123');

    expect(notifier.state, isA<AuthAuthenticated>());
    expect(store.values[SessionKeys.accessToken], 'access-1');
    expect(store.values[SessionKeys.refreshToken], 'refresh-1');
  });

  test('an account with two-factor authentication asks for a code, then signs in with it', () async {
    final store = MemorySessionStore();
    final notifier = AuthNotifier(apiClient: apiFor(_backend(requiresSecondFactor: true), store: store));

    await notifier.login('ada@example.com', 'Secret123');
    expect(notifier.state, isA<AuthMfaRequired>());

    await notifier.login('ada@example.com', 'Secret123', mfaCode: '123456');
    expect(notifier.state, isA<AuthAuthenticated>());
    expect(store.values[SessionKeys.accessToken], 'access-2');
  });

  test('a wrong two-factor code shows the server message and does not sign in', () async {
    final store = MemorySessionStore();
    final notifier = AuthNotifier(apiClient: apiFor(_backend(requiresSecondFactor: true), store: store));

    await notifier.login('ada@example.com', 'Secret123', mfaCode: '000000');

    expect(notifier.state, isA<AuthError>());
    expect((notifier.state as AuthError).message, 'Invalid two-factor code');
    expect(store.values.containsKey(SessionKeys.accessToken), isFalse);
  });

  test('an expired session clears the stored tokens and asks the user to sign in again', () async {
    final store = MemorySessionStore();
    final notifier = AuthNotifier(apiClient: apiFor(_backend(requiresSecondFactor: false), store: store));
    await notifier.login('ada@example.com', 'Secret123');

    await notifier.expireSession();

    expect(notifier.state, isA<AuthError>());
    expect((notifier.state as AuthError).message, 'Your session has ended. Sign in again.');
    expect(store.values.containsKey(SessionKeys.accessToken), isFalse);
  });
}

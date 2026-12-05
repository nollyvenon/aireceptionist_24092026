import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';

void main() {
  group('AuthState.maybeWhen', () {
    test('returns a null callback result instead of falling back to orElse', () {
      const state = AuthState.loading();

      final result = state.maybeWhen<String?>(loading: () => null, orElse: () => 'fallback');

      expect(result, isNull);
    });

    test('falls back to orElse only when no callback is supplied for the state', () {
      const state = AuthState.loading();

      final result = state.maybeWhen<String>(error: (_) => 'error', orElse: () => 'fallback');

      expect(result, 'fallback');
    });

    test('passes the token and the message to their callbacks', () {
      expect(
        const AuthState.authenticated('token-123').maybeWhen<String>(
          authenticated: (token) => token,
          orElse: () => 'none',
        ),
        'token-123',
      );
      expect(
        const AuthState.error('Invalid email or password').maybeWhen<String>(
          error: (message) => message,
          orElse: () => 'none',
        ),
        'Invalid email or password',
      );
      expect(
        const AuthState.initial().maybeWhen<String>(initial: () => 'start', orElse: () => 'none'),
        'start',
      );
    });
  });

  group('AuthState.when', () {
    test('dispatches each state to its own callback', () {
      String describe(AuthState state) => state.when<String>(
            initial: () => 'initial',
            loading: () => 'loading',
            authenticated: (token) => 'authenticated:$token',
            mfaRequired: () => 'mfa',
            error: (message) => 'error:$message',
          );

      expect(describe(const AuthState.initial()), 'initial');
      expect(describe(const AuthState.loading()), 'loading');
      expect(describe(const AuthState.authenticated('abc')), 'authenticated:abc');
      expect(describe(const AuthState.mfaRequired()), 'mfa');
      expect(describe(const AuthState.error('boom')), 'error:boom');
    });
  });
}

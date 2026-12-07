import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';

/// The single API client shared by the whole app. A session that cannot be refreshed signs the user out.
// Explicit types break the provider cycle: the client's expiry hook reads authProvider, and authProvider reads the client.
final Provider<ApiClient> apiClientProvider = Provider<ApiClient>((ref) {
  return ApiClient(onSessionExpired: () => ref.read(authProvider.notifier).expireSession());
});

final StateNotifierProvider<AuthNotifier, AuthState> authProvider =
    StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  return AuthNotifier(
    apiClient: ref.watch(apiClientProvider),
    onSignedOut: () async {
      // Whatever happens to the push registration, the saved reads are cleared so the next person sees none of them.
      try {
        await ref.read(pushRegistrationProvider.notifier).releaseForSignOut();
      } finally {
        await ref.read(readCacheProvider).clear();
      }
    },
  );
});

/// Detail the backend sends when an account with two-factor authentication signs in without a code.
const _mfaRequiredDetail = 'Two-factor code required';

class AuthNotifier extends StateNotifier<AuthState> {
  AuthNotifier({ApiClient? apiClient, Future<void> Function()? onSignedOut})
      : _apiClient = apiClient ?? ApiClient(),
        _onSignedOut = onSignedOut,
        super(const AuthState.initial()) {
    _checkAuth();
  }

  final ApiClient _apiClient;
  final Future<void> Function()? _onSignedOut;

  Future<void> _checkAuth() async {
    final token = await _apiClient.getToken();
    if (token != null && mounted) {
      state = AuthState.authenticated(token);
    }
  }

  /// Signs in with email and password. When the account has two-factor authentication, the first
  /// attempt moves to [AuthMfaRequired]; the second attempt passes the six-digit [mfaCode].
  Future<void> login(String email, String password, {String? mfaCode}) async {
    state = const AuthState.loading();
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/v1/auth/login',
        data: {
          'email': email,
          'password': password,
          if (mfaCode != null) 'mfa_code': mfaCode,
        },
      );
      await _storeSession(response.data);
      state = AuthState.authenticated(await _requireToken());
    } catch (e) {
      if (_isMfaChallenge(e)) {
        state = const AuthState.mfaRequired();
      } else {
        state = AuthState.error(_errorMessage(e, 'Sign-in failed. Check your connection and try again.'));
      }
    }
  }

  Future<void> register(Map<String, dynamic> data) async {
    state = const AuthState.loading();
    try {
      final response = await _apiClient.post<Map<String, dynamic>>(
        '/v1/auth/register',
        data: data,
      );
      await _storeSession(response.data);
      state = AuthState.authenticated(await _requireToken());
    } catch (e) {
      state = AuthState.error(_errorMessage(e, 'Registration failed. Check your connection and try again.'));
    }
  }

  /// Ends the session on this device and on the server. The backend ends every session of the
  /// account, so the same person is signed out on their other devices too.
  Future<void> logout() => _endSession(revokeOnServer: true);

  /// Called when the refresh token is no longer accepted. The user must sign in again.
  Future<void> expireSession() async {
    await _endSession(revokeOnServer: false);
    if (mounted) {
      state = const AuthState.error('Your session has ended. Sign in again.');
    }
  }

  Future<void> _endSession({required bool revokeOnServer}) async {
    // Best effort: device cleanup and server revocation must not keep the user signed in when they fail.
    await _runBestEffort(() => _onSignedOut?.call());
    if (revokeOnServer) {
      await _runBestEffort(() async {
        await _apiClient.post<void>('/v1/auth/logout');
      });
    }
    await _apiClient.clearToken();
    if (mounted) {
      state = const AuthState.initial();
    }
  }

  Future<void> _storeSession(Map<String, dynamic>? data) async {
    final access = data?['access_token'];
    if (access is! String || access.isEmpty) {
      throw const FormatException('Sign-in response had no access token');
    }
    await _apiClient.setToken(access);
    final refresh = data?['refresh_token'];
    if (refresh is String && refresh.isNotEmpty) {
      await _apiClient.setRefreshToken(refresh);
    }
  }

  Future<String> _requireToken() async {
    final token = await _apiClient.getToken();
    if (token == null) {
      throw StateError('Session was not stored');
    }
    return token;
  }
}

Future<void> _runBestEffort(Future<void>? Function() action) async {
  try {
    await action();
  } on Object {
    // Intentionally ignored: see the caller. The local session is still cleared.
  }
}

bool _isMfaChallenge(Object error) {
  if (error is! DioException || error.response?.statusCode != 401) {
    return false;
  }
  final data = error.response?.data;
  return data is Map && data['detail'] == _mfaRequiredDetail;
}

/// Shows the server's own message when it gave one (for example "Invalid email or password").
/// Anything else gets the fallback, so transport and exception text never reach the screen.
String _errorMessage(Object error, String fallback) {
  if (error is DioException) {
    final data = error.response?.data;
    if (data is Map && data['detail'] is String) {
      return data['detail'] as String;
    }
  }
  return fallback;
}

sealed class AuthState {
  const AuthState();

  const factory AuthState.initial() = AuthInitial;
  const factory AuthState.loading() = AuthLoading;
  const factory AuthState.authenticated(String token) = AuthAuthenticated;
  const factory AuthState.mfaRequired() = AuthMfaRequired;
  const factory AuthState.error(String message) = AuthError;

  R maybeWhen<R>({
    required R Function() orElse,
    R Function()? initial,
    R Function()? loading,
    R Function(String token)? authenticated,
    R Function()? mfaRequired,
    R Function(String message)? error,
  }) {
    return switch (this) {
      // Decide by whether a callback was supplied, not by its result: a callback may
      // legitimately return null (for example, to disable a button while loading).
      AuthInitial() => initial != null ? initial() : orElse(),
      AuthLoading() => loading != null ? loading() : orElse(),
      AuthAuthenticated(:final token) => authenticated != null ? authenticated(token) : orElse(),
      AuthMfaRequired() => mfaRequired != null ? mfaRequired() : orElse(),
      AuthError(:final message) => error != null ? error(message) : orElse(),
    };
  }

  R when<R>({
    required R Function() initial,
    required R Function() loading,
    required R Function(String token) authenticated,
    required R Function() mfaRequired,
    required R Function(String message) error,
  }) {
    return switch (this) {
      AuthInitial() => initial(),
      AuthLoading() => loading(),
      AuthAuthenticated(:final token) => authenticated(token),
      AuthMfaRequired() => mfaRequired(),
      AuthError(:final message) => error(message),
    };
  }
}

class AuthInitial extends AuthState {
  const AuthInitial();
}

class AuthLoading extends AuthState {
  const AuthLoading();
}

class AuthAuthenticated extends AuthState {
  final String token;
  const AuthAuthenticated(this.token);
}

class AuthMfaRequired extends AuthState {
  const AuthMfaRequired();
}

class AuthError extends AuthState {
  final String message;
  const AuthError(this.message);
}

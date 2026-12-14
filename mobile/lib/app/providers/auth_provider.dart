import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/auth/data/google_sign_in_service.dart';

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  return AuthNotifier();
});

final googleSignInServiceProvider =
    Provider<GoogleSignInService>((ref) => GoogleSignInService());

/// Whether the login screen offers Google. Resolves to false when the server cannot say.
final googleSignInEnabledProvider = FutureProvider.autoDispose<bool>(
  (ref) => ref.watch(googleSignInServiceProvider).isEnabled(),
);

class AuthNotifier extends StateNotifier<AuthState> {
  AuthNotifier({ApiClient? apiClient, GoogleSignInService? google})
      : _apiClient = apiClient ?? ApiClient(),
        _google = google ?? GoogleSignInService(apiClient: apiClient),
        super(const AuthState.initial()) {
    _checkAuth();
  }

  final ApiClient _apiClient;
  final GoogleSignInService _google;

  Future<void> _checkAuth() async {
    final token = await _apiClient.getToken();
    if (token != null) {
      state = AuthState.authenticated(token);
    }
  }

  Future<void> login(String email, String password) async {
    state = const AuthState.loading();
    try {
      final response = await _apiClient.post(
        '/v1/auth/login',
        data: {'email': email, 'password': password},
      );

      final token = response.data['access_token'];
      await _apiClient.setToken(token);
      state = AuthState.authenticated(token);
    } catch (e) {
      state = AuthState.error(_errorMessage(e, 'Sign-in failed. Check your connection and try again.'));
    }
  }

  /// Signs in with a Google account. The server issues the same session token as a password sign-in.
  Future<void> loginWithGoogle() async {
    state = const AuthState.loading();
    try {
      final token = await _google.signIn();
      await _apiClient.setToken(token);
      state = AuthState.authenticated(token);
    } on GoogleSignInException catch (error) {
      state = AuthState.error(error.message);
    } catch (error) {
      state = AuthState.error(_errorMessage(
          error, 'Google sign-in could not be completed. Try again.'));
    }
  }

  Future<void> register(Map<String, dynamic> data) async {
    state = const AuthState.loading();
    try {
      final response = await _apiClient.post(
        '/v1/auth/register',
        data: data,
      );

      final token = response.data['access_token'];
      await _apiClient.setToken(token);
      state = AuthState.authenticated(token);
    } catch (e) {
      state = AuthState.error(_errorMessage(e, 'Registration failed. Check your connection and try again.'));
    }
  }

  Future<void> logout() async {
    await _apiClient.clearToken();
    state = const AuthState.initial();
  }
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
  const factory AuthState.error(String message) = AuthError;

  R maybeWhen<R>({
    required R Function() orElse,
    R Function()? initial,
    R Function()? loading,
    R Function(String token)? authenticated,
    R Function(String message)? error,
  }) {
    return switch (this) {
      // Decide by whether a callback was supplied, not by its result: a callback may
      // legitimately return null (for example, to disable a button while loading).
      AuthInitial() => initial != null ? initial() : orElse(),
      AuthLoading() => loading != null ? loading() : orElse(),
      AuthAuthenticated(:final token) => authenticated != null ? authenticated(token) : orElse(),
      AuthError(:final message) => error != null ? error(message) : orElse(),
    };
  }

  R when<R>({
    required R Function() initial,
    required R Function() loading,
    required R Function(String token) authenticated,
    required R Function(String message) error,
  }) {
    return switch (this) {
      AuthInitial() => initial(),
      AuthLoading() => loading(),
      AuthAuthenticated(:final token) => authenticated(token),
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

class AuthError extends AuthState {
  final String message;
  const AuthError(this.message);
}

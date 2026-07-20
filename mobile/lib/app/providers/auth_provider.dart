import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

final authProvider = StateNotifierProvider<AuthNotifier, AuthState>((ref) {
  return AuthNotifier();
});

class AuthNotifier extends StateNotifier<AuthState> {
  final _apiClient = ApiClient();

  AuthNotifier() : super(const AuthState.initial()) {
    _checkAuth();
  }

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
      state = AuthState.error(e.toString());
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
      state = AuthState.error(e.toString());
    }
  }

  Future<void> logout() async {
    await _apiClient.clearToken();
    state = const AuthState.initial();
  }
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
      AuthInitial() => initial?.call() ?? orElse(),
      AuthLoading() => loading?.call() ?? orElse(),
      AuthAuthenticated(:final token) => authenticated?.call(token) ?? orElse(),
      AuthError(:final message) => error?.call(message) ?? orElse(),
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

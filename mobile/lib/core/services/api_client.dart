import 'dart:async';

import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/app/config/app_config.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';

/// Thin HTTP client for the backend API.
///
/// Every request carries the access token. When the server answers 401, the client trades the
/// refresh token for a new access token once and replays the request. If the refresh fails the
/// session is cleared and [onSessionExpired] runs, so the app can return to sign-in.
class ApiClient {
  ApiClient({
    Dio? dio,
    SessionStore? store,
    void Function()? onSessionExpired,
  })  : _store = store ?? const SecureSessionStore(),
        _onSessionExpired = onSessionExpired {
    _dio = dio ??
        Dio(
          BaseOptions(
            baseUrl: AppConfig.apiBaseUrl,
            connectTimeout: const Duration(seconds: 15),
            receiveTimeout: const Duration(seconds: 30),
            contentType: Headers.jsonContentType,
          ),
        );
    _dio.interceptors.add(InterceptorsWrapper(onRequest: _attachToken, onError: _recoverFromExpiredToken));
  }

  /// Marks a request already replayed after a refresh, so a second 401 is not retried again.
  static const _replayedKey = 'voicedesk_replayed';

  late final Dio _dio;
  final SessionStore _store;
  final void Function()? _onSessionExpired;
  Future<bool>? _refreshing;

  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? queryParameters}) =>
      _dio.get<T>(path, queryParameters: queryParameters);

  /// The shared HTTP client. Feature repositories use it so they share authentication and error handling.
  Dio get dio => _dio;

  Future<Response<T>> post<T>(String path, {dynamic data, Map<String, dynamic>? queryParameters}) =>
      _dio.post<T>(path, data: data, queryParameters: queryParameters);

  Future<Response<T>> patch<T>(String path, {dynamic data}) => _dio.patch<T>(path, data: data);

  Future<Response<T>> put<T>(String path, {dynamic data}) => _dio.put<T>(path, data: data);

  Future<Response<T>> delete<T>(String path, {dynamic data}) => _dio.delete<T>(path, data: data);

  Future<void> setToken(String token) => _store.write(SessionKeys.accessToken, token);

  Future<String?> getToken() => _store.read(SessionKeys.accessToken);

  Future<void> setRefreshToken(String token) => _store.write(SessionKeys.refreshToken, token);

  Future<String?> getRefreshToken() => _store.read(SessionKeys.refreshToken);

  /// Removes both tokens. Used on sign-out and when a session cannot be refreshed.
  Future<void> clearToken() async {
    await _store.delete(SessionKeys.accessToken);
    await _store.delete(SessionKeys.refreshToken);
  }

  Future<void> _attachToken(RequestOptions options, RequestInterceptorHandler handler) async {
    final token = await _store.read(SessionKeys.accessToken);
    if (token != null) {
      options.headers['Authorization'] = 'Bearer $token';
    }
    return handler.next(options);
  }

  Future<void> _recoverFromExpiredToken(DioException error, ErrorInterceptorHandler handler) async {
    final request = error.requestOptions;
    final unauthorised = error.response?.statusCode == 401;
    // Auth endpoints answer 401 for bad credentials and must never trigger a refresh loop.
    final isAuthEndpoint = request.path.startsWith('/v1/auth/');
    if (!unauthorised || isAuthEndpoint || request.extra[_replayedKey] == true) {
      return handler.next(error);
    }

    final refreshed = await (_refreshing ??= _refreshAccessToken().whenComplete(() => _refreshing = null));
    if (!refreshed) {
      await clearToken();
      _onSessionExpired?.call();
      return handler.next(error);
    }

    request.extra[_replayedKey] = true;
    try {
      final retried = await _dio.fetch<dynamic>(request);
      return handler.resolve(retried);
    } on DioException catch (retryError) {
      return handler.next(retryError);
    }
  }

  Future<bool> _refreshAccessToken() async {
    final refresh = await _store.read(SessionKeys.refreshToken);
    if (refresh == null) {
      return false;
    }
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/v1/auth/refresh',
        data: {'refresh_token': refresh},
      );
      final access = response.data?['access_token'];
      if (access is! String || access.isEmpty) {
        return false;
      }
      await _store.write(SessionKeys.accessToken, access);
      return true;
    } on DioException {
      return false;
    }
  }
}

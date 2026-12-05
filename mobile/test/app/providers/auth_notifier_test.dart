import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

/// Test double for the HTTP layer. AuthNotifier only uses the calls implemented here;
/// any other call fails loudly so a test cannot pass by accident.
class _FakeApiClient implements ApiClient {
  _FakeApiClient({this.storedToken, this.response, this.failure});

  String? storedToken;
  String? storedRefreshToken;
  final Map<String, dynamic>? response;
  final Object? failure;
  final List<String> paths = [];
  final List<Object?> bodies = [];

  @override
  Future<Response<T>> post<T>(
    String path, {
    dynamic data,
    Map<String, dynamic>? queryParameters,
  }) async {
    paths.add(path);
    bodies.add(data);
    final error = failure;
    if (error != null) {
      throw error;
    }
    return Response<T>(
      requestOptions: RequestOptions(path: path),
      data: response as T?,
      statusCode: 200,
    );
  }

  @override
  Future<void> setToken(String token) async {
    storedToken = token;
  }

  @override
  Future<String?> getToken() async => storedToken;

  @override
  Future<void> setRefreshToken(String token) async {
    storedRefreshToken = token;
  }

  @override
  Future<void> clearToken() async {
    storedToken = null;
    storedRefreshToken = null;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw UnsupportedError('${invocation.memberName} is not used by AuthNotifier');
}

DioException _rejected(String path, int status, Object? body) => DioException(
      requestOptions: RequestOptions(path: path),
      type: DioExceptionType.badResponse,
      response: Response<Object?>(
        requestOptions: RequestOptions(path: path),
        statusCode: status,
        data: body,
      ),
    );

DioException _unreachable(String path) => DioException(
      requestOptions: RequestOptions(path: path),
      type: DioExceptionType.connectionError,
    );

/// Lets the constructor's session check finish before assertions run.
Future<void> _settle() => Future<void>.delayed(Duration.zero);

void main() {
  group('session restore', () {
    test('restores an authenticated session from the stored token', () async {
      final notifier = AuthNotifier(apiClient: _FakeApiClient(storedToken: 'stored-token'));
      await _settle();

      expect(
        notifier.state,
        isA<AuthAuthenticated>().having((s) => s.token, 'token', 'stored-token'),
      );
    });

    test('stays signed out when no token is stored', () async {
      final notifier = AuthNotifier(apiClient: _FakeApiClient());
      await _settle();

      expect(notifier.state, isA<AuthInitial>());
    });
  });

  group('login', () {
    test('stores the issued token and authenticates', () async {
      final api = _FakeApiClient(response: {'access_token': 'new-token'});
      final notifier = AuthNotifier(apiClient: api);

      await notifier.login('owner@acme.example.com', 'TestPassword123');

      expect(
        notifier.state,
        isA<AuthAuthenticated>().having((s) => s.token, 'token', 'new-token'),
      );
      expect(api.storedToken, 'new-token');
      expect(api.paths, ['/v1/auth/login']);
      expect(api.bodies.single, {'email': 'owner@acme.example.com', 'password': 'TestPassword123'});
    });

    test('shows the server message for a rejected password and stores nothing', () async {
      final api = _FakeApiClient(
        failure: _rejected('/v1/auth/login', 401, {'detail': 'Invalid email or password'}),
      );
      final notifier = AuthNotifier(apiClient: api);

      await notifier.login('owner@acme.example.com', 'wrong-password');

      expect(
        notifier.state,
        isA<AuthError>().having((s) => s.message, 'message', 'Invalid email or password'),
      );
      expect(api.storedToken, isNull);
    });

    test('shows the generic message when the server cannot be reached', () async {
      final notifier = AuthNotifier(
        apiClient: _FakeApiClient(failure: _unreachable('/v1/auth/login')),
      );

      await notifier.login('owner@acme.example.com', 'TestPassword123');

      expect(
        notifier.state,
        isA<AuthError>().having(
          (s) => s.message,
          'message',
          'Sign-in failed. Check your connection and try again.',
        ),
      );
    });

    test('does not show validation detail lists or plain-text bodies', () async {
      final validation = AuthNotifier(
        apiClient: _FakeApiClient(
          failure: _rejected('/v1/auth/login', 422, {
            'detail': [
              {'loc': ['body', 'email'], 'msg': 'value is not a valid email'},
            ],
          }),
        ),
      );
      final plainText = AuthNotifier(
        apiClient: _FakeApiClient(failure: _rejected('/v1/auth/login', 502, '<html>bad gateway</html>')),
      );

      await validation.login('not-an-email', 'x');
      await plainText.login('owner@acme.example.com', 'TestPassword123');

      const generic = 'Sign-in failed. Check your connection and try again.';
      expect(validation.state, isA<AuthError>().having((s) => s.message, 'message', generic));
      expect(plainText.state, isA<AuthError>().having((s) => s.message, 'message', generic));
    });

    test('never exposes the text of an unexpected exception', () async {
      final notifier = AuthNotifier(
        apiClient: _FakeApiClient(failure: StateError('internal detail: token cache corrupt')),
      );

      await notifier.login('owner@acme.example.com', 'TestPassword123');

      expect(
        notifier.state,
        isA<AuthError>().having((s) => s.message, 'message', isNot(contains('internal detail'))),
      );
    });
  });

  group('register', () {
    test('authenticates the new account and stores its token', () async {
      final api = _FakeApiClient(response: {'access_token': 'new-token'});
      final notifier = AuthNotifier(apiClient: api);

      await notifier.register({'email': 'new@acme.example.com', 'tenant_slug': 'acme'});

      expect(
        notifier.state,
        isA<AuthAuthenticated>().having((s) => s.token, 'token', 'new-token'),
      );
      expect(api.storedToken, 'new-token');
      expect(api.paths, ['/v1/auth/register']);
    });

    test('shows the server message when registration is refused', () async {
      final notifier = AuthNotifier(
        apiClient: _FakeApiClient(
          failure: _rejected('/v1/auth/register', 400, {'detail': 'Email already registered'}),
        ),
      );

      await notifier.register({'email': 'taken@acme.example.com'});

      expect(
        notifier.state,
        isA<AuthError>().having((s) => s.message, 'message', 'Email already registered'),
      );
    });

    test('shows the registration fallback when the server cannot be reached', () async {
      final notifier = AuthNotifier(
        apiClient: _FakeApiClient(failure: _unreachable('/v1/auth/register')),
      );

      await notifier.register({'email': 'new@acme.example.com'});

      expect(
        notifier.state,
        isA<AuthError>().having(
          (s) => s.message,
          'message',
          'Registration failed. Check your connection and try again.',
        ),
      );
    });
  });

  group('logout', () {
    test('clears the stored token and returns to the signed-out state', () async {
      final api = _FakeApiClient(storedToken: 'stored-token');
      final notifier = AuthNotifier(apiClient: api);
      await _settle();

      await notifier.logout();

      expect(api.storedToken, isNull);
      expect(notifier.state, isA<AuthInitial>());
    });
  });
}

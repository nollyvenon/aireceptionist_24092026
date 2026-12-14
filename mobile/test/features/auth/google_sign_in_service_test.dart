import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/auth/data/google_sign_in_service.dart';

/// Answers the status request with a fixed body, or fails it.
class _StatusApi implements ApiClient {
  _StatusApi({this.body, this.failure});

  final Object? body;
  final Object? failure;
  final List<String> paths = [];

  @override
  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? queryParameters}) async {
    paths.add(path);
    final error = failure;
    if (error != null) throw error;
    return Response<T>(
      requestOptions: RequestOptions(path: path),
      data: body as T?,
      statusCode: 200,
    );
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw UnsupportedError('${invocation.memberName} is not used by the Google sign-in service');
}

/// Records the browser request and returns a scripted callback address or throws a scripted error.
class _Browser {
  _Browser({this.callback, this.error});

  final String? callback;
  final Object? error;
  String? url;
  String? scheme;

  Future<String> call({required String url, required String callbackUrlScheme}) async {
    this.url = url;
    scheme = callbackUrlScheme;
    final failure = error;
    if (failure != null) throw failure;
    return callback!;
  }
}

void main() {
  group('tokenFromCallback', () {
    test('reads the access token from the fragment', () {
      expect(
        GoogleSignInService.tokenFromCallback(
            'voicedesk://google-sign-in#access_token=abc123&refresh_token=r&expires_in=900'),
        'abc123',
      );
    });

    test('shows the server message when Google sign-in failed', () {
      expect(
        () => GoogleSignInService.tokenFromCallback(
            'voicedesk://google-sign-in?google_error=Verify%20your%20email%20address'),
        throwsA(isA<GoogleSignInException>()
            .having((e) => e.message, 'message', 'Verify your email address')),
      );
    });

    test('a blank failure message does not hide a token that is present', () {
      expect(
        GoogleSignInService.tokenFromCallback(
            'voicedesk://google-sign-in?google_error=%20#access_token=ok'),
        'ok',
      );
    });

    test('a return without a token is reported as not completed', () {
      expect(
        () => GoogleSignInService.tokenFromCallback('voicedesk://google-sign-in'),
        throwsA(isA<GoogleSignInException>().having(
            (e) => e.message, 'message', 'Google sign-in did not complete. Try again.')),
      );
      expect(
        () => GoogleSignInService.tokenFromCallback('voicedesk://google-sign-in#access_token='),
        throwsA(isA<GoogleSignInException>()),
      );
    });
  });

  group('isEnabled', () {
    test('is true when the administrator has set Google up', () async {
      final api = _StatusApi(body: {'enabled': true});

      expect(await GoogleSignInService(apiClient: api).isEnabled(), isTrue);
      expect(api.paths, ['/v1/auth/google/status']);
    });

    test('is false when it is not set up', () async {
      expect(await GoogleSignInService(apiClient: _StatusApi(body: {'enabled': false})).isEnabled(), isFalse);
    });

    test('is false when the server sends no body', () async {
      expect(await GoogleSignInService(apiClient: _StatusApi(body: null)).isEnabled(), isFalse);
    });

    test('is false when the status cannot be read', () async {
      final service = GoogleSignInService(
        apiClient: _StatusApi(failure: DioException(
          requestOptions: RequestOptions(path: '/v1/auth/google/status'),
          type: DioExceptionType.connectionError,
        )),
      );

      expect(await service.isEnabled(), isFalse);
    });
  });

  group('signIn', () {
    test('opens the mobile sign-in on the app scheme and returns the token', () async {
      final browser = _Browser(callback: 'voicedesk://google-sign-in#access_token=tok-1');
      final service = GoogleSignInService(apiClient: _StatusApi(), browser: browser.call);

      expect(await service.signIn(), 'tok-1');
      expect(browser.scheme, 'voicedesk');
      expect(browser.url, '${ApiClient.baseUrl}/v1/auth/google/start?target=mobile');
    });

    test('a dismissed browser is reported as cancelled', () async {
      final service = GoogleSignInService(
        apiClient: _StatusApi(),
        browser: _Browser(error: PlatformException(code: 'CANCELED')).call,
      );

      expect(
        service.signIn(),
        throwsA(isA<GoogleSignInException>()
            .having((e) => e.message, 'message', 'Google sign-in was cancelled.')),
      );
    });

    test('any other browser failure gets the generic message', () async {
      final service = GoogleSignInService(
        apiClient: _StatusApi(),
        browser: _Browser(error: PlatformException(code: 'SOMETHING_ELSE')).call,
      );

      expect(
        service.signIn(),
        throwsA(isA<GoogleSignInException>().having((e) => e.message, 'message',
            'Google sign-in could not be completed. Try again.')),
      );
    });

    test('a failed return from the server is shown as its message', () async {
      final service = GoogleSignInService(
        apiClient: _StatusApi(),
        browser: _Browser(callback: 'voicedesk://google-sign-in?google_error=Account%20is%20locked').call,
      );

      expect(
        service.signIn(),
        throwsA(isA<GoogleSignInException>()
            .having((e) => e.message, 'message', 'Account is locked')),
      );
    });
  });
}

import 'package:flutter/services.dart';
import 'package:flutter_web_auth_2/flutter_web_auth_2.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

/// The URL scheme the backend returns mobile sign-ins to (MOBILE_RETURN_URL in the backend's google_oauth).
/// The native app must be configured to open this scheme.
const String kGoogleCallbackScheme = 'voicedesk';

/// Opens [url] in a browser session and resolves with the address the browser was sent back to.
typedef GoogleBrowserSignIn = Future<String> Function({
  required String url,
  required String callbackUrlScheme,
});

/// A sign-in failure the login screen can show as it is.
class GoogleSignInException implements Exception {
  const GoogleSignInException(this.message);

  final String message;

  @override
  String toString() => message;
}

class GoogleSignInService {
  GoogleSignInService({ApiClient? apiClient, GoogleBrowserSignIn? browser})
      : _api = apiClient ?? ApiClient(),
        _browser = browser ?? _openBrowser;

  final ApiClient _api;
  final GoogleBrowserSignIn _browser;

  static Future<String> _openBrowser({
    required String url,
    required String callbackUrlScheme,
  }) =>
      FlutterWebAuth2.authenticate(url: url, callbackUrlScheme: callbackUrlScheme);

  /// Whether an administrator has set Google sign-in up. If the question cannot be answered, Google is not offered.
  Future<bool> isEnabled() async {
    try {
      final response =
          await _api.get<Map<String, dynamic>>('/v1/auth/google/status');
      final data = response.data;
      if (data == null) return false;
      return data['enabled'] == true;
    } catch (_) {
      return false;
    }
  }

  /// Runs the Google consent flow and returns the access token the backend issued.
  Future<String> signIn() async {
    const start = '${ApiClient.baseUrl}/v1/auth/google/start?target=mobile';
    final String callback;
    try {
      callback = await _browser(
        url: start,
        callbackUrlScheme: kGoogleCallbackScheme,
      );
    } on PlatformException catch (error) {
      if (error.code == 'CANCELED') {
        throw const GoogleSignInException('Google sign-in was cancelled.');
      }
      throw const GoogleSignInException(
          'Google sign-in could not be completed. Try again.');
    }
    return tokenFromCallback(callback);
  }

  /// Reads the outcome from the return address. A failure carries the server's safe message in the query.
  /// A success carries the tokens in the fragment, which browsers do not send to any server.
  static String tokenFromCallback(String callback) {
    final uri = Uri.parse(callback);
    final failure = uri.queryParameters['google_error'];
    if (failure != null && failure.trim().isNotEmpty) {
      throw GoogleSignInException(failure);
    }
    final token = Uri.splitQueryString(uri.fragment)['access_token'];
    if (token == null || token.isEmpty) {
      throw const GoogleSignInException(
          'Google sign-in did not complete. Try again.');
    }
    return token;
  }
}

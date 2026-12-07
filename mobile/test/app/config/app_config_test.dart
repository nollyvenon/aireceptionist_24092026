import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/config/app_config.dart';

void main() {
  // These tests run without --dart-define values, so they check the defaults a fresh checkout ships with.
  test('the API defaults to the local backend and push stays off', () {
    expect(AppConfig.apiBaseUrl, 'http://localhost:8000/api');
    expect(AppConfig.pushEnabled, isFalse);
  });

  test('no Firebase value is set by default, so push is neither configured nor on', () {
    expect(AppConfig.firebaseProjectId, isEmpty);
    expect(AppConfig.firebaseApiKey, isEmpty);
    expect(AppConfig.firebaseAppId, isEmpty);
    expect(AppConfig.firebaseMessagingSenderId, isEmpty);
    expect(AppConfig.firebaseConfigured, isFalse);
    expect(AppConfig.pushConfigured, isFalse);
  });
}

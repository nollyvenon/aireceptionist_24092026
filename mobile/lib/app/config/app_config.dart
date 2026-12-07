/// Build-time configuration. Every value comes from `--dart-define`, so no secret is committed.
///
/// Example for a local run against the backend on this machine:
///   flutter run -d chrome --dart-define=API_BASE_URL=http://localhost:8000/api
///
/// Push notifications stay off until PUSH_ENABLED=true and the Firebase values are set.
/// See mobile/README.md for the full list.
abstract final class AppConfig {
  /// Backend API root, including the `/api` prefix. Paths in the app start with `/v1/`.
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://localhost:8000/api',
  );

  /// True when this build should register for push notifications.
  static const bool pushEnabled = bool.fromEnvironment('PUSH_ENABLED');

  static const String firebaseProjectId = String.fromEnvironment('FIREBASE_PROJECT_ID');
  static const String firebaseApiKey = String.fromEnvironment('FIREBASE_API_KEY');
  static const String firebaseAppId = String.fromEnvironment('FIREBASE_APP_ID');
  static const String firebaseMessagingSenderId = String.fromEnvironment('FIREBASE_MESSAGING_SENDER_ID');

  /// True only when every Firebase value needed to initialise the app is present.
  static bool get firebaseConfigured => [
        firebaseProjectId,
        firebaseApiKey,
        firebaseAppId,
        firebaseMessagingSenderId,
      ].every((value) => value.isNotEmpty);

  /// True when this build registers for push: the switch is on and Firebase is fully configured.
  static bool get pushConfigured => pushEnabled && firebaseConfigured;
}

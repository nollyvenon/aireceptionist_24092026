import 'package:flutter/foundation.dart';

/// A push notification as the app sees it, whichever platform SDK delivered it.
class PushMessage {
  const PushMessage({required this.title, required this.body, required this.data});

  final String title;
  final String body;
  final Map<String, String> data;

  /// The conversation a push is about, when the server included one.
  String? get conversationId {
    final id = data['conversation_id'];
    return id == null || id.isEmpty ? null : id;
  }
}

/// The push platform behind the app. Firebase Cloud Messaging implements it on Android and iOS.
abstract interface class PushGateway {
  /// Wires up the platform SDK. Safe to call more than once.
  Future<void> initialize();

  /// Asks the user to allow notifications. Returns whether they were allowed.
  Future<bool> requestPermission();

  /// The token that identifies this install to the push service, or null when none could be issued.
  Future<String?> currentToken();

  /// Fires when the push service replaces this install's token.
  Stream<String> get tokenRefreshes;

  /// Pushes that arrive while the app is open.
  Stream<PushMessage> get foregroundMessages;

  /// Taps on a push, including the tap that launched the app.
  Stream<PushMessage> get openedMessages;

  /// Forgets this install's token, so pushes for the account stop reaching this device.
  Future<void> deleteToken();
}

/// The name the server knows this platform by, or null where push is not offered.
String? pushPlatformName() {
  if (kIsWeb) {
    return null;
  }
  return switch (defaultTargetPlatform) {
    TargetPlatform.android => 'android',
    TargetPlatform.iOS => 'ios',
    _ => null,
  };
}

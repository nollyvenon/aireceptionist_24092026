import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:voicedesk_mobile/app/config/app_config.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';

/// Firebase Cloud Messaging behind [PushGateway]. Nothing touches Firebase until [initialize] runs.
///
/// Each member is a thin call into the Firebase plugin. The unit tests drive it through the plugins' platform seams:
/// a fake Firebase core platform and a mocked messaging channel, so every line runs under the coverage gate.
class FirebasePushGateway implements PushGateway {
  final StreamController<String> _tokenRefreshes = StreamController<String>.broadcast();
  final StreamController<PushMessage> _foreground = StreamController<PushMessage>.broadcast();
  final StreamController<PushMessage> _opened = StreamController<PushMessage>.broadcast();
  Future<void>? _initialization;

  @override
  Stream<String> get tokenRefreshes => _tokenRefreshes.stream;

  @override
  Stream<PushMessage> get foregroundMessages => _foreground.stream;

  @override
  Stream<PushMessage> get openedMessages => _opened.stream;

  @override
  Future<void> initialize() => _initialization ??= _start();

  Future<void> _start() async {
    await Firebase.initializeApp(
      options: const FirebaseOptions(
        apiKey: AppConfig.firebaseApiKey,
        appId: AppConfig.firebaseAppId,
        messagingSenderId: AppConfig.firebaseMessagingSenderId,
        projectId: AppConfig.firebaseProjectId,
      ),
    );
    FirebaseMessaging.onMessage.listen((message) => _foreground.add(_fromRemote(message)));
    FirebaseMessaging.onMessageOpenedApp.listen((message) => _opened.add(_fromRemote(message)));
    FirebaseMessaging.instance.onTokenRefresh.listen(_tokenRefreshes.add);
    final initial = await FirebaseMessaging.instance.getInitialMessage();
    if (initial != null) {
      _opened.add(_fromRemote(initial));
    }
  }

  @override
  Future<bool> requestPermission() async {
    await initialize();
    final settings = await FirebaseMessaging.instance.requestPermission(alert: true, badge: true, sound: true);
    return settings.authorizationStatus == AuthorizationStatus.authorized ||
        settings.authorizationStatus == AuthorizationStatus.provisional;
  }

  @override
  Future<String?> currentToken() async {
    await initialize();
    return FirebaseMessaging.instance.getToken();
  }

  @override
  Future<void> deleteToken() async {
    await initialize();
    await FirebaseMessaging.instance.deleteToken();
  }

  static PushMessage _fromRemote(RemoteMessage message) {
    return PushMessage(
      title: message.notification?.title ?? 'VoiceDesk AI',
      body: message.notification?.body ?? '',
      data: {for (final entry in message.data.entries) entry.key: '${entry.value}'},
    );
  }
}

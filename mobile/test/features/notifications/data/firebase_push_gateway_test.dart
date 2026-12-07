import 'package:firebase_core_platform_interface/firebase_core_platform_interface.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/notifications/data/firebase_push_gateway.dart';

const _messagingChannelName = 'plugins.flutter.io/firebase_messaging';
const _messagingChannel = MethodChannel(_messagingChannelName);

/// Stands in for the Firebase core SDK. Records the options the app starts Firebase with and answers app lookups.
class _FakeCore extends FirebasePlatform {
  final List<FirebaseOptions> initializedWith = [];
  FirebaseAppPlatform? _app;

  @override
  Future<FirebaseAppPlatform> initializeApp({String? name, FirebaseOptions? options}) async {
    initializedWith.add(options!);
    return _app ??= FirebaseAppPlatform(defaultFirebaseAppName, options);
  }

  @override
  FirebaseAppPlatform app([String name = defaultFirebaseAppName]) => _app!;

  @override
  List<FirebaseAppPlatform> get apps => [if (_app != null) _app!];
}

final _core = _FakeCore();

/// What the platform answers the next time the app asks for the push token, permission or launch message.
int _authorization = 1;
String? _token = 'token-1';
Map<String, dynamic>? _launchMessage;
final List<String> _requested = [];

Future<void> _deliver(String method, Object? arguments) async {
  final data = const StandardMethodCodec().encodeMethodCall(MethodCall(method, arguments));
  await TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.handlePlatformMessage(
    _messagingChannelName,
    data,
    (_) {},
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUpAll(() {
    FirebasePlatform.instance = _core;
  });

  setUp(() {
    _core.initializedWith.clear();
    _authorization = 1;
    _token = 'token-1';
    _launchMessage = null;
    _requested.clear();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_messagingChannel, (call) async {
      _requested.add(call.method);
      switch (call.method) {
        case 'Messaging#getInitialMessage':
          return _launchMessage;
        case 'Messaging#requestPermission':
          return {'authorizationStatus': _authorization};
        case 'Messaging#getToken':
          return _token == null ? <String, String>{} : {'token': _token};
        case 'Messaging#deleteToken':
          return null;
      }
      throw PlatformException(code: 'unexpected-call', message: call.method);
    });
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_messagingChannel, null);
  });

  test('initialize starts Firebase once with the configured options and reuses the same start', () async {
    final gateway = FirebasePushGateway();

    final first = gateway.initialize();
    final second = gateway.initialize();
    expect(identical(first, second), isTrue);
    await first;

    expect(_core.initializedWith, hasLength(1));
    expect(_core.initializedWith.single.apiKey, isEmpty);
    expect(_core.initializedWith.single.projectId, isEmpty);
  });

  test('requestPermission lets the app send pushes when the user authorizes them', () async {
    final gateway = FirebasePushGateway();
    _authorization = 1;

    expect(await gateway.requestPermission(), isTrue);
  });

  test('requestPermission also counts provisional permission as allowed', () async {
    final gateway = FirebasePushGateway();
    _authorization = 2;

    expect(await gateway.requestPermission(), isTrue);
  });

  test('requestPermission reports denied when the user refuses', () async {
    final gateway = FirebasePushGateway();
    _authorization = 0;

    expect(await gateway.requestPermission(), isFalse);
  });

  test('requestPermission reports not allowed when the user has not decided yet', () async {
    final gateway = FirebasePushGateway();
    _authorization = -1;

    expect(await gateway.requestPermission(), isFalse);
  });

  test('currentToken returns the token the platform issued', () async {
    final gateway = FirebasePushGateway();
    _token = 'token-1';

    expect(await gateway.currentToken(), 'token-1');
  });

  test('currentToken returns null when the platform issues no token', () async {
    final gateway = FirebasePushGateway();
    _token = null;

    expect(await gateway.currentToken(), isNull);
  });

  test('deleteToken asks the platform to forget this install', () async {
    final gateway = FirebasePushGateway();

    await gateway.deleteToken();

    expect(_requested, contains('Messaging#deleteToken'));
  });

  test('a push that arrives while the app is open becomes a PushMessage with its text and string data', () async {
    final gateway = FirebasePushGateway();
    await gateway.initialize();

    final next = gateway.foregroundMessages.first;
    await _deliver('Messaging#onMessage', {
      'messageId': 'm-1',
      'notification': {'title': 'New lead', 'body': 'Grace called'},
      'data': {'conversation_id': 'cv-1', 'attempt': 2},
    });
    final message = await next;

    expect(message.title, 'New lead');
    expect(message.body, 'Grace called');
    expect(message.data, {'conversation_id': 'cv-1', 'attempt': '2'});
    expect(message.conversationId, 'cv-1');
  });

  test('a push with no notification text falls back to the app name and an empty body', () async {
    final gateway = FirebasePushGateway();
    await gateway.initialize();

    final next = gateway.foregroundMessages.first;
    await _deliver('Messaging#onMessage', {
      'messageId': 'm-2',
      'data': <String, Object?>{},
    });
    final message = await next;

    expect(message.title, 'VoiceDesk AI');
    expect(message.body, isEmpty);
    expect(message.conversationId, isNull);
  });

  test('tapping a push while the app is in the background emits it on openedMessages', () async {
    final gateway = FirebasePushGateway();
    await gateway.initialize();

    final next = gateway.openedMessages.first;
    await _deliver('Messaging#onMessageOpenedApp', {
      'messageId': 'm-3',
      'notification': {'title': 'Call ended', 'body': 'Summary ready'},
      'data': {'conversation_id': 'cv-3'},
    });
    final message = await next;

    expect(message.title, 'Call ended');
    expect(message.conversationId, 'cv-3');
  });

  test('the push that launched the app is emitted on openedMessages once the gateway starts', () async {
    final gateway = FirebasePushGateway();
    _launchMessage = {
      'messageId': 'm-4',
      'notification': {'title': 'Launch', 'body': 'Tap to open'},
      'data': {'conversation_id': 'cv-4'},
    };

    final opened = gateway.openedMessages.first;
    await gateway.initialize();
    final message = await opened;

    expect(message.title, 'Launch');
    expect(message.conversationId, 'cv-4');
  });

  test('a refreshed token is reported on tokenRefreshes', () async {
    final gateway = FirebasePushGateway();
    await gateway.initialize();

    final next = gateway.tokenRefreshes.first;
    await _deliver('Messaging#onTokenRefresh', 'token-2');

    expect(await next, 'token-2');
  });
}

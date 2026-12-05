import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';

const _channel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<MethodCall> calls;

  setUp(() {
    calls = [];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_channel, (call) async {
      calls.add(call);
      return call.method == 'read' ? 'stored-value' : null;
    });
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_channel, null);
  });

  test('SecureSessionStore reads, writes and deletes through the platform keystore', () async {
    const store = SecureSessionStore();

    expect(await store.read(SessionKeys.accessToken), 'stored-value');
    await store.write(SessionKeys.refreshToken, 'refresh-1');
    await store.delete(SessionKeys.deviceId);

    expect(calls.map((call) => call.method), ['read', 'write', 'delete']);
    expect((calls[0].arguments as Map)['key'], SessionKeys.accessToken);
    expect((calls[1].arguments as Map)['key'], SessionKeys.refreshToken);
    expect((calls[1].arguments as Map)['value'], 'refresh-1');
    expect((calls[2].arguments as Map)['key'], SessionKeys.deviceId);
  });

  test('the key names stay the ones already saved on devices', () {
    expect(SessionKeys.accessToken, 'auth_token');
    expect(SessionKeys.refreshToken, 'auth_refresh_token');
    expect(SessionKeys.deviceId, 'push_device_id');
  });
}

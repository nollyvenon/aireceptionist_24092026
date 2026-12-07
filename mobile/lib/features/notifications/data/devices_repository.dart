import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_device.dart';

/// Registers this install for push notifications. Every call goes straight to the server; nothing here is cached.
class DevicesRepository {
  DevicesRepository({required ApiClient api}) : _api = api;

  final ApiClient _api;

  /// Registers the push token for the signed-in account. A token already registered is re-attached, not duplicated.
  Future<PushDevice> register({required String pushToken, required String platform}) {
    return guardedCall(() async {
      final response = await _api.post<Object?>(
        '/v1/devices',
        data: {'push_token': pushToken, 'platform': platform},
      );
      return PushDevice.fromJson(asJsonMap(response.data));
    });
  }

  /// Removes a registration. A 404 means the server no longer holds it, which the caller treats as done.
  Future<void> unregister(String deviceId) {
    return guardedCall(() async {
      await _api.delete<Object?>('/v1/devices/$deviceId');
    });
  }

  /// Sends a test push to every device on the account.
  Future<TestPushResult> sendTest() {
    return guardedCall(() async {
      final response = await _api.post<Object?>('/v1/devices/test');
      return TestPushResult.fromJson(asJsonMap(response.data));
    });
  }
}

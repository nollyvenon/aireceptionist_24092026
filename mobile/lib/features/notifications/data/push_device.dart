import 'package:voicedesk_mobile/core/data/json_values.dart';

/// A device registered to the signed-in account for push notifications, as returned by `POST /v1/devices`.
class PushDevice {
  const PushDevice({required this.id, required this.platform});

  final String id;
  final String platform;

  factory PushDevice.fromJson(Map<String, dynamic> json) {
    return PushDevice(
      id: readString(json, 'id'),
      platform: readString(json, 'platform'),
    );
  }
}

/// The outcome of a test push: devices that accepted it, and devices the push service dropped as invalid.
class TestPushResult {
  const TestPushResult({required this.delivered, required this.removed});

  final int delivered;
  final int removed;

  factory TestPushResult.fromJson(Map<String, dynamic> json) {
    return TestPushResult(
      delivered: readInt(json, 'delivered'),
      removed: readInt(json, 'removed'),
    );
  }
}

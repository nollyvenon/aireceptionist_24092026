import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';

void main() {
  group('PushMessage', () {
    test('reads the conversation from the data, and treats a blank one as none', () {
      expect(
        const PushMessage(title: 'New message', body: 'Hi', data: {'conversation_id': 'cv-1'}).conversationId,
        'cv-1',
      );
      expect(
        const PushMessage(title: 'New message', body: 'Hi', data: {'conversation_id': ''}).conversationId,
        isNull,
      );
      expect(const PushMessage(title: 'New message', body: 'Hi', data: {}).conversationId, isNull);
    });
  });

  group('pushPlatformName', () {
    tearDown(() {
      debugDefaultTargetPlatformOverride = null;
    });

    test('names Android and iOS, and offers no push on other platforms', () {
      debugDefaultTargetPlatformOverride = TargetPlatform.android;
      expect(pushPlatformName(), 'android');

      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      expect(pushPlatformName(), 'ios');

      debugDefaultTargetPlatformOverride = TargetPlatform.windows;
      expect(pushPlatformName(), isNull);
    });
  });
}

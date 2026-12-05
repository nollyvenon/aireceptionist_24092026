import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/features/notifications/data/devices_repository.dart';

import '../../support/fakes.dart';

void main() {
  group('DevicesRepository', () {
    test('register posts the token and platform and returns the device', () async {
      final adapter = FakeAdapter((_) => jsonReply({'id': 'd-1', 'platform': 'ios'}, status: 201));
      final repository = DevicesRepository(api: apiFor(adapter));

      final device = await repository.register(pushToken: 'tok', platform: 'ios');

      expect(device.id, 'd-1');
      expect(device.platform, 'ios');
      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.path, '/v1/devices');
      expect(adapter.requests.single.data, {'push_token': 'tok', 'platform': 'ios'});
    });

    test('unregister deletes the device by id', () async {
      final adapter = FakeAdapter((_) => ResponseBody.fromString('', 204));
      final repository = DevicesRepository(api: apiFor(adapter));

      await repository.unregister('d-9');

      expect(adapter.requests.single.method, 'DELETE');
      expect(adapter.requests.single.path, '/v1/devices/d-9');
    });

    test('sendTest returns how many devices took the push', () async {
      final adapter = FakeAdapter((_) => jsonReply({'delivered': 2, 'removed': 1, 'failed': 0}));
      final repository = DevicesRepository(api: apiFor(adapter));

      final result = await repository.sendTest();

      expect(result.delivered, 2);
      expect(result.removed, 1);
    });

    test('a server without push credentials surfaces as unavailable', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'detail': 'Push notifications are not configured on this server.'}, status: 503),
      );
      final repository = DevicesRepository(api: apiFor(adapter));

      await expectLater(
        repository.sendTest(),
        throwsA(
          isA<ApiFailure>()
              .having((failure) => failure.kind, 'kind', ApiFailureKind.unavailable)
              .having((failure) => failure.message, 'message', 'Push notifications are not configured on this server.'),
        ),
      );
    });

    test('an unreachable server surfaces as offline', () async {
      final adapter = FakeAdapter(unreachable);
      final repository = DevicesRepository(api: apiFor(adapter));

      await expectLater(
        repository.unregister('d-1'),
        throwsA(isA<ApiFailure>().having((failure) => failure.isOffline, 'isOffline', isTrue)),
      );
    });
  });
}

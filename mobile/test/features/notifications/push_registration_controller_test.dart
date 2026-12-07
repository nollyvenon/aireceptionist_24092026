import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/notifications/data/devices_repository.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/push_registration_controller.dart';

import '../../support/fakes.dart';

/// A push platform that records what the app asked of it. Permission and token are set by each test.
class FakePushGateway implements PushGateway {
  bool permission = true;
  String? token = 'token-1';
  bool initialized = false;
  bool tokenDeleted = false;
  final StreamController<String> _refreshes = StreamController<String>.broadcast();

  @override
  Future<void> initialize() async => initialized = true;

  @override
  Future<bool> requestPermission() async => permission;

  @override
  Future<String?> currentToken() async => token;

  @override
  Stream<String> get tokenRefreshes => _refreshes.stream;

  @override
  Stream<PushMessage> get foregroundMessages => const Stream<PushMessage>.empty();

  @override
  Stream<PushMessage> get openedMessages => const Stream<PushMessage>.empty();

  @override
  Future<void> deleteToken() async => tokenDeleted = true;

  void refreshTo(String newToken) => _refreshes.add(newToken);
}

/// Scripts the devices endpoints. Each test sets the status the server should answer with.
class _Server {
  int registerStatus = 201;
  int unregisterStatus = 204;
  final List<String> registered = [];
  final List<String> removed = [];

  FakeAdapter build() {
    return FakeAdapter((options) {
      if (options.method == 'POST' && options.path == '/v1/devices') {
        registered.add((options.data as Map)['push_token'] as String);
        if (registerStatus != 201) {
          return jsonReply({'detail': 'Push token is not valid'}, status: registerStatus);
        }
        return jsonReply({'id': 'device-${registered.length}', 'platform': 'android'}, status: 201);
      }
      if (options.method == 'DELETE' && options.path.startsWith('/v1/devices/')) {
        removed.add(options.path.split('/').last);
        if (unregisterStatus != 204) {
          return jsonReply({'detail': 'Device not found'}, status: unregisterStatus);
        }
        return ResponseBody.fromString('', 204);
      }
      return jsonReply({'detail': 'unexpected'}, status: 500);
    });
  }
}

/// Lets work started by a stream event finish. Such work runs through the fake HTTP adapter, so it needs
/// several turns of the event queue; waiting for the observable result is more reliable than a fixed count.
Future<void> _waitFor(bool Function() condition) async {
  for (var attempt = 0; attempt < 500 && !condition(); attempt++) {
    await Future<void>.delayed(const Duration(milliseconds: 2));
  }
}

void main() {
  late FakePushGateway gateway;
  late _Server server;
  late MemorySessionStore store;

  PushRegistrationController controllerFor({PushGateway? pushGateway, String? platform = 'android'}) {
    return PushRegistrationController(
      gateway: pushGateway,
      devices: DevicesRepository(api: apiFor(server.build(), store: store)),
      store: store,
      platform: platform,
    );
  }

  setUp(() {
    gateway = FakePushGateway();
    server = _Server();
    store = MemorySessionStore();
  });

  group('PushRegistrationController', () {
    test('reports push as not set up when the build has no gateway', () {
      final controller = controllerFor(pushGateway: null);

      expect(controller.state.status, PushStatus.notConfigured);
      expect(controller.state.message, PushRegistrationController.notConfiguredMessage);
    });

    test('starts disabled when a gateway exists and nothing is registered', () async {
      final controller = controllerFor(pushGateway: gateway);

      await controller.restore();

      expect(controller.state.status, PushStatus.disabled);
      expect(gateway.initialized, isFalse);
    });

    test('restores an enabled state and starts the platform SDK when a device is already registered', () async {
      await store.write(SessionKeys.deviceId, 'device-9');
      final controller = controllerFor(pushGateway: gateway);

      await controller.restore();

      expect(controller.state.isOn, isTrue);
      expect(gateway.initialized, isTrue);
    });

    test('enable registers the token and stores the device id', () async {
      final controller = controllerFor(pushGateway: gateway);

      await controller.enable();

      expect(controller.state.status, PushStatus.enabled);
      expect(server.registered, ['token-1']);
      expect(await store.read(SessionKeys.deviceId), 'device-1');
    });

    test('enable reports a denied permission and registers nothing', () async {
      gateway.permission = false;
      final controller = controllerFor(pushGateway: gateway);

      await controller.enable();

      expect(controller.state.status, PushStatus.denied);
      expect(controller.state.message, PushRegistrationController.deniedMessage);
      expect(server.registered, isEmpty);
    });

    test('enable fails when the platform issues no token', () async {
      gateway.token = null;
      final controller = controllerFor(pushGateway: gateway);

      await controller.enable();

      expect(controller.state.status, PushStatus.failed);
      expect(controller.state.message, PushRegistrationController.noTokenMessage);
      expect(await store.read(SessionKeys.deviceId), isNull);
    });

    test('enable shows the server message and stores no id when registration is refused', () async {
      server.registerStatus = 422;
      final controller = controllerFor(pushGateway: gateway);

      await controller.enable();

      expect(controller.state.status, PushStatus.failed);
      expect(controller.state.message, 'Push token is not valid');
      expect(await store.read(SessionKeys.deviceId), isNull);
    });

    test('enable without a platform leaves push off and registers nothing', () async {
      final controller = controllerFor(pushGateway: gateway, platform: null);

      await controller.enable();

      expect(controller.state.status, PushStatus.disabled);
      expect(server.registered, isEmpty);
    });

    test('enable reports a generic failure when the platform SDK throws', () async {
      final broken = _ThrowingGateway();
      final controller = controllerFor(pushGateway: broken);

      await controller.enable();

      expect(controller.state.status, PushStatus.failed);
      expect(controller.state.message, PushRegistrationController.enableFailedMessage);
    });

    test('disable removes the registration, the local token and the stored id', () async {
      await store.write(SessionKeys.deviceId, 'device-7');
      final controller = controllerFor(pushGateway: gateway);
      await controller.restore();

      await controller.disable();

      expect(server.removed, ['device-7']);
      expect(gateway.tokenDeleted, isTrue);
      expect(await store.read(SessionKeys.deviceId), isNull);
      expect(controller.state.status, PushStatus.disabled);
    });

    test('disable treats a registration the server already dropped as removed', () async {
      await store.write(SessionKeys.deviceId, 'device-7');
      server.unregisterStatus = 404;
      final controller = controllerFor(pushGateway: gateway);
      await controller.restore();

      await controller.disable();

      expect(controller.state.status, PushStatus.disabled);
      expect(await store.read(SessionKeys.deviceId), isNull);
    });

    test('disable keeps the registration when the server cannot remove it', () async {
      await store.write(SessionKeys.deviceId, 'device-7');
      server.unregisterStatus = 500;
      final controller = controllerFor(pushGateway: gateway);
      await controller.restore();

      await controller.disable();

      expect(controller.state.status, PushStatus.failed);
      expect(await store.read(SessionKeys.deviceId), 'device-7');
      expect(gateway.tokenDeleted, isFalse);
    });

    test('releaseForSignOut still clears the local state when the server is unreachable', () async {
      await store.write(SessionKeys.deviceId, 'device-7');
      server.unregisterStatus = 500;
      final controller = controllerFor(pushGateway: gateway);
      await controller.restore();

      await controller.releaseForSignOut();

      expect(gateway.tokenDeleted, isTrue);
      expect(await store.read(SessionKeys.deviceId), isNull);
      expect(controller.state.status, PushStatus.disabled);
    });

    test('a refreshed token is registered again while push is on', () async {
      final controller = controllerFor(pushGateway: gateway);
      await controller.enable();

      gateway.refreshTo('token-2');
      await _waitFor(() => server.registered.length == 2);

      expect(server.registered, ['token-1', 'token-2']);
    });

    test('a refreshed token does not switch push on for a device the user turned off', () async {
      final controller = controllerFor(pushGateway: gateway);

      gateway.refreshTo('token-3');
      await Future<void>.delayed(Duration.zero);

      expect(server.registered, isEmpty);
      expect(controller.state.status, PushStatus.disabled);
    });
  });
}

class _ThrowingGateway extends FakePushGateway {
  @override
  Future<bool> requestPermission() async => throw StateError('platform channel closed');
}

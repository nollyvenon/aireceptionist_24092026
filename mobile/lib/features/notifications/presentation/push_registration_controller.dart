import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/notifications/data/devices_repository.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';

/// Where this device stands with push notifications.
enum PushStatus { notConfigured, disabled, enabling, enabled, denied, failed }

@immutable
class PushRegistrationState {
  const PushRegistrationState({required this.status, this.message});

  final PushStatus status;
  final String? message;

  bool get isOn => status == PushStatus.enabled;

  bool get isBusy => status == PushStatus.enabling;
}

/// Turns push notifications on and off for this device and keeps the server's registration in step.
///
/// The server registration and the local device id are written together: the id is stored only after the server
/// accepted the token, so a failed registration never leaves a stale id behind.
class PushRegistrationController extends StateNotifier<PushRegistrationState> {
  PushRegistrationController({
    required PushGateway? gateway,
    required DevicesRepository devices,
    required SessionStore store,
    required String? platform,
  })  : _gateway = gateway,
        _devices = devices,
        _store = store,
        _platform = platform,
        super(
          gateway == null
              ? const PushRegistrationState(status: PushStatus.notConfigured, message: notConfiguredMessage)
              : const PushRegistrationState(status: PushStatus.disabled),
        ) {
    _tokenSubscription = gateway?.tokenRefreshes.listen(_onTokenRefreshed);
  }

  static const notConfiguredMessage = 'Push notifications are not set up in this build. See the mobile README.';
  static const deniedMessage = 'Notifications are turned off for VoiceDesk in this device settings.';
  static const noTokenMessage = 'This device could not get a push token. Try again later.';
  static const enablingMessage = 'Turning on push notifications...';
  static const enabledMessage = 'Push notifications are on for this device.';
  static const startFailedMessage = 'Push notifications could not start on this device.';
  static const enableFailedMessage = 'Push notifications could not be turned on. Try again.';
  static const disableFailedMessage = 'Push notifications could not be turned off. Try again.';

  final PushGateway? _gateway;
  final DevicesRepository _devices;
  final SessionStore _store;
  final String? _platform;
  StreamSubscription<String>? _tokenSubscription;

  PushRegistrationState get _unregistered => _gateway == null
      ? const PushRegistrationState(status: PushStatus.notConfigured, message: notConfiguredMessage)
      : const PushRegistrationState(status: PushStatus.disabled);

  /// Finds out whether this install is already registered. When it is, starts the platform SDK so that
  /// foreground pushes and token refreshes are handled from launch.
  Future<void> restore() async {
    final gateway = _gateway;
    if (gateway == null) {
      return;
    }
    final registered = await _store.read(SessionKeys.deviceId) != null;
    if (!registered) {
      _emit(_unregistered);
      return;
    }
    try {
      await gateway.initialize();
      _emit(const PushRegistrationState(status: PushStatus.enabled, message: enabledMessage));
    } on Object catch (error) {
      debugPrint('Push start failed: ${error.runtimeType}');
      _emit(const PushRegistrationState(status: PushStatus.failed, message: startFailedMessage));
    }
  }

  /// Asks for permission, gets a token, registers it with the server and stores the device id.
  Future<void> enable() async {
    final gateway = _gateway;
    final platform = _platform;
    if (gateway == null || platform == null) {
      _emit(_unregistered);
      return;
    }
    _emit(const PushRegistrationState(status: PushStatus.enabling, message: enablingMessage));
    try {
      await gateway.initialize();
      if (!await gateway.requestPermission()) {
        _emit(const PushRegistrationState(status: PushStatus.denied, message: deniedMessage));
        return;
      }
      final token = await gateway.currentToken();
      if (token == null || token.isEmpty) {
        _emit(const PushRegistrationState(status: PushStatus.failed, message: noTokenMessage));
        return;
      }
      await _register(token, platform);
      _emit(const PushRegistrationState(status: PushStatus.enabled, message: enabledMessage));
    } on ApiFailure catch (failure) {
      _emit(PushRegistrationState(status: PushStatus.failed, message: failure.message));
    } on Object catch (error) {
      debugPrint('Push enable failed: ${error.runtimeType}');
      _emit(const PushRegistrationState(status: PushStatus.failed, message: enableFailedMessage));
    }
  }

  /// Removes the server registration, then forgets the local token and device id.
  Future<void> disable() async {
    final deviceId = await _store.read(SessionKeys.deviceId);
    try {
      if (deviceId != null) {
        await _removeRegistration(deviceId);
      }
    } on ApiFailure catch (failure) {
      _emit(PushRegistrationState(status: PushStatus.failed, message: failure.message));
      return;
    }
    await _forgetLocally();
    _emit(_unregistered);
  }

  /// Runs when the account signs out or its session ends. Best effort: sign-out always completes locally.
  Future<void> releaseForSignOut() async {
    final deviceId = await _store.read(SessionKeys.deviceId);
    if (deviceId != null) {
      await _runQuietly(() => _removeRegistration(deviceId));
    }
    await _forgetLocally();
    _emit(_unregistered);
  }

  Future<void> _register(String token, String platform) async {
    final device = await _devices.register(pushToken: token, platform: platform);
    await _store.write(SessionKeys.deviceId, device.id);
  }

  /// A 404 means the server already dropped this registration, which is the state we want.
  Future<void> _removeRegistration(String deviceId) async {
    try {
      await _devices.unregister(deviceId);
    } on ApiFailure catch (failure) {
      if (failure.kind != ApiFailureKind.notFound) {
        rethrow;
      }
    }
  }

  Future<void> _forgetLocally() async {
    await _runQuietly(() async => _gateway?.deleteToken());
    await _store.delete(SessionKeys.deviceId);
  }

  /// The push service replaced this install's token. Re-register only when push is on, so a refresh never
  /// switches notifications on for a device the user turned off.
  void _onTokenRefreshed(String token) {
    final platform = _platform;
    if (!mounted || !state.isOn || platform == null) {
      return;
    }
    unawaited(_runQuietly(() => _register(token, platform)));
  }

  void _emit(PushRegistrationState next) {
    if (mounted) {
      state = next;
    }
  }

  /// Runs local cleanup that must not stop the caller. The failure is logged by type only.
  Future<void> _runQuietly(Future<void> Function() action) async {
    try {
      await action();
    } on Object catch (error) {
      debugPrint('Push cleanup skipped: ${error.runtimeType}');
    }
  }

  @override
  void dispose() {
    unawaited(_tokenSubscription?.cancel());
    super.dispose();
  }
}

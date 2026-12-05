import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Keeps the signed-in session's tokens. The production implementation uses the platform keystore.
abstract interface class SessionStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

/// Stores values in the platform keystore (Keychain, Keystore or the web's encrypted storage).
class SecureSessionStore implements SessionStore {
  const SecureSessionStore([this._storage = const FlutterSecureStorage()]);

  final FlutterSecureStorage _storage;

  @override
  Future<String?> read(String key) => _storage.read(key: key);

  @override
  Future<void> write(String key, String value) => _storage.write(key: key, value: value);

  @override
  Future<void> delete(String key) => _storage.delete(key: key);
}

/// Key names used in the session store.
abstract final class SessionKeys {
  static const accessToken = 'auth_token';
  static const refreshToken = 'auth_refresh_token';
  static const deviceId = 'push_device_id';
}

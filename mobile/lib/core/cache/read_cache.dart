import 'dart:convert';

import 'package:hive_flutter/hive_flutter.dart';

/// One saved response: the JSON body as the server sent it, and when it was saved.
class CachedEntry {
  const CachedEntry({required this.body, required this.savedAt});

  final String body;
  final DateTime savedAt;
}

/// Saved copies of GET responses, used when the device is offline. Writes are never cached.
abstract interface class ReadCache {
  Future<CachedEntry?> read(String key);
  Future<void> write(String key, String body, DateTime savedAt);
  Future<void> clear();
}

/// Hive-backed cache. Each entry is stored as one JSON document so the box stays a flat string map.
class HiveReadCache implements ReadCache {
  HiveReadCache(this._box);

  static const boxName = 'voicedesk_read_cache';

  /// Opens the cache box. Call after `Hive.initFlutter()`.
  static Future<HiveReadCache> open() async => HiveReadCache(await Hive.openBox<String>(boxName));

  final Box<String> _box;

  @override
  Future<CachedEntry?> read(String key) async {
    final stored = _box.get(key);
    if (stored == null) {
      return null;
    }
    final decoded = jsonDecode(stored) as Map<String, dynamic>;
    return CachedEntry(
      body: decoded['body'] as String,
      savedAt: DateTime.parse(decoded['saved_at'] as String),
    );
  }

  @override
  Future<void> write(String key, String body, DateTime savedAt) {
    return _box.put(
      key,
      jsonEncode({'body': body, 'saved_at': savedAt.toUtc().toIso8601String()}),
    );
  }

  /// Empties the cache. Called on sign-out so one person's data never shows for the next.
  @override
  Future<void> clear() => _box.clear();
}

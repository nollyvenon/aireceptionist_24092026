import 'dart:convert';

import 'package:voicedesk_mobile/core/cache/read_cache.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';

/// A value read from the server, or from the saved copy when the device is offline.
class CachedResult<T> {
  const CachedResult({required this.data, this.fromCache = false, this.savedAt});

  final T data;

  /// True when the server could not be reached and [data] is the saved copy.
  final bool fromCache;

  /// When the saved copy was written. Set for every successful server read as well.
  final DateTime? savedAt;
}

/// Reads through the server first. A successful read is saved; an unreachable server falls back to the
/// saved copy. Any other failure is raised unchanged, so a rejected request is never hidden behind old data.
class CachedReader {
  CachedReader({required ReadCache cache, DateTime Function()? clock})
      : _cache = cache,
        _clock = clock ?? DateTime.now;

  final ReadCache _cache;
  final DateTime Function() _clock;

  Future<CachedResult<T>> read<T>({
    required String key,
    required Future<Object?> Function() fetch,
    required T Function(Object? json) parse,
  }) async {
    final Object? json;
    try {
      json = await fetch();
    } catch (error) {
      final failure = ApiFailure.from(error);
      if (!failure.isOffline) {
        throw failure;
      }
      final saved = await _cache.read(key);
      if (saved == null) {
        throw failure;
      }
      return CachedResult<T>(
        data: parse(jsonDecode(saved.body)),
        fromCache: true,
        savedAt: saved.savedAt,
      );
    }
    final now = _clock();
    await _cache.write(key, jsonEncode(json), now);
    return CachedResult<T>(data: parse(json), savedAt: now);
  }
}

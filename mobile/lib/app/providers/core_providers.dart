import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/cache/read_cache.dart';

/// The offline read cache. main() opens it and overrides this provider before the app starts.
final readCacheProvider = Provider<ReadCache>((ref) {
  throw UnimplementedError('readCacheProvider is overridden in main() with the opened Hive cache');
});

/// Reads through the server and falls back to the saved copy when offline.
final cachedReaderProvider = Provider<CachedReader>((ref) {
  return CachedReader(cache: ref.watch(readCacheProvider));
});

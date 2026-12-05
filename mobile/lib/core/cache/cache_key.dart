/// Builds the cache key for a GET request: its path plus its query parameters in sorted order, so the
/// same request always maps to the same saved copy.
String cacheKey(String path, [Map<String, dynamic> query = const {}]) {
  final keys = query.keys.toList()..sort();
  final pairs = [for (final key in keys) if (query[key] != null) '$key=${query[key]}'];
  return pairs.isEmpty ? 'GET $path' : 'GET $path?${pairs.join('&')}';
}

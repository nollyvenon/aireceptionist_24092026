import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';

import '../../support/fakes.dart';

void main() {
  test('the read cache must be opened in main() before any screen asks for it', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);

    expect(() => container.read(readCacheProvider), throwsUnimplementedError);
  });

  test('the cached reader is built on the opened read cache', () {
    final container = ProviderContainer(
      overrides: [readCacheProvider.overrideWithValue(MemoryReadCache())],
    );
    addTearDown(container.dispose);

    expect(container.read(cachedReaderProvider), isA<CachedReader>());
  });
}

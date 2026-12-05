import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hive/hive.dart';
import 'package:voicedesk_mobile/core/cache/read_cache.dart';

void main() {
  late Directory directory;

  setUp(() {
    directory = Directory.systemTemp.createTempSync('voicedesk_read_cache_test');
    Hive.init(directory.path);
  });

  tearDown(() async {
    await Hive.close();
    directory.deleteSync(recursive: true);
  });

  test('stores a body with its save time and reads both back', () async {
    final cache = await HiveReadCache.open();
    final savedAt = DateTime.utc(2026, 12, 4, 9, 30);

    await cache.write('GET /v1/calls', '{"total":1}', savedAt);
    final entry = await cache.read('GET /v1/calls');

    expect(entry?.body, '{"total":1}');
    expect(entry?.savedAt.toUtc(), savedAt);
  });

  test('keeps the saved copy after the box is reopened', () async {
    final first = await HiveReadCache.open();
    await first.write('GET /v1/leads', '{"items":[]}', DateTime.utc(2026, 1, 2));
    await Hive.close();

    Hive.init(directory.path);
    final reopened = await HiveReadCache.open();

    expect((await reopened.read('GET /v1/leads'))?.body, '{"items":[]}');
  });

  test('returns null for a key that was never saved', () async {
    final cache = await HiveReadCache.open();

    expect(await cache.read('GET /v1/never'), isNull);
  });

  test('clear removes every saved copy', () async {
    final cache = await HiveReadCache.open();
    await cache.write('GET /v1/a', '{}', DateTime.utc(2026));
    await cache.write('GET /v1/b', '{}', DateTime.utc(2026));

    await cache.clear();

    expect(await cache.read('GET /v1/a'), isNull);
    expect(await cache.read('GET /v1/b'), isNull);
  });
}

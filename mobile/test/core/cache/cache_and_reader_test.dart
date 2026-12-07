import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';

import '../../support/fakes.dart';

void main() {
  group('cacheKey', () {
    test('is the path when there is no query', () {
      expect(cacheKey('/v1/calls'), 'GET /v1/calls');
    });

    test('sorts query keys and leaves out null values', () {
      expect(
        cacheKey('/v1/calls', {'status': 'open', 'page': 2, 'search': null}),
        'GET /v1/calls?page=2&status=open',
      );
    });

    test('drops the query marker when every value is null', () {
      expect(cacheKey('/v1/leads', {'status': null}), 'GET /v1/leads');
    });
  });

  group('CachedReader', () {
    final savedAt = DateTime.utc(2026, 12, 4, 9);

    test('reads through the server and saves the reply', () async {
      final cache = MemoryReadCache();
      final reader = CachedReader(cache: cache, clock: () => savedAt);

      final result = await reader.read<int>(
        key: 'GET /v1/x',
        fetch: () async => {'value': 4},
        parse: (json) => (json! as Map)['value'] as int,
      );

      expect(result.data, 4);
      expect(result.fromCache, isFalse);
      expect(result.savedAt, savedAt);
      expect(cache.entries['GET /v1/x']?.body, '{"value":4}');
    });

    test('falls back to the saved copy when the server cannot be reached', () async {
      final cache = MemoryReadCache();
      await cache.write('GET /v1/x', '{"value":8}', savedAt);
      final reader = CachedReader(cache: cache);

      final result = await reader.read<int>(
        key: 'GET /v1/x',
        fetch: () async => throw DioException(
          requestOptions: RequestOptions(path: '/v1/x'),
          type: DioExceptionType.connectionError,
        ),
        parse: (json) => (json! as Map)['value'] as int,
      );

      expect(result.data, 8);
      expect(result.fromCache, isTrue);
      expect(result.savedAt, savedAt);
    });

    test('rethrows the offline failure when nothing was saved', () async {
      final reader = CachedReader(cache: MemoryReadCache());

      await expectLater(
        reader.read<int>(
          key: 'GET /v1/none',
          fetch: () async => throw DioException(
            requestOptions: RequestOptions(path: '/v1/none'),
            type: DioExceptionType.connectionError,
          ),
          parse: (json) => 0,
        ),
        throwsA(isA<ApiFailure>().having((failure) => failure.isOffline, 'isOffline', isTrue)),
      );
    });

    test('never hides a rejected request behind an old copy', () async {
      final cache = MemoryReadCache();
      await cache.write('GET /v1/x', '{"value":8}', savedAt);
      final reader = CachedReader(cache: cache);

      await expectLater(
        reader.read<int>(
          key: 'GET /v1/x',
          fetch: () async => throw DioException(
            requestOptions: RequestOptions(path: '/v1/x'),
            type: DioExceptionType.badResponse,
            response: Response<Object?>(
              requestOptions: RequestOptions(path: '/v1/x'),
              statusCode: 403,
              data: {'detail': 'Your role cannot view this'},
            ),
          ),
          parse: (json) => 0,
        ),
        throwsA(isA<ApiFailure>().having((failure) => failure.kind, 'kind', ApiFailureKind.forbidden)),
      );
    });
  });
}

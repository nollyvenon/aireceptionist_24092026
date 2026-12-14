import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

const _secureStorageChannel =
    MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Returns one scripted response per call and records the requests it received.
class _StubAdapter implements HttpClientAdapter {
  _StubAdapter(this._respond);

  final ResponseBody Function(RequestOptions options) _respond;
  final List<RequestOptions> requests = [];

  @override
  Future<ResponseBody> fetch(RequestOptions options,
      Stream<Uint8List>? requestStream, Future<void>? cancelFuture) async {
    requests.add(options);
    return _respond(options);
  }

  @override
  void close({bool force = false}) {}
}

ResponseBody _json(int status, Object? body) => ResponseBody.fromString(
      body == null ? '' : jsonEncode(body),
      status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );

DioCrmHttp _client(_StubAdapter adapter,
    {required Map<String, String> storage, List<String>? deleted}) {
  final dio = Dio(BaseOptions(baseUrl: ApiClient.baseUrl))
    ..httpClientAdapter = adapter;
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(_secureStorageChannel, (call) async {
    final args = call.arguments as Map<Object?, Object?>?;
    final key = args?['key'] as String?;
    switch (call.method) {
      case 'read':
        return key == null ? null : storage[key];
      case 'write':
        storage[key!] = args!['value'] as String;
        return null;
      case 'delete':
        deleted?.add(key!);
        storage.remove(key);
        return null;
    }
    return null;
  });
  return DioCrmHttp(dio: dio, session: ApiClient());
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, null);
  });

  group('DioCrmHttp', () {
    test('returns the decoded body and sends the stored session token',
        () async {
      final adapter = _StubAdapter((_) => _json(200, {'ok': true}));
      final http = _client(adapter, storage: {'auth_token': 'session-1'});

      final body = await http.get('/v1/tasks', query: {'page_size': 100});

      expect(body, {'ok': true});
      expect(
          adapter.requests.single.headers['Authorization'], 'Bearer session-1');
      expect(adapter.requests.single.queryParameters, {'page_size': 100});
    });

    test('sends no Authorization header when there is no session', () async {
      final adapter = _StubAdapter((_) => _json(200, []));
      final http = _client(adapter, storage: {});

      await http.get('/v1/tasks');

      expect(adapter.requests.single.headers.containsKey('Authorization'),
          isFalse);
    });

    test('posts, patches and deletes with the request bodies', () async {
      final adapter = _StubAdapter((options) => _json(
          options.method == 'DELETE' ? 204 : 200, {'method': options.method}));
      final http = _client(adapter, storage: {});

      expect(await http.post('/v1/a', body: {'x': 1}), {'method': 'POST'});
      expect(await http.patch('/v1/a', body: {'y': 2}), {'method': 'PATCH'});
      await http.delete('/v1/a/1');

      expect(
          adapter.requests.map((r) => r.method), ['POST', 'PATCH', 'DELETE']);
      expect(adapter.requests[0].data, {'x': 1});
      expect(adapter.requests[1].data, {'y': 2});
    });

    test('shows the server detail for an HTTP error', () async {
      final http = _client(
        _StubAdapter((_) => _json(404, {'detail': 'Lead not found'})),
        storage: {},
      );

      expect(
        () => http.get('/v1/leads/x'),
        throwsA(isA<CrmException>()
            .having((e) => e.message, 'message', 'Lead not found')),
      );
    });

    test('joins validation messages from a list detail', () async {
      final http = _client(
        _StubAdapter((_) => _json(422, {
              'detail': [
                {'msg': 'name must not be blank'},
                {'msg': 'currency must be a three-letter ISO code in capitals'},
              ],
            })),
        storage: {},
      );

      expect(
        () => http.post('/v1/companies', body: {'name': ' '}),
        throwsA(isA<CrmException>().having(
          (e) => e.message,
          'message',
          'name must not be blank. currency must be a three-letter ISO code in capitals',
        )),
      );
    });

    test('falls back to a generic message when the server gives none',
        () async {
      final http = _client(_StubAdapter((_) => _json(500, null)), storage: {});

      expect(
        () => http.get('/v1/tasks'),
        throwsA(isA<CrmException>()
            .having((e) => e.message, 'message', kCrmFailed)),
      );
    });

    test('reports an unreachable server when no response arrives', () async {
      final http = _client(
        _StubAdapter((options) => throw DioException.connectionError(
              requestOptions: options,
              reason: 'refused',
            )),
        storage: {},
      );

      expect(
        () => http.get('/v1/tasks'),
        throwsA(isA<CrmException>()
            .having((e) => e.message, 'message', kCrmUnreachable)),
      );
    });

    test('a 401 clears the stored session', () async {
      final deleted = <String>[];
      final http = _client(
        _StubAdapter((_) => _json(401, {'detail': 'Not authenticated'})),
        storage: {'auth_token': 'expired'},
        deleted: deleted,
      );

      await expectLater(http.get('/v1/tasks'), throwsA(isA<CrmException>()));
      expect(deleted, ['auth_token']);
    });
  });

  group('crm helpers', () {
    test(
        'crmServerMessage reads string and list details and rejects anything else',
        () {
      expect(crmServerMessage({'detail': 'Nope'}), 'Nope');
      expect(crmServerMessage({'detail': '   '}), kCrmFailed);
      expect(
          crmServerMessage({
            'detail': [
              {'loc': []}
            ]
          }),
          kCrmFailed);
      expect(crmServerMessage('plain text'), kCrmFailed);
    });

    test('crmErrorText returns a CrmException message and hides other errors',
        () {
      expect(crmErrorText(const CrmException('Shown')), 'Shown');
      expect(crmErrorText(StateError('internal detail')), kCrmFailed);
      expect(const CrmException('as text').toString(), 'as text');
    });

    test('crmDateTime treats naive values as UTC and keeps offsets', () {
      expect(crmDateTime(null), isNull);
      expect(crmDateTime(''), isNull);
      expect(crmDateTime(42), isNull);
      expect(crmDateTime('not a date'), isNull);
      expect(crmDateTime('2026-12-01T10:00:00'),
          DateTime.parse('2026-12-01T10:00:00Z').toLocal());
      expect(crmDateTime('2026-12-01T10:00:00Z'),
          DateTime.parse('2026-12-01T10:00:00Z').toLocal());
      expect(crmDateTime('2026-12-01T10:00:00+02:00'),
          DateTime.parse('2026-12-01T10:00:00+02:00').toLocal());
    });

    test('crmMap and crmItems reject unexpected shapes', () {
      expect(crmMap({'a': 1}), {'a': 1});
      expect(() => crmMap(['x']), throwsA(isA<CrmException>()));
      expect(
          crmItems([
            {'a': 1},
            'skip'
          ]),
          [
            {'a': 1}
          ]);
      expect(() => crmItems({'a': 1}), throwsA(isA<CrmException>()));
    });

    test('crmInt and crmText handle missing and mixed values', () {
      expect(crmInt(3.9), 3);
      expect(crmInt('3'), 0);
      expect(crmInt(null), 0);
      expect(crmText(null), isNull);
      expect(crmText(250.5), '250.5');
    });
  });
}

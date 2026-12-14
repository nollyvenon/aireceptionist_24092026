import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Answers every request with an empty JSON object and records the methods used.
class _RecordingAdapter implements HttpClientAdapter {
  final List<RequestOptions> requests = [];

  @override
  Future<ResponseBody> fetch(RequestOptions options, Stream<Uint8List>? requestStream,
      Future<void>? cancelFuture) async {
    requests.add(options);
    return ResponseBody.fromString(
      jsonEncode({'ok': true}),
      200,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, (call) async => null);
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, null);
  });

  test('every feature targets the same API root', () {
    expect(ApiClient.baseUrl, 'http://localhost:8000/api');
    expect(ApiClient().http.options.baseUrl, ApiClient.baseUrl);
  });

  test('ApiClient is a single shared instance', () {
    expect(identical(ApiClient(), ApiClient()), isTrue);
  });

  test('each verb is sent with its own HTTP method', () async {
    final adapter = _RecordingAdapter();
    final client = ApiClient();
    final previous = client.http.httpClientAdapter;
    client.http.httpClientAdapter = adapter;
    addTearDown(() => client.http.httpClientAdapter = previous);

    await client.get<dynamic>('/v1/a', queryParameters: {'page': 1});
    await client.post<dynamic>('/v1/b', data: {'x': 1}, queryParameters: {'q': 'y'});
    await client.put<dynamic>('/v1/c', data: {'x': 2});
    await client.patch<dynamic>('/v1/d', data: {'status': 'won'});
    await client.delete<dynamic>('/v1/e');

    expect(adapter.requests.map((r) => r.method).toList(), ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']);
    expect(adapter.requests.first.queryParameters, {'page': 1});
    expect(adapter.requests[3].data, {'status': 'won'});
    expect(adapter.requests.last.uri.path, '/api/v1/e');
  });
}

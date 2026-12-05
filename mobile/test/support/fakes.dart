import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/cache/read_cache.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';

/// Answers one request. Tests script the backend with these instead of opening sockets.
typedef Reply = FutureOr<ResponseBody> Function(RequestOptions options);

/// Records every request and answers with the scripted reply. No network is used.
class FakeAdapter implements HttpClientAdapter {
  FakeAdapter(this._reply);

  final Reply _reply;
  final List<RequestOptions> requests = [];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    return _reply(options);
  }

  @override
  void close({bool force = false}) {}
}

/// A JSON response with the given status.
ResponseBody jsonReply(Object? body, {int status = 200}) {
  return ResponseBody.fromString(
    jsonEncode(body),
    status,
    headers: {
      Headers.contentTypeHeader: [Headers.jsonContentType],
    },
  );
}

/// A transport failure: the server could not be reached. It throws, so it can be passed as a [Reply].
Never unreachable(RequestOptions options) {
  throw DioException(requestOptions: options, type: DioExceptionType.connectionError);
}

/// An in-memory session store, so tests never touch the platform keystore.
class MemorySessionStore implements SessionStore {
  final Map<String, String> values = {};

  @override
  Future<String?> read(String key) async => values[key];

  @override
  Future<void> write(String key, String value) async => values[key] = value;

  @override
  Future<void> delete(String key) async => values.remove(key);
}

/// An in-memory read cache with the same contract as the Hive-backed one.
class MemoryReadCache implements ReadCache {
  final Map<String, CachedEntry> entries = {};

  @override
  Future<CachedEntry?> read(String key) async => entries[key];

  @override
  Future<void> write(String key, String body, DateTime savedAt) async {
    entries[key] = CachedEntry(body: body, savedAt: savedAt);
  }

  @override
  Future<void> clear() async => entries.clear();
}

/// An [ApiClient] wired to a fake adapter. Paths are relative to the test base URL.
ApiClient apiFor(
  FakeAdapter adapter, {
  MemorySessionStore? store,
  void Function()? onSessionExpired,
}) {
  final dio = Dio(BaseOptions(baseUrl: 'http://test.local/api'));
  dio.httpClientAdapter = adapter;
  return ApiClient(dio: dio, store: store ?? MemorySessionStore(), onSessionExpired: onSessionExpired);
}

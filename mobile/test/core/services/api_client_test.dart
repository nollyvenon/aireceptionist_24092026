import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';

import '../../support/fakes.dart';

void main() {
  late MemorySessionStore store;

  setUp(() {
    store = MemorySessionStore();
  });

  group('ApiClient requests', () {
    test('attaches the stored access token as a bearer header', () async {
      store.values[SessionKeys.accessToken] = 'access-1';
      final adapter = FakeAdapter((_) => jsonReply({'ok': true}));
      final api = apiFor(adapter, store: store);

      await api.get<Object?>('/v1/calls');

      expect(adapter.requests.single.headers['Authorization'], 'Bearer access-1');
    });

    test('sends no authorization header when signed out', () async {
      final adapter = FakeAdapter((_) => jsonReply({'ok': true}));
      final api = apiFor(adapter, store: store);

      await api.get<Object?>('/v1/calls');

      expect(adapter.requests.single.headers.containsKey('Authorization'), isFalse);
    });

    test('forwards get query parameters and each write verb', () async {
      final adapter = FakeAdapter((_) => jsonReply({'ok': true}));
      final api = apiFor(adapter, store: store);

      await api.get<Object?>('/v1/calls', queryParameters: {'page': 2});
      await api.post<Object?>('/v1/calls/outbound', data: {'a': 1});
      await api.patch<Object?>('/v1/leads/1', data: {'b': 2});
      await api.put<Object?>('/v1/providers/twilio', data: {'c': 3});
      await api.delete<Object?>('/v1/devices/1');

      expect(adapter.requests.map((request) => request.method).toList(), ['GET', 'POST', 'PATCH', 'PUT', 'DELETE']);
      expect(adapter.requests.first.queryParameters, {'page': 2});
      expect(adapter.requests[1].data, {'a': 1});
    });
  });

  group('ApiClient token recovery', () {
    test('refreshes an expired access token once and replays the request', () async {
      store.values[SessionKeys.accessToken] = 'old';
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      final adapter = FakeAdapter((options) {
        if (options.path == '/v1/auth/refresh') {
          return jsonReply({'access_token': 'new'});
        }
        final authorised = options.headers['Authorization'] == 'Bearer new';
        return authorised ? jsonReply({'total': 3}) : jsonReply({'detail': 'expired'}, status: 401);
      });
      final api = apiFor(adapter, store: store);

      final response = await api.get<Map<String, dynamic>>('/v1/calls');

      expect(response.data, {'total': 3});
      expect(store.values[SessionKeys.accessToken], 'new');
      expect(adapter.requests.where((request) => request.path == '/v1/auth/refresh'), hasLength(1));
    });

    test('shares one refresh between concurrent requests that both hit 401', () async {
      store.values[SessionKeys.accessToken] = 'old';
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      final adapter = FakeAdapter((options) {
        if (options.path == '/v1/auth/refresh') {
          return jsonReply({'access_token': 'new'});
        }
        return options.headers['Authorization'] == 'Bearer new'
            ? jsonReply({'ok': true})
            : jsonReply({'detail': 'expired'}, status: 401);
      });
      final api = apiFor(adapter, store: store);

      await Future.wait([api.get<Object?>('/v1/a'), api.get<Object?>('/v1/b')]);

      expect(adapter.requests.where((request) => request.path == '/v1/auth/refresh'), hasLength(1));
    });

    test('ends the session and reports it when the refresh is refused', () async {
      store.values[SessionKeys.accessToken] = 'old';
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      var expired = 0;
      final adapter = FakeAdapter((options) {
        if (options.path == '/v1/auth/refresh') {
          return jsonReply({'detail': 'revoked'}, status: 401);
        }
        return jsonReply({'detail': 'expired'}, status: 401);
      });
      final api = apiFor(adapter, store: store, onSessionExpired: () => expired++);

      await expectLater(api.get<Object?>('/v1/calls'), throwsA(isA<DioException>()));

      expect(expired, 1);
      expect(store.values, isEmpty);
    });

    test('ends the session when there is no refresh token to try', () async {
      store.values[SessionKeys.accessToken] = 'old';
      var expired = 0;
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'expired'}, status: 401));
      final api = apiFor(adapter, store: store, onSessionExpired: () => expired++);

      await expectLater(api.get<Object?>('/v1/calls'), throwsA(isA<DioException>()));

      expect(expired, 1);
      expect(adapter.requests.where((request) => request.path == '/v1/auth/refresh'), isEmpty);
    });

    test('ends the session when the refresh reply has no usable access token', () async {
      store.values[SessionKeys.accessToken] = 'old';
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      var expired = 0;
      final adapter = FakeAdapter((options) {
        if (options.path == '/v1/auth/refresh') {
          return jsonReply({'access_token': ''});
        }
        return jsonReply({'detail': 'expired'}, status: 401);
      });
      final api = apiFor(adapter, store: store, onSessionExpired: () => expired++);

      await expectLater(api.get<Object?>('/v1/calls'), throwsA(isA<DioException>()));

      expect(expired, 1);
    });

    test('does not try to refresh after a 401 from an auth endpoint', () async {
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'Invalid email or password'}, status: 401));
      final api = apiFor(adapter, store: store);

      await expectLater(
        api.post<Object?>('/v1/auth/login', data: {'email': 'a@b.c'}),
        throwsA(isA<DioException>()),
      );

      expect(adapter.requests, hasLength(1));
    });

    test('does not pass a non-401 failure to the refresh path', () async {
      store.values[SessionKeys.accessToken] = 'old';
      store.values[SessionKeys.refreshToken] = 'refresh-1';
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'boom'}, status: 500));
      final api = apiFor(adapter, store: store);

      await expectLater(api.get<Object?>('/v1/calls'), throwsA(isA<DioException>()));

      expect(adapter.requests, hasLength(1));
    });
  });

  group('ApiClient token storage', () {
    test('stores, reads and clears both tokens', () async {
      final api = apiFor(FakeAdapter((_) => jsonReply({})), store: store);

      await api.setToken('access-9');
      await api.setRefreshToken('refresh-9');

      expect(await api.getToken(), 'access-9');
      expect(await api.getRefreshToken(), 'refresh-9');

      await api.clearToken();

      expect(await api.getToken(), isNull);
      expect(await api.getRefreshToken(), isNull);
    });
  });
}

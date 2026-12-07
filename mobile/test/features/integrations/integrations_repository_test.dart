import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/integrations/data/integrations_repository.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';

/// Test double for the HTTP layer. The repository only calls `get`; every other call fails loudly.
class _FakeApiClient implements ApiClient {
  _FakeApiClient({this.body, this.failure});

  final Object? body;
  final DioException? failure;
  final List<String> paths = [];

  @override
  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? queryParameters}) async {
    paths.add(path);
    final error = failure;
    if (error != null) {
      throw error;
    }
    return Response<T>(
      requestOptions: RequestOptions(path: path),
      data: body as T?,
      statusCode: 200,
    );
  }

  @override
  Future<Response<T>> post<T>(String path, {dynamic data, Map<String, dynamic>? queryParameters}) {
    throw UnsupportedError('The integrations status view only reads');
  }

  @override
  Future<Response<T>> put<T>(String path, {dynamic data}) {
    throw UnsupportedError('The integrations status view only reads');
  }

  @override
  Future<Response<T>> delete<T>(String path) {
    throw UnsupportedError('The integrations status view only reads');
  }

  @override
  Future<void> setToken(String token) {
    throw UnsupportedError('The integrations status view does not touch the session');
  }

  @override
  Future<String?> getToken() {
    throw UnsupportedError('The integrations status view does not touch the session');
  }

  @override
  Future<void> clearToken() {
    throw UnsupportedError('The integrations status view does not touch the session');
  }
}

DioException _httpError(int status) {
  final options = RequestOptions(path: '/v1/integrations');
  return DioException(
    requestOptions: options,
    response: Response<dynamic>(requestOptions: options, statusCode: status),
    type: DioExceptionType.badResponse,
  );
}

Map<String, dynamic> _item() {
  return {
    'provider': 'slack',
    'label': 'Slack',
    'description': 'Post booking alerts to a channel.',
    'kind': 'notification',
    'auth': 'webhook_url',
    'available': true,
    'status': 'not_connected',
    'external_account': null,
    'connected_at': null,
    'last_synced_at': null,
    'last_error': null,
    'events': <String>[],
    'linked_records': null,
  };
}

void main() {
  group('IntegrationsRepository.fetchAll', () {
    test('reads the items from the status endpoint', () async {
      final client = _FakeApiClient(body: {
        'items': [_item()],
      });

      final items = await IntegrationsRepository(apiClient: client).fetchAll();

      expect(client.paths, ['/v1/integrations']);
      expect(items, hasLength(1));
      expect(items.single.provider, 'slack');
      expect(items.single.kind, IntegrationKind.notification);
    });

    test('returns an empty list when the workspace has no integrations', () async {
      final client = _FakeApiClient(body: {'items': <dynamic>[]});

      final items = await IntegrationsRepository(apiClient: client).fetchAll();

      expect(items, isEmpty);
    });

    test('explains a workspace where the integrations module is off', () async {
      final client = _FakeApiClient(failure: _httpError(404));

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(
          isA<IntegrationsException>().having(
            (e) => e.message,
            'message',
            'Integrations are not turned on for this workspace.',
          ),
        ),
      );
    });

    test('asks for a fresh sign-in when the session is no longer valid', () async {
      final client = _FakeApiClient(failure: _httpError(401));

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(isA<IntegrationsException>().having((e) => e.message, 'message', 'Sign in again to view integrations.')),
      );
    });

    test('says when the user may not see integrations', () async {
      final client = _FakeApiClient(failure: _httpError(403));

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(
          isA<IntegrationsException>().having(
            (e) => e.message,
            'message',
            'You do not have access to integrations.',
          ),
        ),
      );
    });

    test('gives a connection hint for any other failure, including one with no response', () async {
      final noResponse = DioException(
        requestOptions: RequestOptions(path: '/v1/integrations'),
        type: DioExceptionType.connectionError,
      );
      final client = _FakeApiClient(failure: noResponse);

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(
          isA<IntegrationsException>().having(
            (e) => e.message,
            'message',
            'Could not load integrations. Check your connection and try again.',
          ),
        ),
      );
    });

    test('reports a response that is not an object', () async {
      final client = _FakeApiClient(body: ['not', 'an', 'object']);

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(
          isA<IntegrationsException>().having(
            (e) => e.message,
            'message',
            'The server sent integrations in an unexpected format.',
          ),
        ),
      );
    });

    test('reports a response without an items list', () async {
      final client = _FakeApiClient(body: <String, dynamic>{'data': <dynamic>[]});

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(isA<IntegrationsException>()),
      );
    });

    test('reports an item that is not an object', () async {
      final client = _FakeApiClient(body: {
        'items': ['slack'],
      });

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(isA<IntegrationsException>()),
      );
    });

    test('reports an item the app cannot describe truthfully', () async {
      final bad = _item()..['status'] = 'paused';
      final client = _FakeApiClient(body: {
        'items': [bad],
      });

      await expectLater(
        IntegrationsRepository(apiClient: client).fetchAll(),
        throwsA(
          isA<IntegrationsException>().having(
            (e) => e.message,
            'message',
            'The server sent integrations in an unexpected format.',
          ),
        ),
      );
    });

    test('exposes the message as its string form', () {
      const error = IntegrationsException('Nope');

      expect(error.toString(), 'Nope');
    });
  });
}

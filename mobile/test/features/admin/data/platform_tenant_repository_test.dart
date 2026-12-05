import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/admin/data/platform_tenant_repository.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_admin_exception.dart';

const _connectionFallback = 'The request could not be completed. Check your connection and try again.';
const _serverFallback = 'The server could not complete the request. Try again.';

Map<String, dynamic> _emptyPage() => {'items': <Object>[], 'total': 0, 'limit': 25, 'offset': 0};

Map<String, dynamic> _onePage() => {
      'items': [
        {
          'id': 't1',
          'name': 'Acme Dental',
          'slug': 'acme-dental',
          'email': 'owner@acme.example.com',
          'plan': 'starter',
          'is_active': true,
          'suspended_at': null,
          'suspension_reason': null,
          'created_at': null,
        },
      ],
      'total': 1,
      'limit': 25,
      'offset': 0,
    };

DioException _dioError(int? status, Object? data) {
  final options = RequestOptions(path: '/v1/platform/tenants');
  return DioException(
    requestOptions: options,
    response: status == null ? null : Response<dynamic>(requestOptions: options, statusCode: status, data: data),
  );
}

/// Records each request and answers with scripted data, or throws the scripted error.
class _FakeApi implements ApiClient {
  final List<String> calls = [];
  final List<Map<String, dynamic>?> queries = [];
  final List<Object?> bodies = [];
  Object? nextData;
  Object? nextError;

  Future<Response<T>> _respond<T>(String path) async {
    final error = nextError;
    if (error != null) throw error;
    return Response<T>(requestOptions: RequestOptions(path: path), data: nextData as T, statusCode: 200);
  }

  @override
  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? queryParameters}) {
    calls.add('GET $path');
    queries.add(queryParameters);
    return _respond<T>(path);
  }

  @override
  Future<Response<T>> post<T>(String path, {dynamic data, Map<String, dynamic>? queryParameters}) {
    calls.add('POST $path');
    bodies.add(data);
    return _respond<T>(path);
  }

  @override
  Future<Response<T>> put<T>(String path, {dynamic data}) {
    calls.add('PUT $path');
    bodies.add(data);
    return _respond<T>(path);
  }

  @override
  Future<Response<T>> delete<T>(String path) {
    calls.add('DELETE $path');
    return _respond<T>(path);
  }

  @override
  Future<void> setToken(String token) async => calls.add('setToken');

  @override
  Future<String?> getToken() async => null;

  @override
  Future<void> clearToken() async => calls.add('clearToken');
}

void main() {
  late _FakeApi api;
  late PlatformTenantRepository repository;

  setUp(() {
    api = _FakeApi();
    repository = PlatformTenantRepository(api);
  });

  group('listTenants', () {
    test('requests one page with the trimmed search text and the paging values', () async {
      api.nextData = _onePage();

      final page = await repository.listTenants(query: '  acme  ', limit: 25, offset: 50);

      expect(api.calls, ['GET /v1/platform/tenants']);
      expect(api.queries.single, {'q': 'acme', 'limit': 25, 'offset': 50});
      expect(page.items.single.name, 'Acme Dental');
      expect(page.total, 1);
    });

    test('uses an empty search and the first page when nothing is given', () async {
      api.nextData = _emptyPage();

      final page = await repository.listTenants();

      expect(api.queries.single, {'q': '', 'limit': 25, 'offset': 0});
      expect(page.items, isEmpty);
    });

    test('reports an unexpected response shape as a platform admin error', () async {
      api.nextData = 'not json';

      await expectLater(
        repository.listTenants(),
        throwsA(
          isA<PlatformAdminException>().having(
            (error) => error.message,
            'message',
            'The server sent an unexpected response.',
          ),
        ),
      );
    });

    test('shows the server explanation when the request is refused', () async {
      api.nextError = _dioError(403, {'detail': 'Not enough permissions'});

      await expectLater(
        repository.listTenants(),
        throwsA(
          isA<PlatformAdminException>().having((error) => error.message, 'message', 'Not enough permissions'),
        ),
      );
    });

    test('shows the connection fallback when the failure has no response', () async {
      api.nextError = _dioError(null, null);

      await expectLater(
        repository.listTenants(),
        throwsA(isA<PlatformAdminException>().having((error) => error.message, 'message', _connectionFallback)),
      );
    });

    test('ignores a server explanation that is not text and says the server did not complete the request', () async {
      api.nextError = _dioError(422, {'detail': 42});

      await expectLater(
        repository.listTenants(),
        throwsA(isA<PlatformAdminException>().having((error) => error.message, 'message', _serverFallback)),
      );
    });

    test('treats a validation list as no explanation', () async {
      api.nextError = _dioError(422, {
        'detail': [
          {'loc': ['body', 'reason'], 'msg': 'too short'},
        ],
      });

      await expectLater(
        repository.suspend('t1', 'ab'),
        throwsA(isA<PlatformAdminException>().having((error) => error.message, 'message', _serverFallback)),
      );
    });

    test('ignores a server body that is not an object', () async {
      api.nextError = _dioError(500, 'Internal Server Error');

      await expectLater(
        repository.listTenants(),
        throwsA(isA<PlatformAdminException>().having((error) => error.message, 'message', _serverFallback)),
      );
    });

    test('passes failures that are not network failures through unchanged', () async {
      api.nextError = StateError('unexpected');

      await expectLater(repository.listTenants(), throwsA(isA<StateError>()));
    });
  });

  group('suspend', () {
    test('suspends the tenant with the trimmed reason', () async {
      api.nextData = {'id': 't1'};

      await repository.suspend('t1', '  Chargeback  ');

      expect(api.calls, ['POST /v1/platform/tenants/t1/suspend']);
      expect(api.bodies.single, {'reason': 'Chargeback'});
    });

    test('shows the refusal reason from the server', () async {
      api.nextError = _dioError(409, {'detail': 'You cannot suspend the workspace you administer the platform from'});

      await expectLater(
        repository.suspend('t1', 'Fraud'),
        throwsA(
          isA<PlatformAdminException>().having(
            (error) => error.message,
            'message',
            'You cannot suspend the workspace you administer the platform from',
          ),
        ),
      );
    });
  });

  group('reactivate', () {
    test('reactivates the tenant', () async {
      api.nextData = {'id': 't2'};

      await repository.reactivate('t2');

      expect(api.calls, ['POST /v1/platform/tenants/t2/reactivate']);
      expect(api.bodies.single, isNull);
    });

    test('shows the connection fallback when the request fails without a response', () async {
      api.nextError = _dioError(null, null);

      await expectLater(
        repository.reactivate('t2'),
        throwsA(isA<PlatformAdminException>().having((error) => error.message, 'message', _connectionFallback)),
      );
    });
  });
}

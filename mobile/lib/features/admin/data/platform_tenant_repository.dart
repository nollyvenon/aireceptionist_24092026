import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_admin_exception.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_tenant.dart';

const _connectionFallback = 'The request could not be completed. Check your connection and try again.';
const _serverFallback = 'The server could not complete the request. Try again.';
const _unexpectedResponse = 'The server sent an unexpected response.';

/// Calls the platform console endpoints under `/api/v1/platform`. The server authorises every call
/// (platform administrators only); this class only moves data and turns failures into messages.
class PlatformTenantRepository {
  PlatformTenantRepository(this._api);

  final ApiClient _api;

  Future<TenantPage> listTenants({String query = '', int limit = 25, int offset = 0}) async {
    final response = await _guard(
      () => _api.get<dynamic>(
        '/v1/platform/tenants',
        queryParameters: {'q': query.trim(), 'limit': limit, 'offset': offset},
      ),
    );
    return TenantPage.fromJson(_asMap(response.data));
  }

  Future<void> suspend(String tenantId, String reason) async {
    await _guard(
      () => _api.post<dynamic>(
        '/v1/platform/tenants/$tenantId/suspend',
        data: {'reason': reason.trim()},
      ),
    );
  }

  Future<void> reactivate(String tenantId) async {
    await _guard(() => _api.post<dynamic>('/v1/platform/tenants/$tenantId/reactivate'));
  }

  Future<Response<T>> _guard<T>(Future<Response<T>> Function() request) async {
    try {
      return await request();
    } on DioException catch (error) {
      final fallback = error.response == null ? _connectionFallback : _serverFallback;
      throw PlatformAdminException(_serverMessage(error) ?? fallback);
    }
  }

  static String? _serverMessage(DioException error) {
    final data = error.response?.data;
    if (data is Map && data['detail'] is String) {
      return data['detail'] as String;
    }
    return null;
  }

  static Map<String, dynamic> _asMap(Object? data) {
    if (data is Map<String, dynamic>) {
      return data;
    }
    throw const PlatformAdminException(_unexpectedResponse);
  }
}

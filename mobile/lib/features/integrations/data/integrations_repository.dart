import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';

/// A failure the integrations screen can show to the user as it is.
class IntegrationsException implements Exception {
  const IntegrationsException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// Reads the workspace's integration status from `GET /v1/integrations`.
class IntegrationsRepository {
  IntegrationsRepository({ApiClient? apiClient}) : _apiClient = apiClient ?? ApiClient();

  final ApiClient _apiClient;

  Future<List<IntegrationStatus>> fetchAll() async {
    try {
      final response = await _apiClient.get<dynamic>('/v1/integrations');
      return _parse(response.data);
    } on DioException catch (error) {
      throw IntegrationsException(_messageFor(error));
    } on FormatException {
      throw const IntegrationsException('The server sent integrations in an unexpected format.');
    }
  }

  List<IntegrationStatus> _parse(dynamic data) {
    if (data is! Map<String, dynamic>) {
      throw const FormatException('Expected an object');
    }
    final items = data['items'];
    if (items is! List<dynamic>) {
      throw const FormatException('Missing "items" list');
    }
    return items.map((item) {
      if (item is! Map<String, dynamic>) {
        throw const FormatException('Expected an object');
      }
      return IntegrationStatus.fromJson(item);
    }).toList(growable: false);
  }

  String _messageFor(DioException error) {
    switch (error.response?.statusCode) {
      case 401:
        return 'Sign in again to view integrations.';
      case 403:
        return 'You do not have access to integrations.';
      case 404:
        return 'Integrations are not turned on for this workspace.';
      default:
        return 'Could not load integrations. Check your connection and try again.';
    }
  }
}

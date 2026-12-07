import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/automations/domain/automation_models.dart';

/// Performs a GET against the API and returns the decoded JSON body.
typedef JsonGet = Future<dynamic> Function(
  String path, {
  Map<String, dynamic>? queryParameters,
});

Future<dynamic> _apiClientGet(
  String path, {
  Map<String, dynamic>? queryParameters,
}) async {
  final response = await ApiClient().get<dynamic>(path, queryParameters: queryParameters);
  return response.data;
}

/// A failure that is safe to show to the person: the server's own message, or a fixed fallback.
class AutomationsException implements Exception {
  const AutomationsException(this.message);

  final String message;

  @override
  String toString() => message;
}

class AutomationsRepository {
  AutomationsRepository({JsonGet? get}) : _get = get ?? _apiClientGet;

  final JsonGet _get;

  Future<List<AutomationRule>> fetchRules() {
    return _load(
      'Automations could not be loaded.',
      () async {
        final data = await _get('/v1/automations', queryParameters: {'page_size': 100});
        return _items(data).map(AutomationRule.fromJson).toList(growable: false);
      },
    );
  }

  Future<List<AutomationRun>> fetchRuns({String? status}) {
    return _load(
      'The run history could not be loaded.',
      () async {
        final query = <String, dynamic>{'page_size': 50};
        if (status != null && status.isNotEmpty) {
          query['status'] = status;
        }
        final data = await _get('/v1/automations/runs', queryParameters: query);
        return _items(data).map(AutomationRun.fromJson).toList(growable: false);
      },
    );
  }

  Future<T> _load<T>(String fallback, Future<T> Function() action) async {
    try {
      return await action();
    } on DioException catch (error) {
      throw AutomationsException(_serverMessage(error) ?? fallback);
    } catch (_) {
      // Malformed responses and other failures get the fallback, never the raw error text.
      throw AutomationsException(fallback);
    }
  }

  List<Map<String, dynamic>> _items(dynamic data) {
    final items = (data as Map<String, dynamic>)['items'] as List<dynamic>;
    return items.cast<Map<String, dynamic>>();
  }

  String? _serverMessage(DioException error) {
    final data = error.response?.data;
    if (data is Map && data['detail'] is String) {
      return data['detail'] as String;
    }
    return null;
  }
}

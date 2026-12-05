import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/features/automations/data/automations_repository.dart';

typedef GetHandler = Future<dynamic> Function(
  String path,
  Map<String, dynamic>? query,
);

/// Stands in for the network. Records each request so tests can assert on paths and filters.
class RecordingGet {
  RecordingGet(this.handler);

  final GetHandler handler;
  final List<(String, Map<String, dynamic>?)> calls = [];

  Future<dynamic> call(String path, {Map<String, dynamic>? queryParameters}) {
    calls.add((path, queryParameters));
    return handler(path, queryParameters);
  }

  int countFor(String path) => calls.where((call) => call.$1 == path).length;

  AutomationsRepository repository() => AutomationsRepository(get: call);
}

Map<String, dynamic> ruleJson({
  String id = 'rule-1',
  String name = 'Welcome',
  String trigger = 'lead.created',
  bool isActive = true,
  String? description,
  int executions = 2,
  String? lastExecuted,
  String? nextRunAt,
}) {
  return {
    'id': id,
    'name': name,
    'description': description,
    'trigger': trigger,
    'trigger_config': <String, dynamic>{},
    'conditions': <dynamic>[],
    'actions': <dynamic>[],
    'is_active': isActive,
    'executions': executions,
    'last_executed': lastExecuted,
    'next_run_at': nextRunAt,
    'created_by': null,
    'created_at': null,
    'updated_at': null,
  };
}

Map<String, dynamic> runJson({
  String id = 'run-1',
  String automationName = 'Welcome',
  String trigger = 'lead.created',
  String status = 'failed',
  String? reason,
  String? lastError,
  int attempts = 4,
  int manualRetries = 0,
  String createdAt = '2026-12-04T08:00:00',
}) {
  return {
    'id': id,
    'automation_id': 'rule-1',
    'automation_name': automationName,
    'trigger': trigger,
    'status': status,
    'reason': reason,
    'subject_type': 'lead',
    'subject_id': null,
    'contact_id': null,
    'attempts': attempts,
    'manual_retries': manualRetries,
    'last_error': lastError,
    'created_at': createdAt,
    'updated_at': createdAt,
    'completed_at': null,
  };
}

Map<String, dynamic> pageOf(List<Map<String, dynamic>> items) {
  return {'total': items.length, 'page': 1, 'page_size': 50, 'items': items};
}

DioException serverError(String detail, {int status = 404}) {
  final request = RequestOptions(path: '/v1/automations');
  return DioException(
    requestOptions: request,
    response: Response<dynamic>(
      requestOptions: request,
      statusCode: status,
      data: {'detail': detail},
    ),
  );
}

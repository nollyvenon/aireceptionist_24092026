import 'package:flutter/foundation.dart';

/// Automation rules and run history as the API returns them (backend/app/schemas/automations.py).

/// Trigger labels mirror the backend catalog (backend/app/services/automations/catalog.py).
/// The mobile app shows read-only lists, so it does not fetch the catalog.
const Map<String, String> _triggerLabels = {
  'lead.created': 'New lead',
  'call.missed': 'Missed call',
  'call.completed': 'Completed call',
  'deal.stage_changed': 'Deal stage changed',
  'schedule.recurring': 'On a schedule',
};

/// Run statuses the API can return, in the order the filter shows them.
const List<String> runStatuses = [
  'queued',
  'running',
  'retrying',
  'succeeded',
  'failed',
  'skipped',
];

String triggerLabel(String key) => _triggerLabels[key] ?? key;

final RegExp _hasZoneMarker = RegExp(r'([zZ]|[+-]\d{2}:?\d{2})$');

/// The API stores times as naive UTC. Without a zone marker Dart would read them as local time,
/// so the marker is added first and the result is converted to the device's local time.
DateTime? parseUtc(Object? value) {
  if (value is! String || value.isEmpty) return null;
  final parsed = DateTime.tryParse(_hasZoneMarker.hasMatch(value) ? value : '${value}Z');
  return parsed?.toLocal();
}

DateTime _requiredUtc(Map<String, dynamic> json, String key) {
  final parsed = parseUtc(json[key]);
  if (parsed == null) {
    throw FormatException('Missing or invalid time for $key');
  }
  return parsed;
}

@immutable
class AutomationRule {
  const AutomationRule({
    required this.id,
    required this.name,
    required this.trigger,
    required this.isActive,
    required this.executions,
    this.description,
    this.lastExecuted,
    this.nextRunAt,
  });

  factory AutomationRule.fromJson(Map<String, dynamic> json) {
    return AutomationRule(
      id: json['id'] as String,
      name: json['name'] as String,
      description: json['description'] as String?,
      trigger: json['trigger'] as String,
      isActive: json['is_active'] as bool,
      executions: json['executions'] as int,
      lastExecuted: parseUtc(json['last_executed']),
      nextRunAt: parseUtc(json['next_run_at']),
    );
  }

  final String id;
  final String name;
  final String? description;
  final String trigger;
  final bool isActive;
  final int executions;
  final DateTime? lastExecuted;
  final DateTime? nextRunAt;

  bool get isScheduled => trigger == 'schedule.recurring';
}

@immutable
class AutomationRun {
  const AutomationRun({
    required this.id,
    required this.automationName,
    required this.trigger,
    required this.status,
    required this.attempts,
    required this.manualRetries,
    required this.createdAt,
    this.reason,
    this.lastError,
  });

  factory AutomationRun.fromJson(Map<String, dynamic> json) {
    return AutomationRun(
      id: json['id'] as String,
      automationName: json['automation_name'] as String,
      trigger: json['trigger'] as String,
      status: json['status'] as String,
      attempts: json['attempts'] as int,
      manualRetries: json['manual_retries'] as int,
      createdAt: _requiredUtc(json, 'created_at'),
      reason: json['reason'] as String?,
      lastError: json['last_error'] as String?,
    );
  }

  final String id;
  final String automationName;
  final String trigger;
  final String status;
  final int attempts;
  final int manualRetries;
  final DateTime createdAt;
  final String? reason;
  final String? lastError;
}

import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/automations/domain/automation_models.dart';

import 'automations_test_support.dart';

void main() {
  group('parseUtc', () {
    test('returns null for missing, empty or non-text values', () {
      expect(parseUtc(null), isNull);
      expect(parseUtc(''), isNull);
      expect(parseUtc(42), isNull);
    });

    test('reads a value without a zone marker as UTC', () {
      expect(parseUtc('2026-12-04T08:00:00'), DateTime.utc(2026, 12, 4, 8).toLocal());
    });

    test('keeps an explicit UTC marker and an explicit offset', () {
      expect(parseUtc('2026-12-04T08:00:00Z'), DateTime.utc(2026, 12, 4, 8).toLocal());
      expect(parseUtc('2026-12-04T10:00:00+02:00'), DateTime.utc(2026, 12, 4, 8).toLocal());
    });

    test('returns null for text that is not a time', () {
      expect(parseUtc('not a time'), isNull);
    });
  });

  group('triggerLabel', () {
    test('names every trigger the backend catalog defines', () {
      expect(triggerLabel('lead.created'), 'New lead');
      expect(triggerLabel('call.missed'), 'Missed call');
      expect(triggerLabel('call.completed'), 'Completed call');
      expect(triggerLabel('deal.stage_changed'), 'Deal stage changed');
      expect(triggerLabel('schedule.recurring'), 'On a schedule');
    });

    test('falls back to the key for a trigger the app does not know', () {
      expect(triggerLabel('ticket.created'), 'ticket.created');
    });
  });

  group('AutomationRule.fromJson', () {
    test('maps every field, including times in UTC', () {
      final rule = AutomationRule.fromJson(
        ruleJson(
          description: 'Greets new leads',
          isActive: false,
          executions: 7,
          lastExecuted: '2026-12-04T08:00:00',
          nextRunAt: '2026-12-05T09:00:00',
          trigger: 'schedule.recurring',
        ),
      );

      expect(rule.id, 'rule-1');
      expect(rule.name, 'Welcome');
      expect(rule.description, 'Greets new leads');
      expect(rule.trigger, 'schedule.recurring');
      expect(rule.isActive, isFalse);
      expect(rule.executions, 7);
      expect(rule.lastExecuted, DateTime.utc(2026, 12, 4, 8).toLocal());
      expect(rule.nextRunAt, DateTime.utc(2026, 12, 5, 9).toLocal());
      expect(rule.isScheduled, isTrue);
    });

    test('leaves optional fields empty and is not scheduled for event triggers', () {
      final rule = AutomationRule.fromJson(ruleJson());

      expect(rule.description, isNull);
      expect(rule.lastExecuted, isNull);
      expect(rule.nextRunAt, isNull);
      expect(rule.isScheduled, isFalse);
    });

    test('throws when a required field is missing', () {
      final json = ruleJson()..remove('name');
      expect(() => AutomationRule.fromJson(json), throwsA(isA<TypeError>()));
    });
  });

  group('AutomationRun.fromJson', () {
    test('maps every field and reads the created time as UTC', () {
      final run = AutomationRun.fromJson(
        runJson(
          reason: 'The conditions were not met',
          lastError: 'carrier is down',
          attempts: 3,
          manualRetries: 1,
        ),
      );

      expect(run.id, 'run-1');
      expect(run.automationName, 'Welcome');
      expect(run.trigger, 'lead.created');
      expect(run.status, 'failed');
      expect(run.reason, 'The conditions were not met');
      expect(run.lastError, 'carrier is down');
      expect(run.attempts, 3);
      expect(run.manualRetries, 1);
      expect(run.createdAt, DateTime.utc(2026, 12, 4, 8).toLocal());
    });

    test('rejects a run without a usable created time', () {
      final json = runJson(createdAt: 'never');
      expect(() => AutomationRun.fromJson(json), throwsFormatException);
    });
  });

  test('lists the run statuses the API can return, in filter order', () {
    expect(runStatuses, ['queued', 'running', 'retrying', 'succeeded', 'failed', 'skipped']);
  });
}

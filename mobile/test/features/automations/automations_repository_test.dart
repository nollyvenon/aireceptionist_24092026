import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/automations/data/automations_repository.dart';

import 'automations_test_support.dart';

void main() {
  group('fetchRules', () {
    test('requests the first page of rules and maps each one', () async {
      final get = RecordingGet((path, query) async {
        return pageOf([ruleJson(), ruleJson(id: 'rule-2', name: 'Daily check', trigger: 'schedule.recurring')]);
      });

      final rules = await get.repository().fetchRules();

      expect(get.calls.single.$1, '/v1/automations');
      expect(get.calls.single.$2, {'page_size': 100});
      expect(rules.map((rule) => rule.name), ['Welcome', 'Daily check']);
    });

    test('shows the server message when the request is refused', () async {
      final get = RecordingGet((path, query) async => throw serverError('Automations are not enabled'));

      await expectLater(
        get.repository().fetchRules(),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'Automations are not enabled')),
      );
    });

    test('shows the fallback when a failed request has no server message', () async {
      final request = RequestOptions(path: '/v1/automations');
      final get = RecordingGet((path, query) async {
        throw DioException(requestOptions: request, message: 'socket closed');
      });

      await expectLater(
        get.repository().fetchRules(),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'Automations could not be loaded.')),
      );
    });

    test('shows the fallback for a body that is not a page of items', () async {
      final get = RecordingGet((path, query) async => 'unexpected');

      await expectLater(
        get.repository().fetchRules(),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'Automations could not be loaded.')),
      );
    });

    test('shows the fallback when an item is malformed, never the raw error text', () async {
      final get = RecordingGet((path, query) async => pageOf([ruleJson()..remove('trigger')]));

      await expectLater(
        get.repository().fetchRules(),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'Automations could not be loaded.')),
      );
    });
  });

  group('fetchRuns', () {
    test('sends no status filter when none is chosen', () async {
      final get = RecordingGet((path, query) async => pageOf([runJson(), runJson(id: 'run-2', status: 'skipped')]));

      final runs = await get.repository().fetchRuns();

      expect(get.calls.single.$1, '/v1/automations/runs');
      expect(get.calls.single.$2, {'page_size': 50});
      expect(runs.map((run) => run.status), ['failed', 'skipped']);
    });

    test('treats an empty status as no filter', () async {
      final get = RecordingGet((path, query) async => pageOf([]));

      await get.repository().fetchRuns(status: '');

      expect(get.calls.single.$2, {'page_size': 50});
    });

    test('sends the chosen status as a filter', () async {
      final get = RecordingGet((path, query) async => pageOf([runJson()]));

      await get.repository().fetchRuns(status: 'failed');

      expect(get.calls.single.$2, {'page_size': 50, 'status': 'failed'});
    });

    test('shows the server message when the request is refused', () async {
      final get = RecordingGet((path, query) async => throw serverError('Invalid status'));

      await expectLater(
        get.repository().fetchRuns(status: 'bogus'),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'Invalid status')),
      );
    });

    test('shows the run history fallback for an unexpected failure', () async {
      final get = RecordingGet((path, query) async => throw StateError('boom'));

      await expectLater(
        get.repository().fetchRuns(),
        throwsA(isA<AutomationsException>().having((e) => e.message, 'message', 'The run history could not be loaded.')),
      );
    });
  });

  test('an AutomationsException shows its message as text', () {
    expect(const AutomationsException('Try later').toString(), 'Try later');
  });
}

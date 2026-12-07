import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';

import 'automations_test_support.dart';

Future<void> pumpAt(WidgetTester tester, RecordingGet get, String location) async {
  final router = GoRouter(initialLocation: location, routes: appRoutes);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [automationsRepositoryProvider.overrideWithValue(get.repository())],
      child: MaterialApp.router(routerConfig: router),
    ),
  );
}

void main() {
  group('Automations rules screen', () {
    testWidgets('shows a spinner while the rules load', (tester) async {
      final pending = Completer<dynamic>();
      final get = RecordingGet((path, query) => pending.future);

      await pumpAt(tester, get, '/automations');
      await tester.pump();

      expect(find.byType(CircularProgressIndicator), findsOneWidget);
    });

    testWidgets('lists each rule with its trigger, state, runs and schedule', (tester) async {
      final get = RecordingGet((path, query) async {
        return pageOf([
          ruleJson(
            description: 'Greets new leads',
            lastExecuted: '2026-12-04T08:00:00',
          ),
          ruleJson(
            id: 'rule-2',
            name: 'Daily check',
            trigger: 'schedule.recurring',
            isActive: false,
            executions: 0,
            nextRunAt: '2026-12-05T09:00:00',
          ),
        ]);
      });

      await pumpAt(tester, get, '/automations');
      await tester.pumpAndSettle();

      expect(find.text('Welcome'), findsOneWidget);
      expect(find.textContaining('Greets new leads'), findsOneWidget);
      expect(find.textContaining('New lead · On · Ran 2 time(s)'), findsOneWidget);
      expect(find.text('Daily check'), findsOneWidget);
      expect(find.textContaining('On a schedule · Paused · Ran 0 time(s)'), findsOneWidget);
      expect(find.textContaining('Next run'), findsOneWidget);
      expect(find.byKey(const Key('automation-rule-rule-2')), findsOneWidget);
    });

    testWidgets('says when there are no rules yet', (tester) async {
      final get = RecordingGet((path, query) async => pageOf([]));

      await pumpAt(tester, get, '/automations');
      await tester.pumpAndSettle();

      expect(find.text('No rules yet. Rules are created in the web app.'), findsOneWidget);
    });

    testWidgets('shows the server message on failure and reloads on retry', (tester) async {
      var attempts = 0;
      final get = RecordingGet((path, query) async {
        attempts++;
        if (attempts == 1) throw serverError('Automations are not enabled');
        return pageOf([ruleJson()]);
      });

      await pumpAt(tester, get, '/automations');
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('automation-error-message')), findsOneWidget);
      expect(find.text('Automations are not enabled'), findsOneWidget);

      await tester.tap(find.byKey(const Key('automation-retry')));
      await tester.pumpAndSettle();

      expect(find.text('Welcome'), findsOneWidget);
      expect(get.countFor('/v1/automations'), 2);
    });

    testWidgets('reloads the rules when pulled down', (tester) async {
      final get = RecordingGet((path, query) async => pageOf([ruleJson()]));

      await pumpAt(tester, get, '/automations');
      await tester.pumpAndSettle();
      expect(get.countFor('/v1/automations'), 1);

      await tester.drag(find.byType(ListView), const Offset(0, 300));
      await tester.pumpAndSettle();

      expect(get.countFor('/v1/automations'), 2);
    });

    testWidgets('opens the run history from the app bar', (tester) async {
      final get = RecordingGet((path, query) async => pageOf([ruleJson()]));

      await pumpAt(tester, get, '/automations');
      await tester.pumpAndSettle();
      await tester.tap(find.byIcon(Icons.history));
      await tester.pumpAndSettle();

      expect(find.text('Run history'), findsOneWidget);
      expect(get.countFor('/v1/automations/runs'), 1);
    });
  });

  group('Automation run history screen', () {
    testWidgets('lists runs with their status, reason, error and retries', (tester) async {
      final get = RecordingGet((path, query) async {
        return pageOf([
          runJson(lastError: 'carrier is down', manualRetries: 1),
          runJson(id: 'run-2', automationName: 'Daily check', status: 'skipped', reason: 'The conditions were not met', attempts: 0),
        ]);
      });

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();

      expect(find.text('Welcome'), findsOneWidget);
      expect(find.text('FAILED'), findsOneWidget);
      expect(find.textContaining('Error: carrier is down'), findsOneWidget);
      expect(find.textContaining('Retried 1 time(s)'), findsOneWidget);
      expect(find.text('Daily check'), findsOneWidget);
      expect(find.text('SKIPPED'), findsOneWidget);
      expect(find.textContaining('The conditions were not met'), findsOneWidget);
    });

    testWidgets('filters runs by status and shows an empty message for a status with none', (tester) async {
      final get = RecordingGet((path, query) async {
        if (query?['status'] == 'skipped') return pageOf([]);
        return pageOf([runJson()]);
      });

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();
      expect(find.text('FAILED'), findsOneWidget);

      // The chips sit in a horizontal row; the last one starts outside the test viewport.
      await tester.ensureVisible(find.byKey(const Key('run-filter-skipped')));
      await tester.tap(find.byKey(const Key('run-filter-skipped')));
      await tester.pumpAndSettle();

      expect(get.calls.last.$2, {'page_size': 50, 'status': 'skipped'});
      expect(find.text('No runs with this status.'), findsOneWidget);
      expect(find.text('FAILED'), findsNothing);

      await tester.ensureVisible(find.byKey(const Key('run-filter-all')));
      await tester.tap(find.byKey(const Key('run-filter-all')));
      await tester.pumpAndSettle();

      expect(get.calls.last.$2, {'page_size': 50});
      expect(find.text('FAILED'), findsOneWidget);
    });

    testWidgets('says when there are no runs at all', (tester) async {
      final get = RecordingGet((path, query) async => pageOf([]));

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();

      expect(find.text('No runs yet.'), findsOneWidget);
    });

    testWidgets('shows the server message on failure and reloads on retry', (tester) async {
      var attempts = 0;
      final get = RecordingGet((path, query) async {
        attempts++;
        if (attempts == 1) throw serverError('History is unavailable');
        return pageOf([runJson()]);
      });

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();

      expect(find.text('History is unavailable'), findsOneWidget);

      await tester.tap(find.byKey(const Key('automation-retry')));
      await tester.pumpAndSettle();

      expect(find.text('FAILED'), findsOneWidget);
    });

    testWidgets('uses the run-history fallback when the failure has no server message', (tester) async {
      final get = RecordingGet((path, query) async => throw StateError('offline'));

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();

      expect(find.text('The run history could not be loaded.'), findsOneWidget);
    });

    testWidgets('reloads the current filter when pulled down', (tester) async {
      final get = RecordingGet((path, query) async => pageOf([runJson()]));

      await pumpAt(tester, get, '/automations/runs');
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('run-filter-failed')));
      await tester.pumpAndSettle();

      await tester.drag(find.byType(ListView), const Offset(0, 300));
      await tester.pumpAndSettle();

      final failedCalls = get.calls.where((call) => call.$2?['status'] == 'failed').length;
      expect(failedCalls, greaterThanOrEqualTo(2));
    });
  });
}

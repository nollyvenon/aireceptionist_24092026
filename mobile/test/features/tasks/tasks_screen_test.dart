import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/tasks/presentation/screens/tasks_screen.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _task(
        {String id = 'task-1',
        String title = 'Call back Alice',
        String? dueAt}) =>
    {
      'id': id,
      'title': title,
      'due_at': dueAt,
      'status': 'open',
      'assignee_id': null,
      'contact_id': null,
      'company_id': null,
      'deal_id': null,
      'completed_at': null,
      'created_at': '2026-12-01T10:00:00',
    };

void main() {
  testWidgets('list renders open tasks with their due time', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/tasks'] = pageOf([
        _task(),
        _task(id: 'task-2', title: 'Send quote', dueAt: '2026-12-20T09:30:00'),
      ]);

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Call back Alice'), findsOneWidget);
    expect(find.text('Send quote'), findsOneWidget);
    expect(find.text('No due date'), findsOneWidget);
    expect(textContaining('Due 2026-12-20 '), findsOneWidget);
    expect(http.queryFor('GET /v1/tasks'), containsPair('status', 'open'));
  });

  testWidgets('empty state shows when there are no open tasks', (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/tasks'] = pageOf([]);

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No open tasks'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/tasks'] =
          const CrmException('Tasks are unavailable right now.');

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Tasks are unavailable right now.'), findsOneWidget);
  });

  testWidgets('adding a task posts its title and reloads the list',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/tasks'] = pageOf([])
      ..responses['POST /v1/tasks'] = _task(title: 'Follow up');

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('task-title')), 'Follow up');
    await tester.tap(find.byKey(const Key('add-task')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/tasks'), {'title': 'Follow up'});
    expect(find.text('Task added.'), findsOneWidget);
    expect(http.calls.where((c) => c == 'GET /v1/tasks').length,
        greaterThanOrEqualTo(2));
  });

  testWidgets('completing a task posts to the complete endpoint',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/tasks'] = pageOf([_task()])
      ..responses['POST /v1/tasks/task-1/complete'] = _task();

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Complete'));
    await tester.pumpAndSettle();

    expect(http.wasCalled('POST /v1/tasks/task-1/complete'), isTrue);
    expect(find.text('Task completed.'), findsOneWidget);
  });

  testWidgets('viewers see tasks without the add or complete controls',
      (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/tasks'] = pageOf([_task()]);

    await tester.pumpWidget(crmTestApp(http: http, home: const TasksScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Call back Alice'), findsOneWidget);
    expect(find.byKey(const Key('add-task')), findsNothing);
    expect(find.text('Complete'), findsNothing);
  });
}

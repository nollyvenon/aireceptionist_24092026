import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/tasks/data/tasks_repository.dart';
import 'package:voicedesk_mobile/features/tasks/domain/task_models.dart';

final tasksRepositoryProvider = Provider<TasksRepository>(
    (ref) => TasksRepository(ref.watch(crmHttpProvider)));

final openTasksProvider = FutureProvider.autoDispose<TaskPage>(
    (ref) => ref.watch(tasksRepositoryProvider).listOpen());

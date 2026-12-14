import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/tasks/domain/task_models.dart';

class TasksRepository {
  TasksRepository(this._http);

  final CrmHttp _http;

  Future<TaskPage> listOpen() async {
    final data = await _http
        .get('/v1/tasks', query: {'status': 'open', 'page_size': 100});
    return TaskPage.fromJson(crmMap(data));
  }

  /// [dueAt] is sent as UTC. The server stores naive UTC.
  Future<CrmTask> create({required String title, DateTime? dueAt}) async {
    final data = await _http.post(
      '/v1/tasks',
      body: {
        'title': title,
        if (dueAt != null) 'due_at': dueAt.toUtc().toIso8601String(),
      },
    );
    return CrmTask.fromJson(crmMap(data));
  }

  Future<CrmTask> complete(String taskId) async {
    return CrmTask.fromJson(
        crmMap(await _http.post('/v1/tasks/$taskId/complete')));
  }

  Future<void> delete(String taskId) async {
    await _http.delete('/v1/tasks/$taskId');
  }
}

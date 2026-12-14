import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class CrmTask {
  const CrmTask(
      {required this.id,
      required this.title,
      required this.dueAt,
      required this.status});

  factory CrmTask.fromJson(Map<String, dynamic> json) => CrmTask(
        id: json['id'] as String,
        title: json['title'] as String? ?? '',
        dueAt: crmDateTime(json['due_at']),
        status: json['status'] as String? ?? 'open',
      );

  final String id;
  final String title;
  final DateTime? dueAt;
  final String status;

  String get dueLabel => dueAt == null
      ? 'No due date'
      : 'Due ${dueAt!.toString().substring(0, 16)}';
}

class TaskPage {
  const TaskPage({required this.total, required this.items});

  factory TaskPage.fromJson(Map<String, dynamic> json) => TaskPage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(CrmTask.fromJson).toList(),
      );

  final int total;
  final List<CrmTask> items;
}

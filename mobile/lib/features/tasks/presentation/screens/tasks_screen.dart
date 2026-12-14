import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/tasks/domain/task_models.dart';
import 'package:voicedesk_mobile/features/tasks/presentation/providers/tasks_providers.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class TasksScreen extends ConsumerStatefulWidget {
  const TasksScreen({super.key});

  @override
  ConsumerState<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends ConsumerState<TasksScreen> {
  final _titleController = TextEditingController();
  DateTime? _dueAt;
  String? _notice;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _titleController.dispose();
    super.dispose();
  }

  Future<void> _pickDue() async {
    final now = DateTime.now();
    final date = await showDatePicker(
      context: context,
      initialDate: _dueAt ?? now,
      firstDate: now.subtract(const Duration(days: 1)),
      lastDate: now.add(const Duration(days: 3650)),
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_dueAt ?? now),
    );
    if (time == null || !mounted) return;
    setState(() {
      _dueAt =
          DateTime(date.year, date.month, date.day, time.hour, time.minute);
    });
  }

  Future<void> _create() async {
    final title = _titleController.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Enter a task.');
      return;
    }
    setState(() {
      _busy = true;
      _notice = null;
      _error = null;
    });
    try {
      await ref
          .read(tasksRepositoryProvider)
          .create(title: title, dueAt: _dueAt);
      if (!mounted) return;
      _titleController.clear();
      setState(() {
        _dueAt = null;
        _notice = 'Task added.';
      });
      ref.invalidate(openTasksProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _complete(String taskId) async {
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await ref.read(tasksRepositoryProvider).complete(taskId);
      if (!mounted) return;
      setState(() => _notice = 'Task completed.');
      ref.invalidate(openTasksProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  Future<void> _delete(CrmTask task) async {
    final confirmed = await confirmCrmDelete(context, itemName: task.title);
    if (!confirmed || !mounted) return;
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await ref.read(tasksRepositoryProvider).delete(task.id);
      if (!mounted) return;
      setState(() => _notice = 'Task deleted.');
      ref.invalidate(openTasksProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final tasks = ref.watch(openTasksProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Tasks')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (access.canWrite) ...[
            TextField(
              key: const Key('task-title'),
              controller: _titleController,
              decoration: const InputDecoration(labelText: 'Task'),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                OutlinedButton.icon(
                  key: const Key('task-due'),
                  onPressed: _pickDue,
                  icon: const Icon(Icons.event),
                  label: Text(_dueAt == null
                      ? 'Set due date'
                      : 'Due ${_dueAt.toString().substring(0, 16)}'),
                ),
                const Spacer(),
                FilledButton(
                  key: const Key('add-task'),
                  onPressed: _busy ? null : _create,
                  child: const Text('Add task'),
                ),
              ],
            ),
            if (_notice != null) CrmNotice(text: _notice!),
            if (_error != null) CrmNotice(text: _error!, isError: true),
            const Divider(height: 32),
          ],
          tasks.when(
            loading: () => const Padding(
                padding: EdgeInsets.all(24), child: CrmLoadingView()),
            error: (error, _) => CrmErrorView(
              message: crmErrorText(error),
              onRetry: () => ref.invalidate(openTasksProvider),
            ),
            data: (page) {
              if (page.items.isEmpty) {
                return const CrmEmptyView(message: 'No open tasks');
              }
              return Column(
                children: [
                  for (final task in page.items)
                    ListTile(
                      key: Key('task-${task.id}'),
                      title: Text(task.title),
                      subtitle: Text(task.dueLabel),
                      trailing: access.canWrite
                          ? Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                OutlinedButton(
                                  onPressed: () => _complete(task.id),
                                  child: const Text('Complete'),
                                ),
                                if (access.canDelete)
                                  IconButton(
                                    key: Key('delete-task-${task.id}'),
                                    tooltip: 'Delete ${task.title}',
                                    icon: const Icon(Icons.delete_outline),
                                    onPressed: () => _delete(task),
                                  ),
                              ],
                            )
                          : null,
                    ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

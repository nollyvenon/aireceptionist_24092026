import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/automations/domain/automation_models.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';
import 'package:voicedesk_mobile/features/automations/presentation/widgets/automation_common.dart';

/// Read-only execution log of automation runs, filterable by status.
class AutomationRunsScreen extends ConsumerStatefulWidget {
  const AutomationRunsScreen({super.key});

  @override
  ConsumerState<AutomationRunsScreen> createState() => _AutomationRunsScreenState();
}

class _AutomationRunsScreenState extends ConsumerState<AutomationRunsScreen> {
  /// Null shows every status.
  String? _status;

  @override
  Widget build(BuildContext context) {
    final runs = ref.watch(automationRunsProvider(_status));

    return Scaffold(
      appBar: AppBar(title: const Text('Run history')),
      body: Column(
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              children: [
                _filterChip(label: 'All', status: null),
                for (final status in runStatuses) _filterChip(label: status, status: status),
              ],
            ),
          ),
          Expanded(
            child: runs.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => AutomationErrorView(
                message: automationErrorMessage(error, 'The run history could not be loaded.'),
                onRetry: () => ref.invalidate(automationRunsProvider(_status)),
              ),
              data: (items) => RefreshIndicator(
                onRefresh: _refresh,
                child: items.isEmpty
                    ? ListView(
                        children: [
                          Padding(
                            padding: const EdgeInsets.all(24),
                            child: Text(
                              _status == null ? 'No runs yet.' : 'No runs with this status.',
                              textAlign: TextAlign.center,
                            ),
                          ),
                        ],
                      )
                    : ListView.separated(
                        itemCount: items.length,
                        separatorBuilder: (context, index) => const Divider(height: 1),
                        itemBuilder: (context, index) => _RunTile(run: items[index]),
                      ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _filterChip({required String label, required String? status}) {
    return Padding(
      padding: const EdgeInsets.only(right: 8),
      child: ChoiceChip(
        key: Key('run-filter-${status ?? 'all'}'),
        label: Text(label),
        selected: _status == status,
        onSelected: (_) => setState(() => _status = status),
      ),
    );
  }

  Future<void> _refresh() async {
    final status = _status;
    ref.invalidate(automationRunsProvider(status));
    // The list shows any failure itself, so the refresh indicator only waits for the reload to finish.
    await ref.read(automationRunsProvider(status).future).then<void>((_) {}, onError: (_) {});
  }
}

class _RunTile extends StatelessWidget {
  const _RunTile({required this.run});

  final AutomationRun run;

  @override
  Widget build(BuildContext context) {
    final details = [
      formatAutomationTime(run.createdAt),
      'Attempts ${run.attempts}',
      if (run.manualRetries > 0) 'Retried ${run.manualRetries} time(s)',
      if (run.reason != null && run.reason!.isNotEmpty) run.reason!,
      if (run.lastError != null && run.lastError!.isNotEmpty) 'Error: ${run.lastError}',
    ];

    return ListTile(
      key: Key('automation-run-${run.id}'),
      title: Text(run.automationName),
      subtitle: Text(details.join('\n')),
      isThreeLine: details.length > 1,
      trailing: Text(
        run.status.toUpperCase(),
        style: Theme.of(context).textTheme.labelSmall,
      ),
    );
  }
}

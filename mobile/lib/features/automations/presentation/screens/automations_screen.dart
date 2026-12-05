import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/automations/domain/automation_models.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';
import 'package:voicedesk_mobile/features/automations/presentation/widgets/automation_common.dart';

/// Read-only list of the workspace's automation rules.
class AutomationsScreen extends ConsumerWidget {
  const AutomationsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final rules = ref.watch(automationRulesProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Automations'),
        actions: [
          IconButton(
            tooltip: 'Run history',
            icon: const Icon(Icons.history),
            onPressed: () => context.go('/automations/runs'),
          ),
        ],
      ),
      body: rules.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (error, _) => AutomationErrorView(
          message: automationErrorMessage(error, 'Automations could not be loaded.'),
          onRetry: () => ref.invalidate(automationRulesProvider),
        ),
        data: (items) => RefreshIndicator(
          onRefresh: () => _refresh(ref),
          child: items.isEmpty
              ? ListView(
                  children: const [
                    Padding(
                      padding: EdgeInsets.all(24),
                      child: Text(
                        'No rules yet. Rules are created in the web app.',
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ],
                )
              : ListView.builder(
                  padding: const EdgeInsets.all(16),
                  itemCount: items.length,
                  itemBuilder: (context, index) => Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: _RuleCard(rule: items[index]),
                  ),
                ),
        ),
      ),
    );
  }

  Future<void> _refresh(WidgetRef ref) async {
    ref.invalidate(automationRulesProvider);
    // The list shows any failure itself, so the refresh indicator only waits for the reload to finish.
    await ref.read(automationRulesProvider.future).then<void>((_) {}, onError: (_) {});
  }
}

class _RuleCard extends StatelessWidget {
  const _RuleCard({required this.rule});

  final AutomationRule rule;

  @override
  Widget build(BuildContext context) {
    final details = [
      triggerLabel(rule.trigger),
      rule.isActive ? 'On' : 'Paused',
      'Ran ${rule.executions} time(s)',
      'Last run ${formatAutomationTime(rule.lastExecuted)}',
      if (rule.isScheduled) 'Next run ${formatAutomationTime(rule.nextRunAt)}',
    ];

    return Card(
      child: ListTile(
        key: Key('automation-rule-${rule.id}'),
        title: Text(rule.name),
        subtitle: Text(
          [
            if (rule.description != null && rule.description!.isNotEmpty) rule.description!,
            details.join(' · '),
          ].join('\n'),
        ),
        isThreeLine: rule.description != null && rule.description!.isNotEmpty,
      ),
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/leads/domain/lead_models.dart';
import 'package:voicedesk_mobile/features/leads/presentation/providers/leads_providers.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class LeadsScreen extends ConsumerStatefulWidget {
  const LeadsScreen({super.key});

  @override
  ConsumerState<LeadsScreen> createState() => _LeadsScreenState();
}

class _LeadsScreenState extends ConsumerState<LeadsScreen> {
  String? _notice;
  String? _error;

  Future<void> _run(Future<void> Function() action,
      {required String success}) async {
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await action();
      if (!mounted) return;
      setState(() => _notice = success);
      ref.invalidate(leadsProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final leads = ref.watch(leadsProvider);
    final repository = ref.watch(leadsRepositoryProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Leads')),
      floatingActionButton: access.canWrite
          ? FloatingActionButton.extended(
              onPressed: () => context.push('/leads/new'),
              icon: const Icon(Icons.add),
              label: const Text('Add lead'),
            )
          : null,
      body: Column(
        children: [
          if (_notice != null) CrmNotice(text: _notice!),
          if (_error != null) CrmNotice(text: _error!, isError: true),
          Expanded(
            child: leads.when(
              loading: () => const CrmLoadingView(),
              error: (error, _) => CrmErrorView(
                message: crmErrorText(error),
                onRetry: () => ref.invalidate(leadsProvider),
              ),
              data: (page) {
                if (page.items.isEmpty) {
                  return const CrmEmptyView(message: 'No leads yet');
                }
                return RefreshIndicator(
                  onRefresh: () async => ref.refresh(leadsProvider.future),
                  child: ListView.separated(
                    itemCount: page.items.length,
                    separatorBuilder: (_, __) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final lead = page.items[index];
                      return _LeadTile(
                        lead: lead,
                        canWrite: access.canWrite,
                        canDelete: access.canDelete,
                        onStatusChanged: (status) => _run(
                          () => repository
                              .setStatus(leadId: lead.id, status: status)
                              .then((_) {}),
                          success: 'Status updated.',
                        ),
                        onConvert: () => _run(
                          () => repository.convert(lead.id),
                          success: 'Lead converted into a contact.',
                        ),
                        onDelete: () async {
                          final confirmed = await confirmCrmDelete(context,
                              itemName: lead.fullName);
                          if (!confirmed) return;
                          await _run(
                            () => repository.delete(lead.id),
                            success: 'Lead deleted.',
                          );
                        },
                      );
                    },
                  ),
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _LeadTile extends StatelessWidget {
  const _LeadTile({
    required this.lead,
    required this.canWrite,
    required this.canDelete,
    required this.onStatusChanged,
    required this.onConvert,
    required this.onDelete,
  });

  final Lead lead;
  final bool canWrite;
  final bool canDelete;
  final ValueChanged<String> onStatusChanged;
  final VoidCallback onConvert;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final statuses = [...kLeadStatuses];
    if (!statuses.contains(lead.status)) statuses.add(lead.status);
    final statusControls = lead.isConverted
        ? const <Widget>[Text('Converted')]
        : canWrite
            ? <Widget>[
                DropdownButton<String>(
                  value: lead.status,
                  items: [
                    for (final s in statuses)
                      DropdownMenuItem(value: s, child: Text(s))
                  ],
                  onChanged: (value) {
                    if (value != null && value != lead.status) {
                      onStatusChanged(value);
                    }
                  },
                ),
                TextButton(onPressed: onConvert, child: const Text('Convert')),
              ]
            : <Widget>[Text(lead.status)];
    final actions = <Widget>[
      ...statusControls,
      if (canDelete)
        TextButton(
          key: Key('delete-lead-${lead.id}'),
          onPressed: onDelete,
          child: const Text('Delete'),
        ),
    ];
    return Padding(
      key: Key('lead-${lead.id}'),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('${lead.fullName}  ·  Score ${lead.effectiveScore}',
              style: Theme.of(context).textTheme.titleSmall),
          Text(lead.contactLine),
          if (lead.scoreFactors.isNotEmpty)
            Text(
                'Why: ${lead.scoreFactors.map((f) => '${f.rule} (+${f.points})').join(', ')}'),
          const SizedBox(height: 4),
          Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: actions),
        ],
      ),
    );
  }
}

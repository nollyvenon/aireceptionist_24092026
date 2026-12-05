import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/widgets/paged_list_body.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';
import 'package:voicedesk_mobile/features/leads/presentation/leads_providers.dart';

/// Leads, highest score first. Search by name, email or company; filter by status.
class LeadsScreen extends ConsumerStatefulWidget {
  const LeadsScreen({super.key});

  @override
  ConsumerState<LeadsScreen> createState() => _LeadsScreenState();
}

class _LeadsScreenState extends ConsumerState<LeadsScreen> {
  final _searchController = TextEditingController();

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(leadsListProvider);
    final controller = ref.read(leadsListProvider.notifier);
    final canWrite = ref.watch(currentRoleProvider).canWrite;

    return Scaffold(
      appBar: AppBar(title: const Text('Leads')),
      floatingActionButton: canWrite
          ? FloatingActionButton.extended(
              key: const Key('new-lead-button'),
              onPressed: () => context.push('/leads/new'),
              icon: const Icon(Icons.person_add),
              label: const Text('New lead'),
            )
          : null,
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
            child: TextField(
              key: const Key('lead-search'),
              controller: _searchController,
              textInputAction: TextInputAction.search,
              decoration: const InputDecoration(
                labelText: 'Search leads',
                prefixIcon: Icon(Icons.search),
              ),
              onSubmitted: (text) {
                final term = text.trim();
                controller.setFilters({...state.filters, 'search': term.isEmpty ? null : term});
              },
            ),
          ),
          _StatusChips(
            selected: state.filters['status'],
            onSelected: (status) => controller.setFilters({...state.filters, 'status': status}),
          ),
          if (state.fromCache && state.savedAt != null) OfflineBanner(savedAt: state.savedAt!),
          Expanded(
            child: PagedListBody<Lead>(
              state: state,
              onRefresh: controller.refresh,
              onLoadMore: controller.loadMore,
              emptyIcon: Icons.people_outline,
              emptyMessage: 'No leads match these filters.',
              listKey: const Key('leads-list'),
              itemBuilder: (context, lead) => _LeadTile(lead: lead),
            ),
          ),
        ],
      ),
    );
  }
}

class _StatusChips extends StatelessWidget {
  const _StatusChips({required this.selected, required this.onSelected});

  final String? selected;
  final ValueChanged<String?> onSelected;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 56,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        children: [
          for (final option in <String?>[null, ...LeadStatus.all])
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                key: Key('lead-filter-${option ?? 'all'}'),
                label: Text(option == null ? 'All' : labelize(option)),
                selected: selected == option,
                onSelected: (_) => onSelected(option),
              ),
            ),
        ],
      ),
    );
  }
}

class _LeadTile extends StatelessWidget {
  const _LeadTile({required this.lead});

  final Lead lead;

  @override
  Widget build(BuildContext context) {
    final details = lead.companyName ?? lead.email ?? lead.phone ?? 'No contact details';
    return ListTile(
      key: Key('lead-${lead.id}'),
      title: Text(lead.fullName),
      subtitle: Text('$details · ${labelize(lead.status)}'),
      trailing: CircleAvatar(
        radius: 18,
        child: Text('${lead.effectiveScore}', key: Key('lead-score-${lead.id}')),
      ),
      onTap: () => context.push('/leads/${lead.id}'),
    );
  }
}

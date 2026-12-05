import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/widgets/paged_list_body.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';
import 'package:voicedesk_mobile/features/calls/presentation/calls_providers.dart';

/// Calls for this workspace, newest first, with a status filter and an outbound call button.
class CallsScreen extends ConsumerWidget {
  const CallsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(callsListProvider);
    final controller = ref.read(callsListProvider.notifier);

    return Scaffold(
      appBar: AppBar(title: const Text('Calls')),
      floatingActionButton: FloatingActionButton.extended(
        key: const Key('start-call-button'),
        onPressed: () => context.push('/calls/new'),
        icon: const Icon(Icons.phone),
        label: const Text('Call'),
      ),
      body: Column(
        children: [
          _StatusFilter(
            selected: state.filters['status'],
            onSelected: (status) => controller.setFilters({'status': status}),
          ),
          if (state.fromCache && state.savedAt != null) OfflineBanner(savedAt: state.savedAt!),
          Expanded(
            child: PagedListBody<Call>(
              state: state,
              onRefresh: controller.refresh,
              onLoadMore: controller.loadMore,
              emptyIcon: Icons.phone_disabled,
              emptyMessage: 'No calls yet.',
              listKey: const Key('calls-list'),
              itemBuilder: (context, call) => _CallTile(call: call),
            ),
          ),
        ],
      ),
    );
  }
}

class _StatusFilter extends StatelessWidget {
  const _StatusFilter({required this.selected, required this.onSelected});

  final String? selected;
  final ValueChanged<String?> onSelected;

  @override
  Widget build(BuildContext context) {
    final options = <String?>[null, ...Call.filterStatuses];
    return SizedBox(
      height: 56,
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        children: [
          for (final option in options)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                key: Key('call-filter-${option ?? 'all'}'),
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

class _CallTile extends StatelessWidget {
  const _CallTile({required this.call});

  final Call call;

  @override
  Widget build(BuildContext context) {
    final icon = switch ((call.isOutbound, call.status)) {
      (_, 'missed') => Icons.call_missed,
      (true, _) => Icons.call_made,
      (false, _) => Icons.call_received,
    };
    return ListTile(
      key: Key('call-${call.id}'),
      leading: Icon(icon),
      title: Text(call.counterpartNumber),
      subtitle: Text(
        '${labelize(call.status)} · ${formatDuration(call.durationSeconds)} · ${formatDateTime(call.startedAt ?? call.createdAt)}',
      ),
      trailing: call.isLive ? const Chip(label: Text('Live')) : null,
      onTap: () => context.push('/calls/${call.id}'),
    );
  }
}

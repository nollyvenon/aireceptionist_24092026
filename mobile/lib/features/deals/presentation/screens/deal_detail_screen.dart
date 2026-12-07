import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/widgets/confirm_dialog.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';
import 'package:voicedesk_mobile/features/deals/presentation/deals_providers.dart';

/// One deal: its figures, stage history, and the actions the role allows (move stage, won, lost, delete).
class DealDetailScreen extends ConsumerWidget {
  const DealDetailScreen({required this.dealId, super.key});

  final String dealId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detail = ref.watch(dealDetailProvider(dealId));
    final pipelines = ref.watch(pipelinesProvider);
    final role = ref.watch(currentRoleProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Deal'),
        actions: [
          IconButton(
            key: const Key('refresh-deal'),
            tooltip: 'Refresh',
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(dealDetailProvider(dealId)),
          ),
        ],
      ),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(dealDetailProvider(dealId)),
        ),
        data: (result) => _DealDetailBody(
          result: result,
          role: role,
          pipeline: _pipelineFor(pipelines.valueOrNull?.data, result.data.pipelineId),
        ),
      ),
    );
  }
}

Pipeline? _pipelineFor(List<Pipeline>? pipelines, String id) {
  if (pipelines == null) {
    return null;
  }
  for (final pipeline in pipelines) {
    if (pipeline.id == id) {
      return pipeline;
    }
  }
  return null;
}

class _DealDetailBody extends ConsumerStatefulWidget {
  const _DealDetailBody({required this.result, required this.role, required this.pipeline});

  final CachedResult<Deal> result;
  final AppRole role;
  final Pipeline? pipeline;

  @override
  ConsumerState<_DealDetailBody> createState() => _DealDetailBodyState();
}

class _DealDetailBodyState extends ConsumerState<_DealDetailBody> {
  bool _busy = false;

  String get _dealId => widget.result.data.id;

  /// Runs one change, then reloads what the screen and the lists show.
  Future<void> _run(Future<void> Function() action, String success) async {
    setState(() => _busy = true);
    try {
      await action();
      ref.invalidate(dealDetailProvider(_dealId));
      ref.invalidate(dealsListProvider);
      ref.invalidate(forecastProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(success)));
      }
    } on ApiFailure catch (failure) {
      if (mounted) {
        showFailure(context, failure.message);
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _moveTo(String stageKey) {
    return _run(
      () async => ref.read(dealsRepositoryProvider).moveStage(_dealId, stageKey),
      'Moved to ${widget.pipeline?.stageName(stageKey) ?? labelize(stageKey)}.',
    );
  }

  Future<void> _markWon() async {
    final confirmed = await confirmAction(
      context,
      title: 'Mark as won?',
      message: 'The deal closes at 100% probability.',
      action: 'Mark won',
    );
    if (!confirmed) {
      return;
    }
    await _run(() async => ref.read(dealsRepositoryProvider).markWon(_dealId), 'Deal marked as won.');
  }

  Future<void> _markLost() async {
    final reason = await showDialog<String>(
      context: context,
      builder: (context) => const _LostReasonDialog(),
    );
    if (reason == null) {
      return;
    }
    await _run(
      () async => ref.read(dealsRepositoryProvider).markLost(_dealId, reason),
      'Deal marked as lost.',
    );
  }

  Future<void> _delete() async {
    final confirmed = await confirmAction(
      context,
      title: 'Delete this deal?',
      message: 'Deleting cannot be undone.',
      action: 'Delete',
    );
    if (!confirmed) {
      return;
    }
    setState(() => _busy = true);
    try {
      await ref.read(dealsRepositoryProvider).deleteDeal(_dealId);
      ref.invalidate(dealsListProvider);
      ref.invalidate(forecastProvider);
      if (mounted) {
        context.go('/deals');
      }
    } on ApiFailure catch (failure) {
      if (mounted) {
        showFailure(context, failure.message);
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final deal = widget.result.data;
    final pipeline = widget.pipeline;
    final canEdit = widget.role.canWrite && deal.isOpen;
    final theme = Theme.of(context);
    final dateFormat = DateFormat('d MMM yyyy');
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (widget.result.fromCache && widget.result.savedAt != null) OfflineBanner(savedAt: widget.result.savedAt!),
        Text(deal.title, style: theme.textTheme.headlineSmall, key: const Key('deal-title')),
        const SizedBox(height: 4),
        Text(labelize(deal.status), key: const Key('deal-status')),
        const SizedBox(height: 16),
        _Field(label: 'Amount', value: formatMoney(deal.amount, deal.currency), valueKey: const Key('deal-amount')),
        _Field(label: 'Stage', value: pipeline?.stageName(deal.stageKey) ?? labelize(deal.stageKey)),
        _Field(label: 'Probability', value: '${deal.probability}%'),
        _Field(
          label: 'Expected close',
          value: deal.expectedCloseDate == null ? '-' : dateFormat.format(deal.expectedCloseDate!),
        ),
        _Field(label: 'Closed', value: formatLongDateTime(deal.closedAt)),
        if (deal.lostReason != null) _Field(label: 'Lost because', value: deal.lostReason!),
        const Divider(height: 32),
        if (canEdit && pipeline != null) ...[
          Text('Move to stage', style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final stage in pipeline.stages)
                ChoiceChip(
                  key: Key('stage-${stage.key}'),
                  label: Text(stage.name),
                  selected: stage.key == deal.stageKey,
                  onSelected: _busy || stage.key == deal.stageKey ? null : (_) => _moveTo(stage.key),
                ),
            ],
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  key: const Key('mark-won'),
                  onPressed: _busy ? null : _markWon,
                  icon: const Icon(Icons.emoji_events_outlined),
                  label: const Text('Won'),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: OutlinedButton.icon(
                  key: const Key('mark-lost'),
                  onPressed: _busy ? null : _markLost,
                  icon: const Icon(Icons.close),
                  label: const Text('Lost'),
                ),
              ),
            ],
          ),
        ],
        if (deal.stageHistory.isNotEmpty) ...[
          const SizedBox(height: 16),
          Text('Stage history', style: theme.textTheme.titleMedium),
          for (final move in deal.stageHistory.reversed)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text('${labelize('${move['from'] ?? ''}')} → ${labelize('${move['to'] ?? ''}')}'),
              subtitle: Text(formatLongDateTime(DateTime.tryParse('${move['at'] ?? ''}'))),
            ),
        ],
        if (widget.role.canDelete) ...[
          const SizedBox(height: 16),
          TextButton.icon(
            key: const Key('delete-deal'),
            onPressed: _busy ? null : _delete,
            icon: const Icon(Icons.delete_outline),
            label: const Text('Delete deal'),
          ),
        ],
      ],
    );
  }
}

class _Field extends StatelessWidget {
  const _Field({required this.label, required this.value, this.valueKey});

  final String label;
  final String value;
  final Key? valueKey;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 120, child: Text(label, style: const TextStyle(color: Colors.grey))),
          Expanded(child: Text(value, key: valueKey)),
        ],
      ),
    );
  }
}

/// Asks for the reason a deal was lost. Returns null when cancelled or when the reason is blank.
class _LostReasonDialog extends StatefulWidget {
  const _LostReasonDialog();

  @override
  State<_LostReasonDialog> createState() => _LostReasonDialogState();
}

class _LostReasonDialogState extends State<_LostReasonDialog> {
  final _controller = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final reason = _controller.text.trim();
    if (reason.isEmpty) {
      setState(() => _error = 'Give a reason');
      return;
    }
    Navigator.of(context).pop(reason);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Why was it lost?'),
      content: TextField(
        key: const Key('lost-reason-field'),
        controller: _controller,
        maxLength: 255,
        decoration: InputDecoration(labelText: 'Reason', errorText: _error),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(key: const Key('confirm-lost'), onPressed: _submit, child: const Text('Mark lost')),
      ],
    );
  }
}

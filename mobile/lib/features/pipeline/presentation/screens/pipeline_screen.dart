import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/pipeline/domain/pipeline_models.dart';
import 'package:voicedesk_mobile/features/pipeline/presentation/providers/pipeline_providers.dart';
import 'package:voicedesk_mobile/features/team/domain/crm_access.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class PipelineScreen extends ConsumerStatefulWidget {
  const PipelineScreen({super.key});

  @override
  ConsumerState<PipelineScreen> createState() => _PipelineScreenState();
}

class _PipelineScreenState extends ConsumerState<PipelineScreen> {
  final _titleController = TextEditingController();
  final _amountController = TextEditingController();
  String? _notice;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _titleController.dispose();
    _amountController.dispose();
    super.dispose();
  }

  Future<void> _perform(Future<String?> Function() action) async {
    setState(() {
      _busy = true;
      _notice = null;
      _error = null;
    });
    try {
      final notice = await action();
      if (!mounted) return;
      setState(() => _notice = notice);
      ref.invalidate(pipelinesProvider);
      final id = ref.read(selectedPipelineIdProvider);
      if (id != null) ref.invalidate(pipelineBoardProvider(id));
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _createPipeline() async {
    await _perform(() async {
      final created =
          await ref.read(pipelineRepositoryProvider).createSalesPipeline();
      ref.read(selectedPipelineIdProvider.notifier).state = created.id;
      return 'Sales pipeline created.';
    });
  }

  Future<void> _addDeal(String pipelineId) async {
    final title = _titleController.text.trim();
    if (title.isEmpty) {
      setState(() => _error = 'Enter a deal name.');
      return;
    }
    final amount = _amountController.text.trim();
    await _perform(() async {
      await ref.read(pipelineRepositoryProvider).createDeal(
            pipelineId: pipelineId,
            title: title,
            amount: amount.isEmpty ? null : amount,
          );
      _titleController.clear();
      _amountController.clear();
      return 'Deal added.';
    });
  }

  Future<void> _moveDeal(Deal deal, String stageKey) async {
    if (stageKey == deal.stageKey) return;
    await _perform(() async {
      await ref
          .read(pipelineRepositoryProvider)
          .moveDeal(dealId: deal.id, stageKey: stageKey);
      return 'Deal moved.';
    });
  }

  Future<void> _deleteDeal(Deal deal) async {
    final confirmed = await confirmCrmDelete(context, itemName: deal.title);
    if (!confirmed || !mounted) return;
    await _perform(() async {
      await ref.read(pipelineRepositoryProvider).deleteDeal(deal.id);
      return 'Deal deleted.';
    });
  }

  Future<void> _markWon(Deal deal) async {
    await _perform(() async {
      await ref.read(pipelineRepositoryProvider).markWon(deal.id);
      return 'Deal won.';
    });
  }

  Future<void> _markLost(Deal deal) async {
    final reason = await showDialog<String>(
      context: context,
      builder: (context) => const _LostReasonDialog(),
    );
    if (reason == null || reason.isEmpty) return;
    await _perform(() async {
      await ref
          .read(pipelineRepositoryProvider)
          .markLost(dealId: deal.id, reason: reason);
      return 'Deal marked lost.';
    });
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final pipelines = ref.watch(pipelinesProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Pipeline')),
      body: Column(
        children: [
          // Notices sit outside the async branches so they stay visible while the list reloads.
          if (_notice != null) CrmNotice(text: _notice!),
          if (_error != null) CrmNotice(text: _error!, isError: true),
          Expanded(
            child: pipelines.when(
              loading: () => const CrmLoadingView(),
              error: (error, _) => CrmErrorView(
                message: crmErrorText(error),
                onRetry: () => ref.invalidate(pipelinesProvider),
              ),
              data: (list) {
                if (list.isEmpty) {
                  return ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      const Text(
                          'Create a sales pipeline to start tracking deals.'),
                      const SizedBox(height: 12),
                      if (access.canWrite)
                        FilledButton(
                          onPressed: _busy ? null : _createPipeline,
                          child: const Text('Create sales pipeline'),
                        ),
                    ],
                  );
                }
                final selectedId = ref.watch(selectedPipelineIdProvider);
                final pipeline = list.firstWhere((p) => p.id == selectedId,
                    orElse: () => list.first);
                return ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    DropdownButton<String>(
                      value: pipeline.id,
                      items: [
                        for (final p in list)
                          DropdownMenuItem(value: p.id, child: Text(p.name))
                      ],
                      onChanged: (value) {
                        if (value != null) {
                          ref.read(selectedPipelineIdProvider.notifier).state =
                              value;
                        }
                      },
                    ),
                    _BoardSection(
                      pipeline: pipeline,
                      access: access,
                      busy: _busy,
                      titleController: _titleController,
                      amountController: _amountController,
                      onAddDeal: () => _addDeal(pipeline.id),
                      onMove: _moveDeal,
                      onWon: _markWon,
                      onLost: _markLost,
                      onDelete: _deleteDeal,
                    ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _BoardSection extends ConsumerWidget {
  const _BoardSection({
    required this.pipeline,
    required this.access,
    required this.busy,
    required this.titleController,
    required this.amountController,
    required this.onAddDeal,
    required this.onMove,
    required this.onWon,
    required this.onLost,
    required this.onDelete,
  });

  final Pipeline pipeline;
  final CrmAccess access;
  final bool busy;
  final TextEditingController titleController;
  final TextEditingController amountController;
  final VoidCallback onAddDeal;
  final Future<void> Function(Deal deal, String stageKey) onMove;
  final Future<void> Function(Deal deal) onWon;
  final Future<void> Function(Deal deal) onLost;
  final Future<void> Function(Deal deal) onDelete;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final board = ref.watch(pipelineBoardProvider(pipeline.id));
    return board.when(
      loading: () =>
          const Padding(padding: EdgeInsets.all(24), child: CrmLoadingView()),
      error: (error, _) => CrmErrorView(
        message: crmErrorText(error),
        onRetry: () => ref.invalidate(pipelineBoardProvider(pipeline.id)),
      ),
      data: (data) {
        final forecast = data.forecast;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Forecast (${forecast.currency})',
                        style: Theme.of(context).textTheme.titleMedium),
                    Text('Open pipeline: ${forecast.openAmount}'),
                    Text('Weighted forecast: ${forecast.weightedOpenAmount}'),
                    Text('Won: ${forecast.wonAmount}'),
                    Text(
                        'Win rate: ${forecast.winRatePercent == null ? '-' : '${forecast.winRatePercent}%'}'),
                  ],
                ),
              ),
            ),
            if (access.canWrite) ...[
              const SizedBox(height: 12),
              TextField(
                controller: titleController,
                decoration: const InputDecoration(labelText: 'Deal name'),
              ),
              TextField(
                controller: amountController,
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(labelText: 'Amount'),
              ),
              const SizedBox(height: 8),
              FilledButton(
                onPressed: busy ? null : onAddDeal,
                child: const Text('Add deal'),
              ),
            ],
            for (final stage in pipeline.stages) ...[
              const SizedBox(height: 16),
              Text(
                '${stage.name} (${stage.probability}%)',
                style: Theme.of(context).textTheme.titleSmall,
              ),
              if (data.deals.where((d) => d.stageKey == stage.key).isEmpty)
                const Padding(
                    padding: EdgeInsets.symmetric(vertical: 8),
                    child: Text('No open deals.')),
              for (final deal
                  in data.deals.where((d) => d.stageKey == stage.key))
                _DealCard(
                  deal: deal,
                  stages: pipeline.stages,
                  canWrite: access.canWrite,
                  canDelete: access.canDelete,
                  busy: busy,
                  onMove: onMove,
                  onWon: onWon,
                  onLost: onLost,
                  onDelete: onDelete,
                ),
            ],
          ],
        );
      },
    );
  }
}

class _DealCard extends StatelessWidget {
  const _DealCard({
    required this.deal,
    required this.stages,
    required this.canWrite,
    required this.canDelete,
    required this.busy,
    required this.onMove,
    required this.onWon,
    required this.onLost,
    required this.onDelete,
  });

  final Deal deal;
  final List<PipelineStage> stages;
  final bool canWrite;
  final bool canDelete;
  final bool busy;
  final Future<void> Function(Deal deal, String stageKey) onMove;
  final Future<void> Function(Deal deal) onWon;
  final Future<void> Function(Deal deal) onLost;
  final Future<void> Function(Deal deal) onDelete;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(deal.title, style: Theme.of(context).textTheme.titleSmall),
            Text(deal.amountLabel),
            if (canWrite)
              Wrap(
                spacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  DropdownButton<String>(
                    value: stages.any((s) => s.key == deal.stageKey)
                        ? deal.stageKey
                        : null,
                    hint: const Text('Move to'),
                    items: [
                      for (final s in stages)
                        DropdownMenuItem(value: s.key, child: Text(s.name))
                    ],
                    onChanged: busy
                        ? null
                        : (value) {
                            if (value != null) onMove(deal, value);
                          },
                  ),
                  OutlinedButton(
                      onPressed: busy ? null : () => onWon(deal),
                      child: const Text('Won')),
                  OutlinedButton(
                      onPressed: busy ? null : () => onLost(deal),
                      child: const Text('Lost')),
                  if (canDelete)
                    OutlinedButton(
                      key: Key('delete-deal-${deal.id}'),
                      onPressed: busy ? null : () => onDelete(deal),
                      child: const Text('Delete'),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

class _LostReasonDialog extends StatefulWidget {
  const _LostReasonDialog();

  @override
  State<_LostReasonDialog> createState() => _LostReasonDialogState();
}

class _LostReasonDialogState extends State<_LostReasonDialog> {
  final _controller = TextEditingController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Why was the deal lost?'),
      content: TextField(
        controller: _controller,
        autofocus: true,
        decoration: const InputDecoration(labelText: 'Reason'),
      ),
      actions: [
        TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Cancel')),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(_controller.text.trim()),
          child: const Text('Mark lost'),
        ),
      ],
    );
  }
}

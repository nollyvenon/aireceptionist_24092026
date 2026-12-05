import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';
import 'package:voicedesk_mobile/features/deals/presentation/deals_providers.dart';

/// Creates a deal in a pipeline at one of its stages. The pipeline comes from the list screen.
class DealFormScreen extends ConsumerStatefulWidget {
  const DealFormScreen({this.pipelineId, super.key});

  final String? pipelineId;

  @override
  ConsumerState<DealFormScreen> createState() => _DealFormScreenState();
}

class _DealFormScreenState extends ConsumerState<DealFormScreen> {
  final _formKey = GlobalKey<FormState>();
  final _titleController = TextEditingController();
  final _amountController = TextEditingController();
  final _currencyController = TextEditingController(text: 'USD');
  String? _stageKey;
  DateTime? _closeDate;
  bool _submitting = false;

  @override
  void dispose() {
    _titleController.dispose();
    _amountController.dispose();
    _currencyController.dispose();
    super.dispose();
  }

  Pipeline? _pipeline(List<Pipeline> pipelines) {
    for (final pipeline in pipelines) {
      if (pipeline.id == widget.pipelineId) {
        return pipeline;
      }
    }
    return pipelines.isEmpty ? null : pipelines.first;
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _closeDate ?? now,
      firstDate: DateTime(now.year - 1),
      lastDate: DateTime(now.year + 10),
    );
    if (picked != null && mounted) {
      setState(() => _closeDate = picked);
    }
  }

  Future<void> _submit(Pipeline pipeline) async {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    final amountText = _amountController.text.trim();
    setState(() => _submitting = true);
    try {
      final deal = await ref.read(dealsRepositoryProvider).createDeal(
            pipelineId: pipeline.id,
            title: _titleController.text.trim(),
            currency: _currencyController.text.trim().toUpperCase(),
            stageKey: _stageKey ?? pipeline.stages.first.key,
            amount: amountText.isEmpty ? null : double.parse(amountText),
            expectedCloseDate: _closeDate,
          );
      ref.invalidate(dealsListProvider);
      ref.invalidate(forecastProvider);
      if (mounted) {
        context.go('/deals/${deal.id}');
      }
    } on ApiFailure catch (failure) {
      if (mounted) {
        showFailure(context, failure.message);
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final pipelines = ref.watch(pipelinesProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('New deal')),
      body: pipelines.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(pipelinesProvider),
        ),
        data: (result) {
          final pipeline = _pipeline(result.data);
          if (pipeline == null) {
            return const EmptyView(icon: Icons.view_kanban_outlined, message: 'Create a pipeline before adding deals.');
          }
          final stageKey = _stageKey ?? pipeline.stages.first.key;
          return Form(
            key: _formKey,
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text('Pipeline: ${pipeline.name}', key: const Key('form-pipeline')),
                const SizedBox(height: 12),
                TextFormField(
                  key: const Key('deal-title-field'),
                  controller: _titleController,
                  maxLength: 255,
                  decoration: const InputDecoration(labelText: 'Deal title'),
                  validator: (value) => (value == null || value.trim().isEmpty) ? 'Enter a title' : null,
                ),
                TextFormField(
                  key: const Key('deal-amount-field'),
                  controller: _amountController,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'Amount (optional)'),
                  validator: (value) {
                    final text = value?.trim() ?? '';
                    if (text.isEmpty) {
                      return null;
                    }
                    final amount = double.tryParse(text);
                    if (amount == null || amount < 0) {
                      return 'Enter an amount of zero or more';
                    }
                    return null;
                  },
                ),
                TextFormField(
                  key: const Key('deal-currency-field'),
                  controller: _currencyController,
                  maxLength: 3,
                  textCapitalization: TextCapitalization.characters,
                  decoration: const InputDecoration(labelText: 'Currency (three letters)'),
                  validator: (value) => RegExp(r'^[A-Za-z]{3}$').hasMatch(value?.trim() ?? '')
                      ? null
                      : 'Use a three-letter code such as USD',
                ),
                DropdownButtonFormField<String>(
                  key: const Key('deal-stage-field'),
                  decoration: const InputDecoration(labelText: 'Stage'),
                  initialValue: stageKey,
                  items: [
                    for (final stage in pipeline.stages) DropdownMenuItem(value: stage.key, child: Text(stage.name)),
                  ],
                  onChanged: (value) => setState(() => _stageKey = value),
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  key: const Key('deal-close-date'),
                  onPressed: _pickDate,
                  icon: const Icon(Icons.event),
                  label: Text(
                    _closeDate == null
                        ? 'Expected close date (optional)'
                        : 'Expected close: ${DateFormat('d MMM yyyy').format(_closeDate!)}',
                  ),
                ),
                const SizedBox(height: 24),
                FilledButton(
                  key: const Key('save-deal-button'),
                  onPressed: _submitting ? null : () => _submit(pipeline),
                  child: const Text('Create deal'),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

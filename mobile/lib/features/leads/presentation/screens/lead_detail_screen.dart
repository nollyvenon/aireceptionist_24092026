import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/widgets/confirm_dialog.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';
import 'package:voicedesk_mobile/features/leads/presentation/leads_providers.dart';

/// One lead: contact details, the score and why it has that score, and the actions the role allows.
class LeadDetailScreen extends ConsumerWidget {
  const LeadDetailScreen({required this.leadId, super.key});

  final String leadId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detail = ref.watch(leadDetailProvider(leadId));
    final role = ref.watch(currentRoleProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Lead'),
        actions: [
          IconButton(
            key: const Key('refresh-lead'),
            tooltip: 'Refresh',
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(leadDetailProvider(leadId)),
          ),
        ],
      ),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(leadDetailProvider(leadId)),
        ),
        data: (result) => _LeadDetailBody(result: result, role: role, leadId: leadId),
      ),
    );
  }
}

class _LeadDetailBody extends ConsumerStatefulWidget {
  const _LeadDetailBody({required this.result, required this.role, required this.leadId});

  final CachedResult<Lead> result;
  final AppRole role;
  final String leadId;

  @override
  ConsumerState<_LeadDetailBody> createState() => _LeadDetailBodyState();
}

class _LeadDetailBodyState extends ConsumerState<_LeadDetailBody> {
  bool _busy = false;

  Future<void> _run(Future<void> Function() action, {String? success}) async {
    setState(() => _busy = true);
    try {
      await action();
      ref.invalidate(leadDetailProvider(widget.leadId));
      ref.invalidate(leadsListProvider);
      if (success != null && mounted) {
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

  Future<void> _setStatus(String status) {
    return _run(
      () async => ref.read(leadsRepositoryProvider).updateLead(widget.leadId, status: status),
      success: 'Status set to ${labelize(status)}.',
    );
  }

  Future<void> _editScoreOverride() async {
    final lead = widget.result.data;
    final entered = await showDialog<_ScoreChoice>(
      context: context,
      builder: (context) => _ScoreOverrideDialog(current: lead.scoreOverride),
    );
    if (entered == null) {
      return;
    }
    await _run(
      () async => ref.read(leadsRepositoryProvider).updateLead(
            widget.leadId,
            scoreOverride: entered.value,
            clearOverride: entered.value == null,
          ),
      success: entered.value == null ? 'Score override removed.' : 'Score override saved.',
    );
  }

  Future<void> _convert() async {
    final confirmed = await confirmAction(
      context,
      title: 'Convert to contact?',
      message: 'The lead becomes a contact and keeps its history.',
      action: 'Convert',
    );
    if (!confirmed) {
      return;
    }
    await _run(
      () async => ref.read(leadsRepositoryProvider).convertLead(widget.leadId),
      success: 'Converted to a contact.',
    );
  }

  Future<void> _delete() async {
    final confirmed = await confirmAction(
      context,
      title: 'Delete this lead?',
      message: 'Deleting cannot be undone.',
      action: 'Delete',
    );
    if (!confirmed) {
      return;
    }
    setState(() => _busy = true);
    try {
      await ref.read(leadsRepositoryProvider).deleteLead(widget.leadId);
      ref.invalidate(leadsListProvider);
      if (mounted) {
        context.go('/leads');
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
    final lead = widget.result.data;
    final canWrite = widget.role.canWrite && !lead.isConverted;
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (widget.result.fromCache && widget.result.savedAt != null) OfflineBanner(savedAt: widget.result.savedAt!),
        Text(lead.fullName, style: theme.textTheme.headlineSmall, key: const Key('lead-name')),
        const SizedBox(height: 4),
        Text(labelize(lead.status), key: const Key('lead-status')),
        const SizedBox(height: 16),
        _Field(label: 'Email', value: lead.email ?? '-'),
        _Field(label: 'Phone', value: lead.phone ?? '-'),
        _Field(label: 'Company', value: lead.companyName ?? '-'),
        _Field(label: 'Source', value: lead.source ?? '-'),
        _Field(label: 'Created', value: formatLongDateTime(lead.createdAt)),
        _Field(label: 'Score', value: '${lead.effectiveScore}', valueKey: const Key('lead-effective-score')),
        if (lead.scoreOverride != null) _Field(label: 'Override', value: '${lead.scoreOverride}'),
        const SizedBox(height: 8),
        if (lead.scoreFactors.isNotEmpty) ...[
          Text('Why this score', style: theme.textTheme.titleMedium),
          for (final factor in lead.scoreFactors)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              title: Text(factor.rule),
              trailing: Text('+${factor.points}'),
            ),
        ],
        const Divider(height: 32),
        if (canWrite) ...[
          Text('Status', style: theme.textTheme.titleMedium),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: [
              for (final status in LeadStatus.all)
                if (status != 'converted')
                  ChoiceChip(
                    key: Key('set-status-$status'),
                    label: Text(labelize(status)),
                    selected: lead.status == status,
                    onSelected: _busy || lead.status == status ? null : (_) => _setStatus(status),
                  ),
            ],
          ),
          const SizedBox(height: 16),
          OutlinedButton.icon(
            key: const Key('edit-score-override'),
            onPressed: _busy ? null : _editScoreOverride,
            icon: const Icon(Icons.tune),
            label: const Text('Set score'),
          ),
          const SizedBox(height: 8),
          FilledButton.icon(
            key: const Key('convert-lead'),
            onPressed: _busy ? null : _convert,
            icon: const Icon(Icons.person_add_alt_1),
            label: const Text('Convert to contact'),
          ),
        ],
        if (widget.role.canDelete) ...[
          const SizedBox(height: 16),
          TextButton.icon(
            key: const Key('delete-lead'),
            onPressed: _busy ? null : _delete,
            icon: const Icon(Icons.delete_outline),
            label: const Text('Delete lead'),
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

/// The score the user chose in the dialog. A null value clears the override.
class _ScoreChoice {
  const _ScoreChoice(this.value);

  final int? value;
}

class _ScoreOverrideDialog extends StatefulWidget {
  const _ScoreOverrideDialog({required this.current});

  final int? current;

  @override
  State<_ScoreOverrideDialog> createState() => _ScoreOverrideDialogState();
}

class _ScoreOverrideDialogState extends State<_ScoreOverrideDialog> {
  late final TextEditingController _controller = TextEditingController(text: widget.current?.toString() ?? '');
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _save() {
    final value = int.tryParse(_controller.text.trim());
    if (value == null || value < 0 || value > 100) {
      setState(() => _error = 'Enter a whole number from 0 to 100');
      return;
    }
    Navigator.of(context).pop(_ScoreChoice(value));
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Score override'),
      content: TextField(
        key: const Key('score-override-field'),
        controller: _controller,
        keyboardType: TextInputType.number,
        decoration: InputDecoration(labelText: 'Score (0 to 100)', errorText: _error),
      ),
      actions: [
        TextButton(
          key: const Key('clear-score-override'),
          onPressed: () => Navigator.of(context).pop(const _ScoreChoice(null)),
          child: const Text('Use automatic score'),
        ),
        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Cancel')),
        FilledButton(key: const Key('save-score-override'), onPressed: _save, child: const Text('Save')),
      ],
    );
  }
}

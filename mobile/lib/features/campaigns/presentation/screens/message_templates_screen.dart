import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/campaigns/data/templates_repository.dart';
import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/providers/campaigns_providers.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

/// Message templates that campaigns start from. Members who can write create them; managers and owners delete them.
class MessageTemplatesScreen extends ConsumerStatefulWidget {
  const MessageTemplatesScreen({super.key});

  @override
  ConsumerState<MessageTemplatesScreen> createState() =>
      _MessageTemplatesScreenState();
}

class _MessageTemplatesScreenState
    extends ConsumerState<MessageTemplatesScreen> {
  final _nameController = TextEditingController();
  final _subjectController = TextEditingController();
  final _bodyController = TextEditingController();
  String _channel = 'sms';
  String? _notice;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _nameController.dispose();
    _subjectController.dispose();
    _bodyController.dispose();
    super.dispose();
  }

  String? _validate() {
    if (_nameController.text.trim().isEmpty) return 'Enter a template name.';
    if (_bodyController.text.trim().isEmpty) return 'Enter the message text.';
    return null;
  }

  Future<void> _save() async {
    final problem = _validate();
    if (problem != null) {
      setState(() {
        _notice = null;
        _error = problem;
      });
      return;
    }
    setState(() {
      _busy = true;
      _notice = null;
      _error = null;
    });
    final name = _nameController.text.trim();
    try {
      await ref.read(templatesRepositoryProvider).create(TemplateDraft(
            name: name,
            channel: _channel,
            subject: _subjectController.text.trim(),
            body: _bodyController.text.trim(),
          ));
      if (!mounted) return;
      _nameController.clear();
      _subjectController.clear();
      _bodyController.clear();
      setState(() => _notice = 'Saved template $name.');
      ref.invalidate(messageTemplatesProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete(MessageTemplate template) async {
    final confirmed =
        await confirmCrmDelete(context, itemName: template.name);
    if (!confirmed || !mounted) return;
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await ref.read(templatesRepositoryProvider).delete(template.id);
      if (!mounted) return;
      setState(() => _notice = 'Deleted ${template.name}.');
      ref.invalidate(messageTemplatesProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final templates = ref.watch(messageTemplatesProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Message templates')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (access.canWrite) ...[
            TextField(
              key: const Key('template-name'),
              controller: _nameController,
              decoration: const InputDecoration(labelText: 'Template name'),
            ),
            DropdownButtonFormField<String>(
              key: const Key('template-channel'),
              initialValue: _channel,
              decoration: const InputDecoration(labelText: 'Channel'),
              items: [
                for (final channel in kCampaignChannels)
                  DropdownMenuItem(
                      value: channel,
                      child: Text(kCampaignChannelLabels[channel] ?? channel)),
              ],
              onChanged: (value) {
                if (value != null) setState(() => _channel = value);
              },
            ),
            TextField(
              key: const Key('template-subject'),
              controller: _subjectController,
              decoration: const InputDecoration(
                  labelText: 'Subject (optional, for email)'),
            ),
            TextField(
              key: const Key('template-body'),
              controller: _bodyController,
              minLines: 3,
              maxLines: 6,
              decoration: const InputDecoration(labelText: 'Message'),
            ),
            const SizedBox(height: 8),
            FilledButton(
              key: const Key('save-template'),
              onPressed: _busy ? null : _save,
              child: const Text('Save template'),
            ),
            if (_notice != null) CrmNotice(text: _notice!),
            if (_error != null) CrmNotice(text: _error!, isError: true),
            const Divider(height: 32),
          ] else if (_error != null)
            CrmNotice(text: _error!, isError: true),
          templates.when(
            loading: () => const Padding(
                padding: EdgeInsets.all(24), child: CrmLoadingView()),
            error: (error, _) => CrmErrorView(
              message: crmErrorText(error),
              onRetry: () => ref.invalidate(messageTemplatesProvider),
            ),
            data: (page) {
              if (page.items.isEmpty) {
                return const CrmEmptyView(message: 'No message templates yet');
              }
              return Column(
                children: [
                  for (final template in page.items)
                    ListTile(
                      key: Key('template-${template.id}'),
                      title: Text(template.name),
                      subtitle: Text(
                        '${kCampaignChannelLabels[template.channel] ?? template.channel} · ${template.body}',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                      ),
                      trailing: access.canDelete
                          ? IconButton(
                              key: Key('delete-template-${template.id}'),
                              tooltip: 'Delete ${template.name}',
                              icon: const Icon(Icons.delete_outline),
                              onPressed: () => _delete(template),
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

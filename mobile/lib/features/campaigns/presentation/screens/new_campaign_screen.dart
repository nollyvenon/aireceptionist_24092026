import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/campaigns/data/templates_repository.dart';
import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/providers/campaigns_providers.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';

/// Limits from the server (MAX_SMS_CHARACTERS and MAX_EMAIL_CHARACTERS in schemas/messaging.py).
const int kSmsMaxCharacters = 1600;
const int kEmailMaxCharacters = 20000;
const int kBriefMaxCharacters = 1000;

class NewCampaignScreen extends ConsumerStatefulWidget {
  const NewCampaignScreen({super.key});

  @override
  ConsumerState<NewCampaignScreen> createState() => _NewCampaignScreenState();
}

class _NewCampaignScreenState extends ConsumerState<NewCampaignScreen> {
  final _formKey = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _subject = TextEditingController();
  final _body = TextEditingController();
  final _tag = TextEditingController();
  final _targetUrl = TextEditingController();
  final _utmSource = TextEditingController();
  final _utmMedium = TextEditingController();
  final _utmCampaign = TextEditingController();
  final _utmContent = TextEditingController();
  final _goalTarget = TextEditingController();
  final _brief = TextEditingController();
  String _channel = 'sms';
  String? _goalType;
  String? _draftNote;
  String? _templateNote;
  String? _error;
  bool _saving = false;

  List<TextEditingController> get _controllers => [
        _name,
        _subject,
        _body,
        _tag,
        _targetUrl,
        _utmSource,
        _utmMedium,
        _utmCampaign,
        _utmContent,
        _goalTarget,
        _brief,
      ];

  @override
  void dispose() {
    for (final controller in _controllers) {
      controller.dispose();
    }
    super.dispose();
  }

  /// Fills the channel, subject and message from a saved template, as the web campaign page does.
  void _applyTemplate(MessageTemplate template) {
    setState(() {
      _channel = template.channel;
      _subject.text = template.subject ?? '';
      _body.text = template.body;
      _templateNote = 'Started from the template "${template.name}".';
    });
  }

  String? _optional(TextEditingController controller) {
    final text = controller.text.trim();
    return text.isEmpty ? null : text;
  }

  String? _validateBody(String? value) {
    if (value == null || value.trim().isEmpty) return 'Enter a message.';
    final limit = _channel == 'sms' || _channel == 'whatsapp'
        ? kSmsMaxCharacters
        : kEmailMaxCharacters;
    if (_channel != 'email' && value.trim().length > limit) {
      return 'A text message is limited to $limit characters.';
    }
    return null;
  }

  Future<void> _draftWithAi() async {
    final brief = _brief.text.trim();
    if (brief.isEmpty) return;
    setState(() {
      _error = null;
      _draftNote = null;
    });
    try {
      final draft = await ref
          .read(campaignsRepositoryProvider)
          .draftWithAi(brief: brief, channel: _channel);
      if (!mounted) return;
      setState(() {
        _subject.text = draft.subject;
        _body.text = draft.body;
        _draftNote = draft.note;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    final goalType = _goalType;
    final goalTarget = int.tryParse(_goalTarget.text.trim());
    if (goalType != null && (goalTarget == null || goalTarget < 1)) {
      setState(() => _error = 'Enter a goal target of 1 or more.');
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(campaignsRepositoryProvider).create(
            CampaignDraft(
              name: _name.text.trim(),
              channel: _channel,
              body: _body.text.trim(),
              subject: _optional(_subject),
              segmentTag: _optional(_tag),
              tracking: CampaignTrackingDraft(
                targetUrl: _optional(_targetUrl),
                utmSource: _optional(_utmSource),
                utmMedium: _optional(_utmMedium),
                utmCampaign: _optional(_utmCampaign),
                utmContent: _optional(_utmContent),
                goalType: goalType,
                goalTarget: goalType == null ? null : goalTarget,
              ),
            ),
          );
      ref.invalidate(campaignsProvider);
      if (!mounted) return;
      context.pop();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('New campaign')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            _TemplatePicker(onSelected: _applyTemplate),
            if (_templateNote != null) CrmNotice(text: _templateNote!),
            TextFormField(
              key: const Key('campaign-name'),
              controller: _name,
              decoration: const InputDecoration(labelText: 'Name'),
              validator: (value) => (value == null || value.trim().isEmpty)
                  ? 'Enter a name.'
                  : null,
            ),
            DropdownButtonFormField<String>(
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
            if (_channel == 'email')
              TextFormField(
                controller: _subject,
                decoration: const InputDecoration(labelText: 'Subject'),
                validator: (value) => (value == null || value.trim().isEmpty)
                    ? 'An email needs a subject.'
                    : null,
              ),
            TextFormField(
              controller: _tag,
              decoration:
                  const InputDecoration(labelText: 'Segment tag (optional)'),
            ),
            TextFormField(
              key: const Key('campaign-body'),
              controller: _body,
              maxLines: 4,
              decoration: const InputDecoration(labelText: 'Message'),
              validator: _validateBody,
            ),
            const SizedBox(height: 16),
            ExpansionTile(
              title: const Text('Writing help'),
              children: [
                TextField(
                  controller: _brief,
                  onChanged: (_) => setState(() {}),
                  maxLength: kBriefMaxCharacters,
                  maxLines: 2,
                  decoration:
                      const InputDecoration(labelText: 'AI brief (optional)'),
                ),
                OutlinedButton(
                  key: const Key('draft-with-ai'),
                  onPressed: _brief.text.trim().isEmpty ? null : _draftWithAi,
                  child: const Text('Draft with AI'),
                ),
                if (_draftNote != null) CrmNotice(text: _draftNote!),
              ],
            ),
            ExpansionTile(
              title: const Text('Tracking (optional)'),
              children: [
                TextFormField(
                  controller: _targetUrl,
                  keyboardType: TextInputType.url,
                  decoration: const InputDecoration(
                      labelText: 'Destination link', hintText: 'https://'),
                ),
                TextFormField(
                    controller: _utmSource,
                    decoration: const InputDecoration(labelText: 'UTM source')),
                TextFormField(
                    controller: _utmMedium,
                    decoration: const InputDecoration(labelText: 'UTM medium')),
                TextFormField(
                    controller: _utmCampaign,
                    decoration:
                        const InputDecoration(labelText: 'UTM campaign')),
                TextFormField(
                    controller: _utmContent,
                    decoration:
                        const InputDecoration(labelText: 'UTM content')),
                Text(
                  'Conversion goal',
                  style: Theme.of(context).textTheme.labelLarge,
                ),
                Wrap(
                  spacing: 8,
                  children: [
                    ChoiceChip(
                      key: const Key('goal-none'),
                      label: const Text('No goal'),
                      selected: _goalType == null,
                      onSelected: (_) => setState(() => _goalType = null),
                    ),
                    for (final entry in kCampaignGoalLabels.entries)
                      ChoiceChip(
                        key: Key('goal-${entry.key}'),
                        label: Text(entry.value),
                        selected: _goalType == entry.key,
                        onSelected: (_) =>
                            setState(() => _goalType = entry.key),
                      ),
                  ],
                ),
                TextFormField(
                  controller: _goalTarget,
                  keyboardType: TextInputType.number,
                  decoration: const InputDecoration(labelText: 'Goal target'),
                ),
              ],
            ),
            const SizedBox(height: 16),
            if (_error != null) CrmNotice(text: _error!, isError: true),
            FilledButton(
              key: const Key('save-campaign'),
              onPressed: _saving ? null : _save,
              child: const Text('Save draft'),
            ),
          ],
        ),
      ),
    );
  }
}

/// Lets the author start a campaign from a saved template. Nothing is shown when no templates exist.
class _TemplatePicker extends ConsumerWidget {
  const _TemplatePicker({required this.onSelected});

  final ValueChanged<MessageTemplate> onSelected;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final templates = ref.watch(messageTemplatesProvider);
    return templates.when(
      loading: () => const SizedBox.shrink(),
      error: (error, _) => CrmNotice(
        text: 'Templates could not be loaded: ${crmErrorText(error)}',
        isError: true,
      ),
      data: (page) {
        if (page.items.isEmpty) return const SizedBox.shrink();
        return DropdownButtonFormField<String>(
          key: const Key('campaign-template'),
          decoration: const InputDecoration(labelText: 'Start from a template'),
          items: [
            for (final template in page.items)
              DropdownMenuItem(value: template.id, child: Text(template.name)),
          ],
          onChanged: (id) {
            final selected = page.items.where((item) => item.id == id);
            if (selected.isNotEmpty) onSelected(selected.first);
          },
        );
      },
    );
  }
}

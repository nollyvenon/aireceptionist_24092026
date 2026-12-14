import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/providers/campaigns_providers.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class CampaignsScreen extends ConsumerStatefulWidget {
  const CampaignsScreen({super.key});

  @override
  ConsumerState<CampaignsScreen> createState() => _CampaignsScreenState();
}

class _CampaignsScreenState extends ConsumerState<CampaignsScreen> {
  final Map<String, CampaignAudience> _audiences = {};
  String? _notice;
  String? _error;
  String? _busyId;

  Future<void> _act(Campaign campaign, Future<Object?> Function() action,
      String success) async {
    setState(() {
      _busyId = campaign.id;
      _notice = null;
      _error = null;
    });
    try {
      await action();
      if (!mounted) return;
      setState(() => _notice = success);
      ref.invalidate(campaignsProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busyId = null);
    }
  }

  Future<void> _preview(Campaign campaign) async {
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      final audience =
          await ref.read(campaignsRepositoryProvider).audience(campaign.id);
      if (!mounted) return;
      setState(() => _audiences[campaign.id] = audience);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final campaigns = ref.watch(campaignsProvider);
    final repository = ref.watch(campaignsRepositoryProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Campaigns'),
        actions: [
          IconButton(
            tooltip: 'Message templates',
            icon: const Icon(Icons.description_outlined),
            onPressed: () => context.push('/campaigns/templates'),
          ),
          IconButton(
            tooltip: 'Calendar',
            icon: const Icon(Icons.calendar_month),
            onPressed: () => context.push('/campaigns/calendar'),
          ),
        ],
      ),
      floatingActionButton: access.canWrite
          ? FloatingActionButton.extended(
              onPressed: () => context.push('/campaigns/new'),
              icon: const Icon(Icons.add),
              label: const Text('New campaign'),
            )
          : null,
      body: Column(
        children: [
          if (_notice != null) CrmNotice(text: _notice!),
          if (_error != null) CrmNotice(text: _error!, isError: true),
          Expanded(
            child: campaigns.when(
              loading: () => const CrmLoadingView(),
              error: (error, _) => CrmErrorView(
                message: crmErrorText(error),
                onRetry: () => ref.invalidate(campaignsProvider),
              ),
              data: (page) {
                if (page.items.isEmpty) {
                  return const CrmEmptyView(message: 'No campaigns yet.');
                }
                return ListView.builder(
                  padding: const EdgeInsets.all(12),
                  itemCount: page.items.length,
                  itemBuilder: (context, index) {
                    final campaign = page.items[index];
                    return _CampaignCard(
                      campaign: campaign,
                      audience: _audiences[campaign.id],
                      canWrite: access.canWrite,
                      busy: _busyId == campaign.id,
                      onPreview: () => _preview(campaign),
                      onSchedule: () => _act(
                        campaign,
                        () => repository.schedule(campaign.id),
                        'Campaign scheduled.',
                      ),
                      onPause: () => _act(
                          campaign,
                          () => repository.pause(campaign.id),
                          'Campaign paused.'),
                      onResume: () => _act(
                          campaign,
                          () => repository.resume(campaign.id),
                          'Campaign resumed.'),
                      onCancel: () => _act(
                          campaign,
                          () => repository.cancel(campaign.id),
                          'Campaign cancelled.'),
                    );
                  },
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _CampaignCard extends StatelessWidget {
  const _CampaignCard({
    required this.campaign,
    required this.audience,
    required this.canWrite,
    required this.busy,
    required this.onPreview,
    required this.onSchedule,
    required this.onPause,
    required this.onResume,
    required this.onCancel,
  });

  final Campaign campaign;
  final CampaignAudience? audience;
  final bool canWrite;
  final bool busy;
  final VoidCallback onPreview;
  final VoidCallback onSchedule;
  final VoidCallback onPause;
  final VoidCallback onResume;
  final VoidCallback onCancel;

  @override
  Widget build(BuildContext context) {
    final actions = <Widget>[];
    if (canWrite && !busy) {
      if (campaign.canSchedule) {
        actions.add(OutlinedButton(
            onPressed: onPreview, child: const Text('Preview audience')));
        actions.add(
            FilledButton(onPressed: onSchedule, child: const Text('Schedule')));
      }
      if (campaign.canPause) {
        actions.add(
            OutlinedButton(onPressed: onPause, child: const Text('Pause')));
      }
      if (campaign.canResume) {
        actions.add(
            OutlinedButton(onPressed: onResume, child: const Text('Resume')));
      }
      if (campaign.canCancel) {
        actions.add(
            OutlinedButton(onPressed: onCancel, child: const Text('Cancel')));
      }
    }

    return Card(
      key: Key('campaign-${campaign.id}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${campaign.name}  ·  ${campaign.channel.toUpperCase()}  ·  ${campaign.status}',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 4),
            Text(campaign.recipientsLabel,
                style: Theme.of(context).textTheme.bodySmall),
            if (campaign.trackedUrl != null)
              Text('Tracked link: ${campaign.trackedUrl}'),
            if (campaign.goal != null) Text('Goal: ${campaign.goal!.label}'),
            if (busy)
              const Padding(
                  padding: EdgeInsets.all(8), child: LinearProgressIndicator()),
            if (actions.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(spacing: 8, runSpacing: 8, children: actions),
            ],
            if (audience != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  key: Key('audience-${campaign.id}'),
                  children: [
                    Text(
                        '${audience!.eligible} of ${audience!.matched} contacts can be reached.'),
                    for (final entry in audience!.blocked.entries)
                      Text('${entry.value} skipped: ${entry.key}'),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

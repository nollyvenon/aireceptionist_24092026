import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/providers/copilot_providers.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/widgets/copilot_subject_list.dart';

const Map<String, String> channelLabels = {
  'call': 'Call',
  'sms': 'Text message',
  'email': 'Email',
  'task': 'Task',
  'whatsapp': 'WhatsApp',
  'none': 'No channel',
};

/// Staff copilot: next steps for leads and deals, summaries of calls, and drafts for inbox replies.
/// Every result is text to read. Nothing is changed or sent from this screen.
class CopilotScreen extends ConsumerWidget {
  const CopilotScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final repository = ref.watch(copilotRepositoryProvider);
    return DefaultTabController(
      length: 4,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('AI copilot'),
          bottom: const TabBar(
            isScrollable: true,
            tabs: [
              Tab(text: 'Leads'),
              Tab(text: 'Deals'),
              Tab(text: 'Calls'),
              Tab(text: 'Inbox'),
            ],
          ),
        ),
        body: TabBarView(
          children: [
            CopilotSubjectList<NextActionsResult>(
              items: ref.watch(copilotLeadsProvider),
              emptyText: 'No leads yet.',
              actionLabel: 'Suggest next steps',
              run: repository.leadNextActions,
              render: _renderSuggestions,
            ),
            CopilotSubjectList<NextActionsResult>(
              items: ref.watch(copilotDealsProvider),
              emptyText: 'No open deals.',
              actionLabel: 'Suggest next steps',
              run: repository.dealNextActions,
              render: _renderSuggestions,
            ),
            CopilotSubjectList<CallSummaryResult>(
              items: ref.watch(copilotCallsProvider),
              emptyText: 'No calls yet.',
              actionLabel: 'Summarize call',
              run: repository.callSummary,
              render: _renderSummary,
            ),
            CopilotSubjectList<ReplyDraftResult>(
              items: ref.watch(copilotConversationsProvider),
              emptyText: 'No conversations yet.',
              actionLabel: 'Draft a reply',
              run: repository.replyDraft,
              render: _renderDraft,
            ),
          ],
        ),
      ),
    );
  }
}

Widget _renderSuggestions(BuildContext context, NextActionsResult result) {
  final theme = Theme.of(context);
  if (result.suggestions.isEmpty) {
    return const Text('No suggestions for this record.');
  }
  return Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      for (final suggestion in result.suggestions)
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(suggestion.title, style: theme.textTheme.bodyLarge),
              Text(
                (channelLabels[suggestion.channel] ?? 'No channel').toUpperCase(),
                style: theme.textTheme.labelSmall,
              ),
              Text(suggestion.rationale),
            ],
          ),
        ),
      Text(result.note, style: theme.textTheme.bodySmall),
    ],
  );
}

Widget _renderSummary(BuildContext context, CallSummaryResult result) {
  return Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(result.summary),
      const SizedBox(height: 6),
      Text(result.note, style: Theme.of(context).textTheme.bodySmall),
    ],
  );
}

Widget _renderDraft(BuildContext context, ReplyDraftResult result) {
  final theme = Theme.of(context);
  return Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      if (result.channel == 'email') Text('Subject: ${result.subject}', style: theme.textTheme.bodyLarge),
      Text(result.body),
      const SizedBox(height: 6),
      Text(result.note, style: theme.textTheme.bodySmall),
    ],
  );
}

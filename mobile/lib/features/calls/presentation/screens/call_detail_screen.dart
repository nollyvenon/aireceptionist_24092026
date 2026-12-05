import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';
import 'package:voicedesk_mobile/features/calls/presentation/calls_providers.dart';

/// One call: who was on it, how it went, the AI summary and the transcript.
class CallDetailScreen extends ConsumerWidget {
  const CallDetailScreen({required this.callId, super.key});

  final String callId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detail = ref.watch(callDetailProvider(callId));
    return Scaffold(
      appBar: AppBar(
        title: const Text('Call'),
        actions: [
          IconButton(
            key: const Key('refresh-call'),
            tooltip: 'Refresh',
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.invalidate(callDetailProvider(callId)),
          ),
        ],
      ),
      body: detail.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(callDetailProvider(callId)),
        ),
        data: (result) => _CallDetailBody(result: result),
      ),
    );
  }
}

class _CallDetailBody extends StatelessWidget {
  const _CallDetailBody({required this.result});

  final CachedResult<Call> result;

  @override
  Widget build(BuildContext context) {
    final call = result.data;
    final theme = Theme.of(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (result.fromCache && result.savedAt != null) OfflineBanner(savedAt: result.savedAt!),
        Text(call.counterpartNumber, style: theme.textTheme.headlineSmall, key: const Key('call-number')),
        const SizedBox(height: 4),
        Text(
          '${call.isOutbound ? 'Outbound' : 'Inbound'} · ${labelize(call.status)}',
          key: const Key('call-status'),
        ),
        const SizedBox(height: 16),
        _Field(label: 'Started', value: formatLongDateTime(call.startedAt ?? call.createdAt)),
        _Field(label: 'Ended', value: formatLongDateTime(call.endedAt)),
        _Field(label: 'Duration', value: formatDuration(call.durationSeconds)),
        _Field(label: 'Lead score', value: call.leadScore?.toStringAsFixed(0) ?? '-'),
        _Field(label: 'Appointment booked', value: call.appointmentScheduled ? 'Yes' : 'No'),
        _Field(label: 'Sentiment', value: call.sentiment == null ? '-' : labelize(call.sentiment!)),
        const Divider(height: 32),
        Text('Summary', style: theme.textTheme.titleMedium),
        const SizedBox(height: 8),
        Text(call.summary ?? 'No summary yet.', key: const Key('call-summary')),
        const Divider(height: 32),
        Text('Transcript', style: theme.textTheme.titleMedium),
        const SizedBox(height: 8),
        SelectableText(call.transcript ?? 'No transcript yet.', key: const Key('call-transcript')),
      ],
    );
  }
}

class _Field extends StatelessWidget {
  const _Field({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 160, child: Text(label, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: Colors.grey))),
          Expanded(child: Text(value)),
        ],
      ),
    );
  }
}

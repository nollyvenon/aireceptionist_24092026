import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/integrations/data/integrations_repository.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/providers/integrations_provider.dart';

/// Read-only status of the workspace's calendar, team chat and CRM integrations.
class IntegrationsScreen extends ConsumerWidget {
  const IntegrationsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final integrations = ref.watch(integrationsProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Integrations')),
      body: integrations.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (error, _) => _ErrorView(
          message: _messageFor(error),
          onRetry: () => ref.invalidate(integrationsProvider),
        ),
        data: (items) => items.isEmpty ? const _EmptyView() : _IntegrationList(items: items),
      ),
    );
  }
}

String _messageFor(Object error) {
  if (error is IntegrationsException) {
    return error.message;
  }
  return 'Could not load integrations.';
}

class _ErrorView extends StatelessWidget {
  const _ErrorView({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(message, textAlign: TextAlign.center),
            const SizedBox(height: 16),
            ElevatedButton(onPressed: onRetry, child: const Text('Try again')),
          ],
        ),
      ),
    );
  }
}

class _EmptyView extends StatelessWidget {
  const _EmptyView();

  @override
  Widget build(BuildContext context) {
    return const Center(child: Text('No integrations are available yet.'));
  }
}

class _IntegrationList extends StatelessWidget {
  const _IntegrationList({required this.items});

  final List<IntegrationStatus> items;

  @override
  Widget build(BuildContext context) {
    final children = <Widget>[];
    for (final kind in IntegrationKind.values) {
      final ofKind = items.where((item) => item.kind == kind).toList(growable: false);
      if (ofKind.isEmpty) {
        continue;
      }
      children.add(
        Padding(
          padding: const EdgeInsets.only(top: 16, bottom: 8),
          child: Text(kind.sectionTitle, style: Theme.of(context).textTheme.titleSmall),
        ),
      );
      children.addAll(ofKind.map((item) => _IntegrationTile(status: item)));
    }
    children.add(
      const Padding(
        padding: EdgeInsets.only(top: 24),
        child: Text(
          'Connections are set up on the web dashboard.',
          style: TextStyle(color: Colors.grey),
        ),
      ),
    );
    return ListView(padding: const EdgeInsets.all(20), children: children);
  }
}

class _IntegrationTile extends StatelessWidget {
  const _IntegrationTile({required this.status});

  final IntegrationStatus status;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: ListTile(
        title: Text(status.label),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(status.description),
            for (final line in _details(status)) Text(line),
          ],
        ),
        trailing: Text(
          status.state.label,
          style: TextStyle(color: _stateColor(status.state), fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}

List<String> _details(IntegrationStatus status) {
  final account = status.externalAccount;
  final linked = status.linkedRecords;
  final synced = status.lastSyncedAt;
  final error = status.lastError;
  return [
    if (!status.available) 'This server has no ${status.label} app yet.',
    if (account != null) 'Account: $account',
    if (linked != null) '$linked linked contacts',
    if (synced != null) 'Last synced ${_formatTimestamp(synced)}',
    if (status.state == IntegrationState.needsReauth)
      '${status.label} refused the saved authorization. Reconnect it on the web dashboard.',
    if (error != null) 'Last error: $error',
  ];
}

Color _stateColor(IntegrationState state) {
  return switch (state) {
    IntegrationState.connected => Colors.green,
    IntegrationState.needsReauth => Colors.red,
    IntegrationState.notConnected => Colors.grey,
  };
}

String _formatTimestamp(DateTime value) {
  final local = value.toLocal();
  return '${local.year}-${_twoDigits(local.month)}-${_twoDigits(local.day)} '
      '${_twoDigits(local.hour)}:${_twoDigits(local.minute)}';
}

String _twoDigits(int value) => value.toString().padLeft(2, '0');

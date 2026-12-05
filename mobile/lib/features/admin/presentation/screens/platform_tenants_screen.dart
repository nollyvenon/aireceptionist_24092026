import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/config/theme.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_tenant.dart';
import 'package:voicedesk_mobile/features/admin/presentation/providers/platform_tenants_provider.dart';

/// Platform console on mobile: find a workspace, suspend it, or reactivate it. It mirrors the tenant
/// list of the web console. Usage, plans, feature flags, logs and backups are web-only in this release.
class PlatformTenantsScreen extends ConsumerStatefulWidget {
  const PlatformTenantsScreen({super.key});

  @override
  ConsumerState<PlatformTenantsScreen> createState() => _PlatformTenantsScreenState();
}

class _PlatformTenantsScreenState extends ConsumerState<PlatformTenantsScreen> {
  final _searchController = TextEditingController();

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(platformTenantsProvider);
    final notifier = ref.read(platformTenantsProvider.notifier);

    return Scaffold(
      appBar: AppBar(title: const Text('Platform tenants')),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    key: const Key('tenant-search'),
                    controller: _searchController,
                    decoration: const InputDecoration(labelText: 'Name, slug or email'),
                    textInputAction: TextInputAction.search,
                    onSubmitted: (value) => notifier.search(value),
                  ),
                ),
                const SizedBox(width: 8),
                ElevatedButton(
                  onPressed: () => notifier.search(_searchController.text),
                  child: const Text('Search'),
                ),
              ],
            ),
          ),
          if (state.errorMessage != null)
            _Banner(key: const Key('tenant-error'), message: state.errorMessage!, color: AppTheme.danger),
          if (state.notice != null)
            _Banner(key: const Key('tenant-notice'), message: state.notice!, color: AppTheme.secondary),
          Expanded(child: _buildList(state)),
          _buildPager(state, notifier),
        ],
      ),
    );
  }

  Widget _buildList(PlatformTenantsState state) {
    if (state.tenants.isEmpty) {
      if (state.isLoading) return const Center(child: CircularProgressIndicator());
      if (state.errorMessage != null) return const SizedBox.shrink();
      return const Center(child: Text('No tenants match.'));
    }
    return ListView.separated(
      itemCount: state.tenants.length,
      separatorBuilder: (context, index) => const Divider(height: 1),
      itemBuilder: (context, index) {
        final tenant = state.tenants[index];
        return _TenantTile(
          tenant: tenant,
          busy: state.busyTenantId == tenant.id,
          onSuspend: () => _confirmSuspend(tenant),
          onReactivate: () => ref.read(platformTenantsProvider.notifier).reactivate(tenant),
        );
      },
    );
  }

  Widget _buildPager(PlatformTenantsState state, PlatformTenantsNotifier notifier) {
    if (state.total == 0) return const SizedBox.shrink();
    final first = state.offset + 1;
    final last = math.min(state.offset + platformTenantsPageSize, state.total);
    final hasNext = state.offset + platformTenantsPageSize < state.total;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Row(
        children: [
          Text('$first–$last of ${state.total}'),
          const Spacer(),
          TextButton(
            onPressed: state.offset > 0 ? () => notifier.previousPage() : null,
            child: const Text('Previous'),
          ),
          TextButton(
            onPressed: hasNext ? () => notifier.nextPage() : null,
            child: const Text('Next'),
          ),
        ],
      ),
    );
  }

  Future<void> _confirmSuspend(PlatformTenant tenant) async {
    final reason = await showDialog<String>(
      context: context,
      builder: (_) => const _SuspendDialog(),
    );
    if (reason == null) return;
    await ref.read(platformTenantsProvider.notifier).suspend(tenant, reason);
  }
}

/// Asks for the suspension reason. The reason is required; the dialog returns it trimmed, or null on cancel.
class _SuspendDialog extends StatefulWidget {
  const _SuspendDialog();

  @override
  State<_SuspendDialog> createState() => _SuspendDialogState();
}

class _SuspendDialogState extends State<_SuspendDialog> {
  /// Same minimum the server enforces on the suspension reason.
  static const _minReasonLength = 3;

  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final trimmed = _reason.text.trim();
    return AlertDialog(
      title: const Text('Suspend tenant'),
      content: TextField(
        key: const Key('suspend-reason'),
        controller: _reason,
        autofocus: true,
        maxLength: 500,
        decoration: const InputDecoration(
          labelText: 'Reason (shown in the audit trail)',
          helperText: 'At least 3 characters',
        ),
        onChanged: (_) => setState(() {}),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Cancel'),
        ),
        ElevatedButton(
          onPressed: trimmed.length < _minReasonLength ? null : () => Navigator.of(context).pop(trimmed),
          child: const Text('Suspend tenant'),
        ),
      ],
    );
  }
}

class _TenantTile extends StatelessWidget {
  const _TenantTile({
    required this.tenant,
    required this.busy,
    required this.onSuspend,
    required this.onReactivate,
  });

  final PlatformTenant tenant;
  final bool busy;
  final VoidCallback onSuspend;
  final VoidCallback onReactivate;

  @override
  Widget build(BuildContext context) {
    final reason = tenant.suspensionReason;
    return ListTile(
      key: Key('tenant-${tenant.id}'),
      title: Text(tenant.name),
      subtitle: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(tenant.slug),
          Text(tenant.email),
          Text('Plan: ${tenant.plan}'),
          Text(
            tenant.isActive ? 'Active' : 'Suspended',
            style: TextStyle(color: tenant.isActive ? AppTheme.secondary : AppTheme.danger),
          ),
          if (!tenant.isActive && reason != null && reason.isNotEmpty) Text('Reason: $reason'),
        ],
      ),
      trailing: tenant.isActive
          ? OutlinedButton(
              onPressed: busy ? null : onSuspend,
              child: const Text('Suspend'),
            )
          : ElevatedButton(
              onPressed: busy ? null : onReactivate,
              child: const Text('Reactivate'),
            ),
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner({super.key, required this.message, required this.color});

  final String message;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
      child: Text(message, style: TextStyle(color: color)),
    );
  }
}

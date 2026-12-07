import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/dashboard/data/dashboard_repository.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';

final dashboardRepositoryProvider = Provider<DashboardRepository>((ref) {
  return DashboardRepository(api: ref.watch(apiClientProvider), reader: ref.watch(cachedReaderProvider));
});

final analyticsOverviewProvider = FutureProvider.autoDispose<CachedResult<AnalyticsOverview>>((ref) {
  return ref.watch(dashboardRepositoryProvider).overview();
});

class DashboardScreen extends ConsumerWidget {
  const DashboardScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final overview = ref.watch(analyticsOverviewProvider);
    final user = ref.watch(currentUserProvider).valueOrNull?.data;
    final unread = ref.watch(unreadNotificationCountProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Dashboard'),
        actions: [
          IconButton(
            key: const Key('open-automations'),
            tooltip: 'Automations',
            icon: const Icon(Icons.bolt),
            onPressed: () => context.go('/automations'),
          ),
          PopupMenuButton<String>(
            key: const Key('dashboard-more-menu'),
            tooltip: 'More',
            onSelected: (route) => context.go(route),
            itemBuilder: (context) => const [
              PopupMenuItem(value: '/contacts', child: Text('Contacts')),
              PopupMenuItem(value: '/appointments', child: Text('Calendar')),
            ],
          ),
          IconButton(
            key: const Key('open-notifications'),
            tooltip: 'Notifications',
            icon: Badge(
              isLabelVisible: unread > 0,
              label: Text('$unread'),
              child: const Icon(Icons.notifications_outlined),
            ),
            onPressed: () => context.push('/settings/notifications'),
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: 0,
        onDestinationSelected: (index) {
          switch (index) {
            case 1:
              context.push('/calls');
            case 2:
              context.push('/inbox');
            case 3:
              context.push('/leads');
            case 4:
              context.push('/settings');
          }
        },
        destinations: const [
          NavigationDestination(icon: Icon(Icons.home), label: 'Home'),
          NavigationDestination(icon: Icon(Icons.phone), label: 'Calls'),
          NavigationDestination(icon: Icon(Icons.inbox), label: 'Inbox'),
          NavigationDestination(icon: Icon(Icons.trending_up), label: 'Leads'),
          NavigationDestination(icon: Icon(Icons.settings), label: 'Settings'),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async => ref.invalidate(analyticsOverviewProvider),
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            OutlinedButton.icon(
              key: const Key('open-copilot'),
              onPressed: () => context.go('/copilot'),
              icon: const Icon(Icons.auto_awesome),
              label: const Text('Open AI copilot'),
            ),
            const SizedBox(height: 20),
            Text(
              user == null ? 'Welcome back!' : 'Welcome back, ${user.displayName}',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 16),
            overview.when(
              loading: () => const Padding(padding: EdgeInsets.all(24), child: LinearProgressIndicator()),
              error: (error, _) => Column(
                children: [
                  Text(ApiFailure.from(error).message, key: const Key('dashboard-error')),
                  const SizedBox(height: 8),
                  OutlinedButton(
                    onPressed: () => ref.invalidate(analyticsOverviewProvider),
                    child: const Text('Try again'),
                  ),
                ],
              ),
              data: (result) => _KpiSection(result: result),
            ),
            const SizedBox(height: 24),
            Text('Workspace', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            const _QuickLink(icon: Icons.view_kanban, label: 'Deals', route: '/deals'),
            const _QuickLink(icon: Icons.people, label: 'Contacts', route: '/contacts'),
            const _QuickLink(icon: Icons.calendar_today, label: 'Appointments', route: '/appointments'),
          ],
        ),
      ),
    );
  }
}

class _KpiSection extends StatelessWidget {
  const _KpiSection({required this.result});

  final CachedResult<AnalyticsOverview> result;

  @override
  Widget build(BuildContext context) {
    final figures = result.data;
    return Column(
      children: [
        if (result.fromCache && result.savedAt != null) OfflineBanner(savedAt: result.savedAt!),
        _KpiCard(
          label: 'Total calls (${figures.periodDays}d)',
          value: '${figures.totalCalls}',
          detail: '${figures.answeredCalls} answered · ${figures.missedCalls} missed',
          valueKey: const Key('kpi-total-calls'),
        ),
        const SizedBox(height: 12),
        _KpiCard(
          label: 'Answer rate',
          value: '${figures.answerRate.toStringAsFixed(0)}%',
          detail: 'Answered by the AI receptionist',
          valueKey: const Key('kpi-answer-rate'),
        ),
        const SizedBox(height: 12),
        _KpiCard(
          label: 'Appointments',
          value: '${figures.appointmentsBooked}',
          detail: 'Booked',
          valueKey: const Key('kpi-appointments'),
        ),
        const SizedBox(height: 12),
        _KpiCard(
          label: 'Qualified leads',
          value: '${figures.qualifiedLeads}',
          detail: '${figures.conversionRate.toStringAsFixed(0)}% conversion',
          valueKey: const Key('kpi-qualified-leads'),
        ),
      ],
    );
  }
}

class _KpiCard extends StatelessWidget {
  const _KpiCard({required this.label, required this.value, required this.detail, required this.valueKey});

  final String label;
  final String value;
  final String detail;
  final Key valueKey;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label, style: theme.textTheme.bodySmall?.copyWith(color: Colors.grey)),
                const SizedBox(height: 8),
                Text(
                  value,
                  key: valueKey,
                  style: theme.textTheme.headlineSmall?.copyWith(
                    color: theme.primaryColor,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ],
            ),
            Flexible(
              child: Text(detail, textAlign: TextAlign.end, style: theme.textTheme.bodySmall?.copyWith(color: Colors.grey)),
            ),
          ],
        ),
      ),
    );
  }
}

class _QuickLink extends StatelessWidget {
  const _QuickLink({required this.icon, required this.label, required this.route});

  final IconData icon;
  final String label;
  final String route;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      leading: Icon(icon),
      title: Text(label),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => context.push(route),
    );
  }
}

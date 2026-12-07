import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_models.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_repository.dart';
import 'package:voicedesk_mobile/features/billing/presentation/providers/billing_providers.dart';

/// Read-only view of the workspace's plan, renewal and usage. Plan changes happen on the web billing page.
class BillingSummaryScreen extends ConsumerWidget {
  const BillingSummaryScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(billingSummaryProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Billing')),
      body: summary.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (error, _) => _LoadError(
          message: error is BillingException ? error.message : 'Billing could not be loaded.',
          onRetry: () => ref.invalidate(billingSummaryProvider),
        ),
        data: (data) => _SummaryView(summary: data),
      ),
    );
  }
}

class _LoadError extends StatelessWidget {
  const _LoadError({required this.message, required this.onRetry});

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

class _SummaryView extends StatelessWidget {
  const _SummaryView({required this.summary});

  final BillingSummary summary;

  @override
  Widget build(BuildContext context) {
    final subscription = summary.subscription;
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text('Current plan', style: TextStyle(color: Colors.grey)),
                const SizedBox(height: 4),
                Text(
                  planName(subscription.plan),
                  style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold),
                ),
                if (subscription.isFree)
                  const Text('Free plan')
                else if (subscription.monthlyAmount != null)
                  Text('${_money(subscription.monthlyAmount!)} per month'),
                if (subscription.renewsAt != null) ...[
                  const SizedBox(height: 8),
                  Text(
                    '${subscription.cancelAtPeriodEnd ? 'Ends on' : 'Renews on'} '
                    '${DateFormat.yMMMd().format(subscription.renewsAt!)}',
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Usage this period',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 12),
                for (final meter in summary.usage.meters) _MeterRow(meter: meter),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        const Text(
          'To change plan, cancel or update payment details, use the billing page on the web dashboard.',
          style: TextStyle(color: Colors.grey),
        ),
      ],
    );
  }

  static String _money(double amount) => NumberFormat.currency(locale: 'en_US', symbol: r'$').format(amount);
}

class _MeterRow extends StatelessWidget {
  const _MeterRow({required this.meter});

  final UsageMeter meter;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(meter.label),
              Text(meter.summary),
            ],
          ),
          const SizedBox(height: 4),
          LinearProgressIndicator(
            value: meter.fraction,
            semanticsLabel: meter.label,
          ),
        ],
      ),
    );
  }
}

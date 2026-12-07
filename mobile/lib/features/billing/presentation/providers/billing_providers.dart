import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_models.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_repository.dart';

final billingRepositoryProvider = Provider<BillingRepository>((ref) => BillingRepository());

/// The current subscription and usage. Invalidate it to load again after a failure.
final billingSummaryProvider = FutureProvider.autoDispose<BillingSummary>((ref) {
  return ref.watch(billingRepositoryProvider).fetchSummary();
});

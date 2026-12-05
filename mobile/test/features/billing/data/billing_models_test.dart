import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_models.dart';

void main() {
  group('planName', () {
    test('names each known plan', () {
      expect(planName('starter'), 'Starter');
      expect(planName('professional'), 'Professional');
      expect(planName('business'), 'Business');
      expect(planName('enterprise'), 'Enterprise');
    });

    test('shows an unknown plan key as it is', () {
      expect(planName('legacy'), 'legacy');
    });
  });

  group('parseServerDate', () {
    test('returns null for a missing or empty value', () {
      expect(parseServerDate(null), isNull);
      expect(parseServerDate(''), isNull);
      expect(parseServerDate(42), isNull);
    });

    test('returns null for a value that is not a date', () {
      expect(parseServerDate('not a date'), isNull);
    });

    test('reads a timestamp without a zone as UTC before converting to local time', () {
      final parsed = parseServerDate('2026-12-31T12:00:00');
      expect(parsed, isNotNull);
      expect(parsed!.toUtc(), DateTime.utc(2026, 12, 31, 12));
    });

    test('honours a zone already on the timestamp', () {
      expect(parseServerDate('2026-12-31T12:00:00Z')!.toUtc(), DateTime.utc(2026, 12, 31, 12));
      expect(parseServerDate('2026-12-31T12:00:00+01:00')!.toUtc(), DateTime.utc(2026, 12, 31, 11));
      expect(parseServerDate('2026-12-31T12:00:00-0500')!.toUtc(), DateTime.utc(2026, 12, 31, 17));
    });
  });

  group('BillingSubscription.fromJson', () {
    test('reads a paid subscription with its renewal and price', () {
      final subscription = BillingSubscription.fromJson({
        'plan': 'professional',
        'status': 'active',
        'billing_cycle_end': '2026-12-31T12:00:00',
        'amount_monthly': 149,
        'cancel_at_period_end': false,
      });

      expect(subscription.plan, 'professional');
      expect(subscription.status, 'active');
      expect(subscription.monthlyAmount, 149.0);
      expect(subscription.cancelAtPeriodEnd, isFalse);
      expect(subscription.renewsAt, isNotNull);
      expect(subscription.isFree, isFalse);
    });

    test('treats a missing plan as the free starter plan', () {
      final subscription = BillingSubscription.fromJson({});

      expect(subscription.plan, 'starter');
      expect(subscription.status, '');
      expect(subscription.renewsAt, isNull);
      expect(subscription.cancelAtPeriodEnd, isFalse);
      expect(subscription.monthlyAmount, isNull);
      expect(subscription.isFree, isTrue);
    });
  });

  group('UsageMeter', () {
    test('fills by the share of the allowance used', () {
      const meter = UsageMeter(label: 'Seats', used: 2, limit: 10);

      expect(meter.fraction, closeTo(0.2, 1e-9));
      expect(meter.isUnlimited, isFalse);
      expect(meter.summary, '2 of 10');
    });

    test('caps the fill at full when usage is over the allowance', () {
      const meter = UsageMeter(label: 'Calls', used: 600, limit: 500);

      expect(meter.fraction, 1.0);
    });

    test('is empty with no cap and reads as unlimited', () {
      const meter = UsageMeter(label: 'Calls', used: 40);

      expect(meter.fraction, 0.0);
      expect(meter.isUnlimited, isTrue);
      expect(meter.summary, '40 · unlimited');
    });

    test('shows a zero allowance as full once anything is used, and empty when nothing is', () {
      expect(const UsageMeter(label: 'Texts', used: 2, limit: 0).fraction, 1.0);
      expect(const UsageMeter(label: 'Texts', used: 0, limit: 0).fraction, 0.0);
    });

    test('shows fractional amounts to one decimal place', () {
      const meter = UsageMeter(label: 'Call minutes', used: 12.5, limit: 12000);

      expect(meter.summary, '12.5 of 12000');
    });
  });

  group('BillingUsage.fromJson', () {
    test('reads every meter with its limit, and treats null limits as unlimited', () {
      final usage = BillingUsage.fromJson({
        'plan': 'enterprise',
        'period_end': '2026-12-31T12:00:00',
        'calls_this_month': 40,
        'calls_limit': null,
        'minutes_this_month': 12.5,
        'minutes_limit': 60000,
        'seats_used': 2,
        'seats_limit': null,
        'sms_sent': 3,
        'sms_limit': 2000,
        'storage_gb': 0.5,
        'storage_limit': 50,
      });

      expect(usage.plan, 'enterprise');
      expect(usage.periodEnd, isNotNull);
      expect(usage.meters.map((m) => m.label), ['Calls', 'Call minutes', 'Seats', 'Texts sent', 'Storage (GB)']);
      expect(usage.meters[0].isUnlimited, isTrue);
      expect(usage.meters[1].limit, 60000.0);
      expect(usage.meters[3].used, 3.0);
    });

    test('falls back to zero usage and the starter plan when fields are absent', () {
      final usage = BillingUsage.fromJson({});

      expect(usage.plan, 'starter');
      expect(usage.periodEnd, isNull);
      expect(usage.meters.every((m) => m.used == 0), isTrue);
      expect(usage.meters.every((m) => m.limit == null), isTrue);
    });
  });
}

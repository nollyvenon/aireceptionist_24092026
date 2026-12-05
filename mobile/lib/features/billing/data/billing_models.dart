/// Plan, renewal and usage data for the mobile billing summary.
///
/// Mirrors the JSON returned by `/v1/billing/subscription` and `/v1/billing/usage`.
library;

const Map<String, String> _planNames = {
  'starter': 'Starter',
  'professional': 'Professional',
  'business': 'Business',
  'enterprise': 'Enterprise',
};

const String _freePlan = 'starter';

/// The name a plan is shown under. A key the app does not know is shown as it is.
String planName(String key) => _planNames[key] ?? key;

/// Parses a server timestamp. Timestamps without a zone are UTC, so one is added before parsing.
DateTime? parseServerDate(Object? value) {
  if (value is! String || value.isEmpty) return null;
  final hasZone = RegExp(r'(?:[zZ]|[+-]\d{2}:?\d{2})$').hasMatch(value);
  final parsed = DateTime.tryParse(hasZone ? value : '${value}Z');
  return parsed?.toLocal();
}

double _number(Object? value) => (value as num?)?.toDouble() ?? 0;

double? _optionalNumber(Object? value) => (value as num?)?.toDouble();

class BillingSubscription {
  const BillingSubscription({
    required this.plan,
    required this.status,
    this.renewsAt,
    this.cancelAtPeriodEnd = false,
    this.monthlyAmount,
  });

  factory BillingSubscription.fromJson(Map<String, dynamic> json) {
    return BillingSubscription(
      plan: json['plan'] as String? ?? _freePlan,
      status: json['status'] as String? ?? '',
      renewsAt: parseServerDate(json['billing_cycle_end']),
      cancelAtPeriodEnd: json['cancel_at_period_end'] as bool? ?? false,
      monthlyAmount: _optionalNumber(json['amount_monthly']),
    );
  }

  final String plan;
  final String status;
  final DateTime? renewsAt;
  final bool cancelAtPeriodEnd;

  /// The monthly price in dollars, or null for the free plan and for subscriptions without a price.
  final double? monthlyAmount;

  bool get isFree => plan == _freePlan;
}

class UsageMeter {
  const UsageMeter({required this.label, required this.used, this.limit});

  final String label;
  final double used;

  /// The allowance for the period. Null when the plan has no cap.
  final double? limit;

  bool get isUnlimited => limit == null;

  /// The share of the allowance used, from 0 to 1. Zero when the plan has no cap.
  double get fraction {
    final cap = limit;
    if (cap == null) return 0;
    if (cap <= 0) return used > 0 ? 1 : 0;
    return (used / cap).clamp(0.0, 1.0);
  }

  /// The usage line shown beside the meter, for example "40 of 3000" or "40 · unlimited".
  String get summary => isUnlimited ? '${_format(used)} · unlimited' : '${_format(used)} of ${_format(limit!)}';
}

String _format(double value) => value == value.roundToDouble() ? value.toInt().toString() : value.toStringAsFixed(1);

class BillingUsage {
  const BillingUsage({required this.plan, required this.periodEnd, required this.meters});

  factory BillingUsage.fromJson(Map<String, dynamic> json) {
    return BillingUsage(
      plan: json['plan'] as String? ?? _freePlan,
      periodEnd: parseServerDate(json['period_end']),
      meters: [
        UsageMeter(
          label: 'Calls',
          used: _number(json['calls_this_month']),
          limit: _optionalNumber(json['calls_limit']),
        ),
        UsageMeter(
          label: 'Call minutes',
          used: _number(json['minutes_this_month']),
          limit: _optionalNumber(json['minutes_limit']),
        ),
        UsageMeter(
          label: 'Seats',
          used: _number(json['seats_used']),
          limit: _optionalNumber(json['seats_limit']),
        ),
        UsageMeter(
          label: 'Texts sent',
          used: _number(json['sms_sent']),
          limit: _optionalNumber(json['sms_limit']),
        ),
        UsageMeter(
          label: 'Storage (GB)',
          used: _number(json['storage_gb']),
          limit: _optionalNumber(json['storage_limit']),
        ),
      ],
    );
  }

  final String plan;
  final DateTime? periodEnd;
  final List<UsageMeter> meters;
}

class BillingSummary {
  const BillingSummary({required this.subscription, required this.usage});

  final BillingSubscription subscription;
  final BillingUsage usage;
}

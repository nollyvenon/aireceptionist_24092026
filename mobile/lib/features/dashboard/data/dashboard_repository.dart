import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

/// Headline figures for a period, as returned by `GET /v1/analytics/overview`.
class AnalyticsOverview {
  const AnalyticsOverview({
    required this.totalCalls,
    required this.answeredCalls,
    required this.missedCalls,
    required this.answerRate,
    required this.appointmentsBooked,
    required this.qualifiedLeads,
    required this.conversionRate,
    required this.periodDays,
  });

  final int totalCalls;
  final int answeredCalls;
  final int missedCalls;
  final double answerRate;
  final int appointmentsBooked;
  final int qualifiedLeads;
  final double conversionRate;
  final int periodDays;

  factory AnalyticsOverview.fromJson(Map<String, dynamic> json) {
    return AnalyticsOverview(
      totalCalls: readInt(json, 'total_calls'),
      answeredCalls: readInt(json, 'answered_calls'),
      missedCalls: readInt(json, 'missed_calls'),
      answerRate: readOptionalDecimal(json, 'answer_rate') ?? 0,
      appointmentsBooked: readInt(json, 'appointments_booked'),
      qualifiedLeads: readInt(json, 'qualified_leads'),
      conversionRate: readOptionalDecimal(json, 'conversion_rate') ?? 0,
      periodDays: readInt(json, 'period_days', fallback: 30),
    );
  }
}

class DashboardRepository {
  DashboardRepository({required ApiClient api, required CachedReader reader})
      : _api = api,
        _reader = reader;

  static const periodDays = 30;

  final ApiClient _api;
  final CachedReader _reader;

  Future<CachedResult<AnalyticsOverview>> overview() {
    const query = <String, dynamic>{'days': periodDays};
    return _reader.read(
      key: cacheKey('/v1/analytics/overview', query),
      fetch: () async => (await _api.get<Object?>('/v1/analytics/overview', queryParameters: query)).data,
      parse: (json) => AnalyticsOverview.fromJson(asJsonMap(json)),
    );
  }
}

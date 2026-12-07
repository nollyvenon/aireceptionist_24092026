import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/features/dashboard/data/dashboard_repository.dart';

import '../../../support/fakes.dart';

void main() {
  group('DashboardRepository', () {
    test('overview asks for the period and parses the decimal figures', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({
          'total_calls': 10,
          'answered_calls': 7,
          'missed_calls': 3,
          'answer_rate': '70.00',
          'appointments_booked': 2,
          'qualified_leads': 4,
          'conversion_rate': '20.00',
          'period_days': 30,
        }),
      );
      final repository = DashboardRepository(api: apiFor(adapter), reader: CachedReader(cache: MemoryReadCache()));

      final result = await repository.overview();

      expect(adapter.requests.single.path, '/v1/analytics/overview');
      expect(adapter.requests.single.queryParameters, {'days': 30});
      expect(result.data.totalCalls, 10);
      expect(result.data.answerRate, 70.0);
      expect(result.data.conversionRate, 20.0);
      expect(result.data.periodDays, 30);
    });

    test('overview treats missing rates as zero and a missing period as thirty days', () async {
      final adapter = FakeAdapter((_) => jsonReply({'total_calls': 0}));
      final repository = DashboardRepository(api: apiFor(adapter), reader: CachedReader(cache: MemoryReadCache()));

      final result = await repository.overview();

      expect(result.data.answerRate, 0);
      expect(result.data.conversionRate, 0);
      expect(result.data.periodDays, 30);
      expect(result.data.missedCalls, 0);
    });

    test('overview shows the saved copy offline', () async {
      var online = true;
      final cache = MemoryReadCache();
      final adapter = FakeAdapter(
        (options) => online ? jsonReply({'total_calls': 5}) : unreachable(options),
      );
      final repository = DashboardRepository(api: apiFor(adapter), reader: CachedReader(cache: cache));
      await repository.overview();
      online = false;

      final result = await repository.overview();

      expect(result.fromCache, isTrue);
      expect(result.data.totalCalls, 5);
    });
  });
}

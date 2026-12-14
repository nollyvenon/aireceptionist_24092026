import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/campaign_calendar_screen.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

import '../inbox/crm_test_support.dart';

const String _calendarKey = 'GET /v1/campaigns/calendar';

void main() {
  testWidgets(
      'calendar lists the campaigns scheduled in the default two-week range',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses[_calendarKey] = {
        'start': '2026-12-12',
        'end': '2026-12-25',
        'items': [
          {
            'id': 'c1',
            'name': 'Spring promo',
            'channel': 'sms',
            'status': 'scheduled',
            'when': '2026-12-15T09:00:00'
          },
        ],
      };

    await tester.pumpWidget(
        crmTestApp(http: http, home: const CampaignCalendarScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Spring promo'), findsOneWidget);
    expect(textContaining('SMS · scheduled'), findsOneWidget);
    final query = http.queryFor(_calendarKey)!;
    expect(query.keys, containsAll(['start', 'end']));
    expect(query['end'], isNot(query['start']));
  });

  testWidgets('empty state shows when nothing is scheduled', (tester) async {
    final http = FakeCrmHttp()
      ..responses[_calendarKey] = {
        'start': '2026-12-12',
        'end': '2026-12-25',
        'items': <Object>[]
      };

    await tester.pumpWidget(
        crmTestApp(http: http, home: const CampaignCalendarScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Nothing is scheduled in this range.'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses[_calendarKey] =
          const CrmException('The calendar is unavailable right now.');

    await tester.pumpWidget(
        crmTestApp(http: http, home: const CampaignCalendarScreen()));
    await tester.pumpAndSettle();

    expect(find.text('The calendar is unavailable right now.'), findsOneWidget);
  });
}

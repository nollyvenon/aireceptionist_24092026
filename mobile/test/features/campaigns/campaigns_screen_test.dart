import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/campaigns_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/new_campaign_screen.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _campaign({
  String id = 'camp-1',
  String name = 'Spring promo',
  String status = 'draft',
  Map<String, dynamic>? goal,
}) =>
    {
      'id': id,
      'name': name,
      'channel': 'sms',
      'subject': null,
      'body': 'Hi there',
      'segment': <String, dynamic>{},
      'status': status,
      'scheduled_at': null,
      'started_at': null,
      'completed_at': null,
      'recipients': {'sent': 0, 'skipped': 0, 'failed': 0, 'pending': 5},
      'created_at': '2026-12-01T10:00:00',
      'target_url': null,
      'tracked_url': null,
      'utm': <String, dynamic>{},
      'goal': goal,
    };

const Map<String, dynamic> _audience = {
  'matched': 5,
  'eligible': 3,
  'blocked': {'opted_out': 2},
};

void main() {
  testWidgets('list renders campaigns with their status and draft actions',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([_campaign()]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();

    expect(textContaining('Spring promo  ·  SMS  ·  draft'), findsOneWidget);
    expect(textContaining('Pending 5'), findsOneWidget);
    expect(find.text('Preview audience'), findsOneWidget);
    expect(find.text('Schedule'), findsOneWidget);
    expect(find.text('Cancel'), findsOneWidget);
  });

  testWidgets('empty state shows when there are no campaigns', (tester) async {
    final http = FakeCrmHttp()..responses['GET /v1/campaigns'] = pageOf([]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('No campaigns yet.'), findsOneWidget);
  });

  testWidgets('error state shows the server message', (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] =
          const CrmException('Campaigns are unavailable right now.');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Campaigns are unavailable right now.'), findsOneWidget);
  });

  testWidgets('previewing the audience shows how many contacts can be reached',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([_campaign()])
      ..responses['GET /v1/campaigns/camp-1/audience'] = _audience;

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Preview audience'));
    await tester.pumpAndSettle();

    expect(find.text('3 of 5 contacts can be reached.'), findsOneWidget);
    expect(find.text('2 skipped: opted_out'), findsOneWidget);
  });

  testWidgets('scheduling a draft posts to the schedule endpoint',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([_campaign()])
      ..responses['POST /v1/campaigns/camp-1/schedule'] =
          _campaign(status: 'scheduled');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Schedule'));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/campaigns/camp-1/schedule'),
        <String, dynamic>{});
    expect(find.text('Campaign scheduled.'), findsOneWidget);
  });

  testWidgets('a running campaign can be paused and shows its goal',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([
        _campaign(
          status: 'running',
          goal: {'type': 'reply', 'target': 10, 'achieved': 4, 'met': false},
        ),
      ])
      ..responses['POST /v1/campaigns/camp-1/pause'] =
          _campaign(status: 'paused');

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();

    expect(find.text('Goal: 4 of 10 replies'), findsOneWidget);
    await tester.tap(find.text('Pause'));
    await tester.pumpAndSettle();

    expect(http.wasCalled('POST /v1/campaigns/camp-1/pause'), isTrue);
    expect(find.text('Campaign paused.'), findsOneWidget);
  });

  testWidgets(
      'viewers see campaigns without lifecycle actions or the new campaign button',
      (tester) async {
    final http = FakeCrmHttp(role: 'viewer')
      ..responses['GET /v1/campaigns'] = pageOf([_campaign()]);

    await tester
        .pumpWidget(crmTestApp(http: http, home: const CampaignsScreen()));
    await tester.pumpAndSettle();

    expect(textContaining('Spring promo'), findsOneWidget);
    expect(find.text('New campaign'), findsNothing);
    expect(find.text('Schedule'), findsNothing);
  });

  testWidgets('a new campaign is saved as a draft with its name and message',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([])
      ..responses['POST /v1/campaigns'] = _campaign(name: 'Spring promo');

    await tester.pumpWidget(
      crmTestApp(
        http: http,
        home: const CampaignsScreen(),
        routes: [
          GoRoute(
              path: '/campaigns/new',
              builder: (context, state) => const NewCampaignScreen())
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('New campaign'));
    await tester.pumpAndSettle();

    await tester.enterText(
        find.byKey(const Key('campaign-name')), 'Spring promo');
    await tester.enterText(find.byKey(const Key('campaign-body')), 'Hi there');
    await tester.tap(find.byKey(const Key('save-campaign')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/campaigns'), {
      'name': 'Spring promo',
      'channel': 'sms',
      'body': 'Hi there',
      'segment': <String, dynamic>{},
    });
    expect(find.text('Save draft'), findsNothing);
  });

  testWidgets('a goal needs a target before the campaign is saved',
      (tester) async {
    // A tall viewport keeps the whole form on screen, so every control can be tapped.
    tester.view.physicalSize = const Size(800, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([])
      ..responses['POST /v1/campaigns'] = _campaign();

    await tester.pumpWidget(
      crmTestApp(
        http: http,
        home: const CampaignsScreen(),
        routes: [
          GoRoute(
              path: '/campaigns/new',
              builder: (context, state) => const NewCampaignScreen())
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('New campaign'));
    await tester.pumpAndSettle();

    await tester.enterText(
        find.byKey(const Key('campaign-name')), 'Spring promo');
    await tester.enterText(find.byKey(const Key('campaign-body')), 'Hi there');
    await tester.tap(find.text('Tracking (optional)'));
    await tester.pumpAndSettle();
    // The pushed form's list is the last ListView in tree order. Drag it until the goal chips are built.
    await tester.tap(find.byKey(const Key('goal-reply')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('save-campaign')));
    await tester.pumpAndSettle();

    expect(find.text('Enter a goal target of 1 or more.'), findsOneWidget);
    expect(http.wasCalled('POST /v1/campaigns'), isFalse);
  });

  testWidgets('an AI draft fills the message and shows the review note',
      (tester) async {
    final http = FakeCrmHttp()
      ..responses['GET /v1/campaigns'] = pageOf([])
      ..responses['POST /v1/campaigns/drafts'] = {
        'subject': '',
        'body': 'Book your spring check-up today.',
        'ai_generated': true,
        'note':
            'Written by AI. Review and edit it before you send it. Nothing is sent from this draft.',
      };

    await tester.pumpWidget(
      crmTestApp(
        http: http,
        home: const CampaignsScreen(),
        routes: [
          GoRoute(
              path: '/campaigns/new',
              builder: (context, state) => const NewCampaignScreen())
        ],
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('New campaign'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Writing help'));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.widgetWithText(TextField, 'AI brief (optional)'),
        'Spring check-up offer');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('draft-with-ai')));
    await tester.pumpAndSettle();

    expect(http.bodyFor('POST /v1/campaigns/drafts'),
        {'brief': 'Spring check-up offer', 'channel': 'sms'});
    expect(
        find.text(
            'Written by AI. Review and edit it before you send it. Nothing is sent from this draft.'),
        findsOneWidget);
    final bodyField = tester.widget<TextField>(
      find.descendant(
          of: find.byKey(const Key('campaign-body')),
          matching: find.byType(TextField)),
    );
    expect(bodyField.controller?.text, 'Book your spring check-up today.');
  });
}

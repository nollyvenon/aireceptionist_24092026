import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/campaigns/data/templates_repository.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/message_templates_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/new_campaign_screen.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

import '../inbox/crm_test_support.dart';

Map<String, dynamic> _template({
  String id = 'tpl-1',
  String name = 'Welcome text',
  String channel = 'sms',
  String? subject,
  String body = 'Hi, thanks for calling.',
}) =>
    {
      'id': id,
      'name': name,
      'channel': channel,
      'subject': subject,
      'body': body,
      'created_at': '2026-12-01T10:00:00',
      'updated_at': '2026-12-01T10:00:00',
    };

void main() {
  group('TemplateDraft', () {
    test('sends only the subject the author filled in', () {
      expect(
        const TemplateDraft(name: 'A', channel: 'sms', body: 'Hi').toJson(),
        {'name': 'A', 'channel': 'sms', 'body': 'Hi'},
      );
      expect(
        const TemplateDraft(name: 'A', channel: 'email', body: 'Hi', subject: '')
            .toJson(),
        {'name': 'A', 'channel': 'email', 'body': 'Hi'},
      );
      expect(
        const TemplateDraft(
                name: 'A', channel: 'email', body: 'Hi', subject: 'Welcome')
            .toJson(),
        {'name': 'A', 'channel': 'email', 'body': 'Hi', 'subject': 'Welcome'},
      );
    });

    test('MessageTemplate reads its fields and tolerates missing text', () {
      final parsed = MessageTemplate.fromJson({'id': 'x', 'name': null, 'channel': null, 'body': null});
      expect(parsed.name, '');
      expect(parsed.channel, 'sms');
      expect(parsed.body, '');
      expect(parsed.subject, isNull);
    });
  });

  group('message templates screen', () {
    testWidgets('lists templates with their channel', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] =
            pageOf([_template(channel: 'email', subject: 'Hello', body: 'Body text')]);

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('template-tpl-1')), findsOneWidget);
      expect(find.text('Welcome text'), findsOneWidget);
      expect(textContaining('Email · Body text'), findsOneWidget);
      expect(http.queryFor('GET /v1/message-templates'), {'page_size': 100});
    });

    testWidgets('shows an empty state when there are no templates', (tester) async {
      final http = FakeCrmHttp()..responses['GET /v1/message-templates'] = pageOf([]);

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();

      expect(find.text('No message templates yet'), findsOneWidget);
    });

    testWidgets('shows the server message when the list cannot load', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = const CrmException('Templates are offline');

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();

      expect(find.text('Templates are offline'), findsOneWidget);
    });

    testWidgets('a member creates a template and the list refreshes', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = pageOf([])
        ..responses['POST /v1/message-templates'] = _template(name: 'Reminder');

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('template-name')), '  Reminder  ');
      await tester.enterText(find.byKey(const Key('template-body')), 'See you tomorrow');
      await tester.tap(find.byKey(const Key('save-template')));
      await tester.pumpAndSettle();

      expect(http.bodyFor('POST /v1/message-templates'),
          {'name': 'Reminder', 'channel': 'sms', 'body': 'See you tomorrow'});
      expect(find.text('Saved template Reminder.'), findsOneWidget);
    });

    testWidgets('a name or message is required before saving', (tester) async {
      final http = FakeCrmHttp()..responses['GET /v1/message-templates'] = pageOf([]);

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('save-template')));
      await tester.pumpAndSettle();

      expect(find.text('Enter a template name.'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('template-name')), 'Only a name');
      await tester.tap(find.byKey(const Key('save-template')));
      await tester.pumpAndSettle();

      expect(find.text('Enter the message text.'), findsOneWidget);
      expect(http.wasCalled('POST /v1/message-templates'), isFalse);
    });

    testWidgets('a refused save is shown and the form keeps its text', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = pageOf([])
        ..responses['POST /v1/message-templates'] =
            const CrmException('A template with this name already exists.');

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const Key('template-name')), 'Dup');
      await tester.enterText(find.byKey(const Key('template-body')), 'Hello');
      await tester.tap(find.byKey(const Key('save-template')));
      await tester.pumpAndSettle();

      expect(find.text('A template with this name already exists.'), findsOneWidget);
      expect(find.text('Dup'), findsOneWidget);
    });

    testWidgets('an owner deletes a template after confirming', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = pageOf([_template()])
        ..responses['DELETE /v1/message-templates/tpl-1'] = null;

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-template-tpl-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-delete')));
      await tester.pumpAndSettle();

      expect(http.wasCalled('DELETE /v1/message-templates/tpl-1'), isTrue);
      expect(find.text('Deleted Welcome text.'), findsOneWidget);
    });

    testWidgets('a receptionist can create templates but not delete them', (tester) async {
      final http = FakeCrmHttp(role: 'receptionist')
        ..responses['GET /v1/message-templates'] = pageOf([_template()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('save-template')), findsOneWidget);
      expect(find.byKey(const Key('delete-template-tpl-1')), findsNothing);
    });

    testWidgets('a viewer sees templates without the form or delete controls', (tester) async {
      final http = FakeCrmHttp(role: 'viewer')
        ..responses['GET /v1/message-templates'] = pageOf([_template()]);

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('save-template')), findsNothing);
      expect(find.byKey(const Key('delete-template-tpl-1')), findsNothing);
      expect(find.text('Welcome text'), findsOneWidget);
    });

    testWidgets('a failed delete is shown and the template stays', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = pageOf([_template()])
        ..responses['DELETE /v1/message-templates/tpl-1'] =
            const CrmException('Only managers can delete templates.');

      await tester.pumpWidget(crmTestApp(http: http, home: const MessageTemplatesScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('delete-template-tpl-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-delete')));
      await tester.pumpAndSettle();

      expect(find.text('Only managers can delete templates.'), findsOneWidget);
      expect(find.text('Welcome text'), findsOneWidget);
    });
  });

  group('campaign template picker', () {
    testWidgets('choosing a template fills the channel and message', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = pageOf([
          _template(id: 'tpl-mail', name: 'Newsletter', channel: 'email', subject: 'News', body: 'Our news'),
        ]);

      await tester.pumpWidget(crmTestApp(http: http, home: const NewCampaignScreen()));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('campaign-template')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Newsletter').last);
      await tester.pumpAndSettle();

      expect(tester.widget<TextFormField>(find.byKey(const Key('campaign-body'))).controller!.text, 'Our news');
      expect(find.text('Started from the template "Newsletter".'), findsOneWidget);
    });

    testWidgets('the picker is hidden when there are no templates', (tester) async {
      final http = FakeCrmHttp()..responses['GET /v1/message-templates'] = pageOf([]);

      await tester.pumpWidget(crmTestApp(http: http, home: const NewCampaignScreen()));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('campaign-template')), findsNothing);
    });

    testWidgets('a template load failure is reported on the form', (tester) async {
      final http = FakeCrmHttp()
        ..responses['GET /v1/message-templates'] = const CrmException('Templates are offline');

      await tester.pumpWidget(crmTestApp(http: http, home: const NewCampaignScreen()));
      await tester.pumpAndSettle();

      expect(find.text('Templates could not be loaded: Templates are offline'), findsOneWidget);
    });
  });
}

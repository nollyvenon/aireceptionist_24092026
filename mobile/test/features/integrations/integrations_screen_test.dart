import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/integrations/data/integrations_repository.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/providers/integrations_provider.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/screens/integrations_screen.dart';

IntegrationStatus _status({
  String provider = 'slack',
  String label = 'Slack',
  String description = 'Post booking alerts to a channel.',
  IntegrationKind kind = IntegrationKind.notification,
  bool available = true,
  IntegrationState state = IntegrationState.notConnected,
  String? externalAccount,
  DateTime? lastSyncedAt,
  String? lastError,
  int? linkedRecords,
}) {
  return IntegrationStatus(
    provider: provider,
    label: label,
    description: description,
    kind: kind,
    available: available,
    state: state,
    externalAccount: externalAccount,
    lastSyncedAt: lastSyncedAt,
    lastError: lastError,
    linkedRecords: linkedRecords,
  );
}

Widget _app(List<Override> overrides) {
  return ProviderScope(
    overrides: overrides,
    child: const MaterialApp(home: IntegrationsScreen()),
  );
}

void main() {
  testWidgets('groups integrations by kind and shows each connection state', (tester) async {
    final items = [
      _status(
        provider: 'google_calendar',
        label: 'Google Calendar',
        description: 'Book appointments on Google Calendar.',
        kind: IntegrationKind.calendar,
        state: IntegrationState.connected,
        externalAccount: 'owner@example.test',
        lastSyncedAt: DateTime(2026, 12, 1, 10, 5),
      ),
      _status(
        provider: 'hubspot',
        label: 'HubSpot',
        description: 'Sync contacts with HubSpot.',
        kind: IntegrationKind.crm,
        state: IntegrationState.connected,
        linkedRecords: 2,
      ),
      _status(
        provider: 'teams',
        label: 'Microsoft Teams',
        description: 'Post to a Teams channel.',
        state: IntegrationState.needsReauth,
        lastError: 'invalid_grant',
      ),
      _status(
        provider: 'slack',
        label: 'Slack',
        description: 'Post booking alerts to a channel.',
        available: false,
      ),
    ];

    await tester.pumpWidget(_app([integrationsProvider.overrideWith((ref) async => items)]));
    await tester.pumpAndSettle();

    expect(find.text('Calendars'), findsOneWidget);
    expect(find.text('Notifications'), findsOneWidget);
    expect(find.text('CRM contacts'), findsOneWidget);
    expect(find.text('Google Calendar'), findsOneWidget);
    expect(find.text('Account: owner@example.test'), findsOneWidget);
    expect(find.text('Last synced 2026-12-01 10:05'), findsOneWidget);
    expect(find.text('2 linked contacts'), findsOneWidget);
    expect(find.text('Connected'), findsNWidgets(2));
    expect(find.text('Needs reconnecting'), findsOneWidget);
    expect(find.text('Last error: invalid_grant'), findsOneWidget);
    expect(find.text('Not connected'), findsOneWidget);
    expect(find.text('This server has no Slack app yet.'), findsOneWidget);
    expect(find.textContaining('refused the saved authorization'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Connections are set up on the web dashboard.'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Connections are set up on the web dashboard.'), findsOneWidget);
  });

  testWidgets('shows a progress indicator while the list loads', (tester) async {
    final pending = Completer<List<IntegrationStatus>>();

    await tester.pumpWidget(_app([integrationsProvider.overrideWith((ref) => pending.future)]));
    await tester.pump();

    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(find.text('Integrations'), findsOneWidget);
  });

  testWidgets('shows the reason a load failed and reloads when asked to try again', (tester) async {
    var loads = 0;
    final overrides = [
      integrationsProvider.overrideWith((ref) {
        loads += 1;
        if (loads == 1) {
          return Future.error(const IntegrationsException('Integrations are not turned on for this workspace.'));
        }
        return Future.value([_status(provider: 'slack', label: 'Slack')]);
      }),
    ];

    await tester.pumpWidget(_app(overrides));
    await tester.pumpAndSettle();

    expect(find.text('Integrations are not turned on for this workspace.'), findsOneWidget);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(loads, 2);
    expect(find.text('Slack'), findsOneWidget);
    expect(find.text('Try again'), findsNothing);
  });

  testWidgets('uses a general message for a failure the app did not expect', (tester) async {
    await tester.pumpWidget(
      _app([integrationsProvider.overrideWith((ref) => Future.error(StateError('boom')))]),
    );
    await tester.pumpAndSettle();

    expect(find.text('Could not load integrations.'), findsOneWidget);
  });

  testWidgets('says when the workspace has no integrations yet', (tester) async {
    await tester.pumpWidget(_app([integrationsProvider.overrideWith((ref) async => <IntegrationStatus>[])]));
    await tester.pumpAndSettle();

    expect(find.text('No integrations are available yet.'), findsOneWidget);
    expect(find.text('Try again'), findsNothing);
  });

  testWidgets('leaves out the optional lines for an integration that has none', (tester) async {
    await tester.pumpWidget(
      _app([
        integrationsProvider.overrideWith(
          (ref) async => [_status(provider: 'slack', label: 'Slack', state: IntegrationState.connected)],
        ),
      ]),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Account:'), findsNothing);
    expect(find.textContaining('Last synced'), findsNothing);
    expect(find.textContaining('linked contacts'), findsNothing);
    expect(find.textContaining('Last error:'), findsNothing);
  });
}

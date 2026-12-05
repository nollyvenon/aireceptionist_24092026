import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';

Map<String, dynamic> _hubspot({Map<String, dynamic> overrides = const {}}) {
  return {
    'provider': 'hubspot',
    'label': 'HubSpot',
    'description': 'Sync contacts with HubSpot.',
    'kind': 'crm',
    'auth': 'oauth',
    'available': true,
    'status': 'connected',
    'external_account': 'HubSpot portal 4417',
    'connected_at': '2026-12-01T10:00:00',
    'last_synced_at': '2026-12-01T10:05:00',
    'last_error': null,
    'events': <String>[],
    'linked_records': 2,
    ...overrides,
  };
}

void main() {
  group('IntegrationStatus.fromJson', () {
    test('reads every field of a connected CRM', () {
      final status = IntegrationStatus.fromJson(_hubspot());

      expect(status.provider, 'hubspot');
      expect(status.label, 'HubSpot');
      expect(status.description, 'Sync contacts with HubSpot.');
      expect(status.kind, IntegrationKind.crm);
      expect(status.available, isTrue);
      expect(status.state, IntegrationState.connected);
      expect(status.externalAccount, 'HubSpot portal 4417');
      expect(status.lastSyncedAt, DateTime.parse('2026-12-01T10:05:00'));
      expect(status.lastError, isNull);
      expect(status.linkedRecords, 2);
    });

    test('treats the optional fields as absent when the server sends null', () {
      final status = IntegrationStatus.fromJson(
        _hubspot(overrides: {
          'status': 'not_connected',
          'external_account': null,
          'last_synced_at': null,
          'linked_records': null,
        }),
      );

      expect(status.state, IntegrationState.notConnected);
      expect(status.externalAccount, isNull);
      expect(status.lastSyncedAt, isNull);
      expect(status.linkedRecords, isNull);
    });

    test('reads a reconnect state and the last error', () {
      final status = IntegrationStatus.fromJson(
        _hubspot(overrides: {'status': 'needs_reauth', 'last_error': 'invalid_grant'}),
      );

      expect(status.state, IntegrationState.needsReauth);
      expect(status.lastError, 'invalid_grant');
    });

    test('rejects an unknown kind instead of showing it under a guessed section', () {
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'kind': 'payments'})),
        throwsFormatException,
      );
    });

    test('rejects an unknown state instead of showing a guessed label', () {
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'status': 'paused'})),
        throwsFormatException,
      );
    });

    test('rejects a missing or empty required string', () {
      final missing = _hubspot()..remove('label');
      final empty = _hubspot(overrides: {'provider': ''});

      expect(() => IntegrationStatus.fromJson(missing), throwsFormatException);
      expect(() => IntegrationStatus.fromJson(empty), throwsFormatException);
    });

    test('rejects a required boolean that is not a boolean', () {
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'available': 'yes'})),
        throwsFormatException,
      );
    });

    test('rejects an optional field of the wrong type', () {
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'linked_records': '2'})),
        throwsFormatException,
      );
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'external_account': 42})),
        throwsFormatException,
      );
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'last_error': 7})),
        throwsFormatException,
      );
    });

    test('rejects a timestamp that is not a date', () {
      expect(
        () => IntegrationStatus.fromJson(_hubspot(overrides: {'last_synced_at': 'yesterday'})),
        throwsFormatException,
      );
    });
  });

  group('wire values and labels', () {
    test('kinds map from the API names and carry their section titles', () {
      expect(IntegrationKind.fromWire('calendar'), IntegrationKind.calendar);
      expect(IntegrationKind.fromWire('notification'), IntegrationKind.notification);
      expect(IntegrationKind.calendar.sectionTitle, 'Calendars');
      expect(IntegrationKind.notification.sectionTitle, 'Notifications');
      expect(IntegrationKind.crm.sectionTitle, 'CRM contacts');
    });

    test('states map from the API names and carry the web wording', () {
      expect(IntegrationState.fromWire('not_connected'), IntegrationState.notConnected);
      expect(IntegrationState.fromWire('connected'), IntegrationState.connected);
      expect(IntegrationState.fromWire('needs_reauth'), IntegrationState.needsReauth);
      expect(IntegrationState.notConnected.label, 'Not connected');
      expect(IntegrationState.connected.label, 'Connected');
      expect(IntegrationState.needsReauth.label, 'Needs reconnecting');
    });
  });
}

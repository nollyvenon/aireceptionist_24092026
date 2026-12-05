/// The kind of system an integration connects to. Wire values match the API's `kind` field.
enum IntegrationKind {
  calendar('Calendars'),
  notification('Notifications'),
  crm('CRM contacts');

  const IntegrationKind(this.sectionTitle);

  final String sectionTitle;

  static IntegrationKind fromWire(String value) {
    for (final kind in values) {
      if (kind.name == value) {
        return kind;
      }
    }
    throw FormatException('Unknown integration kind: $value');
  }
}

/// Connection state. Wire values match the API's `status` field and the web settings page wording.
enum IntegrationState {
  notConnected('not_connected', 'Not connected'),
  connected('connected', 'Connected'),
  needsReauth('needs_reauth', 'Needs reconnecting');

  const IntegrationState(this.wire, this.label);

  final String wire;
  final String label;

  static IntegrationState fromWire(String value) {
    for (final state in values) {
      if (state.wire == value) {
        return state;
      }
    }
    throw FormatException('Unknown integration state: $value');
  }
}

/// One integration as the server reports it. Read-only on mobile; connections are managed on the web.
class IntegrationStatus {
  const IntegrationStatus({
    required this.provider,
    required this.label,
    required this.description,
    required this.kind,
    required this.available,
    required this.state,
    this.externalAccount,
    this.lastSyncedAt,
    this.lastError,
    this.linkedRecords,
  });

  /// Parses one entry of the `items` list. Throws [FormatException] for any value the app cannot show
  /// truthfully, so a malformed response is reported rather than displayed as a guess.
  factory IntegrationStatus.fromJson(Map<String, dynamic> json) {
    return IntegrationStatus(
      provider: _requiredString(json, 'provider'),
      label: _requiredString(json, 'label'),
      description: _requiredString(json, 'description'),
      kind: IntegrationKind.fromWire(_requiredString(json, 'kind')),
      available: _requiredBool(json, 'available'),
      state: IntegrationState.fromWire(_requiredString(json, 'status')),
      externalAccount: _optionalString(json, 'external_account'),
      lastSyncedAt: _optionalDateTime(json, 'last_synced_at'),
      lastError: _optionalString(json, 'last_error'),
      linkedRecords: _optionalInt(json, 'linked_records'),
    );
  }

  final String provider;
  final String label;
  final String description;
  final IntegrationKind kind;
  final bool available;
  final IntegrationState state;
  final String? externalAccount;
  final DateTime? lastSyncedAt;
  final String? lastError;
  final int? linkedRecords;
}

String _requiredString(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! String || value.isEmpty) {
    throw FormatException('Missing or empty "$key"');
  }
  return value;
}

bool _requiredBool(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is! bool) {
    throw FormatException('"$key" must be a boolean');
  }
  return value;
}

String? _optionalString(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value == null) {
    return null;
  }
  if (value is! String) {
    throw FormatException('"$key" must be a string');
  }
  return value;
}

int? _optionalInt(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value == null) {
    return null;
  }
  if (value is! int) {
    throw FormatException('"$key" must be an integer');
  }
  return value;
}

DateTime? _optionalDateTime(Map<String, dynamic> json, String key) {
  final value = _optionalString(json, key);
  if (value == null) {
    return null;
  }
  return DateTime.parse(value);
}

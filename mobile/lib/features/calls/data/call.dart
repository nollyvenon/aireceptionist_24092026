import 'package:voicedesk_mobile/core/data/json_values.dart';

/// A call, as returned by `GET /v1/calls` and `GET /v1/calls/{id}`.
class Call {
  const Call({
    required this.id,
    required this.fromNumber,
    required this.toNumber,
    required this.direction,
    required this.status,
    required this.durationSeconds,
    required this.appointmentScheduled,
    this.transcript,
    this.summary,
    this.sentiment,
    this.leadScore,
    this.startedAt,
    this.endedAt,
    this.createdAt,
  });

  /// Statuses while a call is still in progress. The backend has no "live" filter, so the list shows all.
  static const liveStatuses = {'incoming', 'ringing', 'connected', 'on_hold'};

  /// Values accepted by the `status` filter on the call list.
  static const filterStatuses = ['completed', 'missed', 'transferred', 'failed'];

  final String id;
  final String fromNumber;
  final String toNumber;
  final String direction;
  final String status;
  final int durationSeconds;
  final bool appointmentScheduled;
  final String? transcript;
  final String? summary;
  final String? sentiment;
  final double? leadScore;
  final DateTime? startedAt;
  final DateTime? endedAt;
  final DateTime? createdAt;

  bool get isOutbound => direction == 'outbound';

  bool get isLive => liveStatuses.contains(status);

  /// The other party: the number the call went to, or came from.
  String get counterpartNumber => isOutbound ? toNumber : fromNumber;

  factory Call.fromJson(Map<String, dynamic> json) {
    return Call(
      id: readString(json, 'id'),
      fromNumber: readString(json, 'from_number'),
      toNumber: readString(json, 'to_number'),
      direction: readString(json, 'direction'),
      status: readString(json, 'status'),
      durationSeconds: readInt(json, 'duration_seconds'),
      appointmentScheduled: readBool(json, 'appointment_scheduled'),
      transcript: readOptionalString(json, 'transcript'),
      summary: readOptionalString(json, 'summary'),
      sentiment: readOptionalString(json, 'sentiment'),
      leadScore: readOptionalDecimal(json, 'lead_score'),
      startedAt: readOptionalDateTime(json, 'started_at'),
      endedAt: readOptionalDateTime(json, 'ended_at'),
      createdAt: readOptionalDateTime(json, 'created_at'),
    );
  }
}

/// A workspace phone number that outbound calls can be placed from.
class PhoneNumber {
  const PhoneNumber({required this.id, required this.number, required this.isActive, this.country});

  final String id;
  final String number;
  final bool isActive;
  final String? country;

  factory PhoneNumber.fromJson(Map<String, dynamic> json) {
    return PhoneNumber(
      id: readString(json, 'id'),
      number: readString(json, 'number'),
      isActive: readBool(json, 'is_active', fallback: true),
      country: readOptionalString(json, 'country'),
    );
  }
}

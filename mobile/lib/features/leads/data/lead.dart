import 'package:voicedesk_mobile/core/data/json_values.dart';

/// Lead statuses, as the backend's LeadStatusEnum defines them.
abstract final class LeadStatus {
  static const all = ['new', 'contacted', 'qualified', 'unqualified', 'converted', 'junk'];
}

/// One reason in a lead's score, for example "has an email address" worth 15 points.
class ScoreFactor {
  const ScoreFactor({required this.rule, required this.points});

  final String rule;
  final int points;

  factory ScoreFactor.fromJson(Map<String, dynamic> json) {
    return ScoreFactor(rule: readString(json, 'rule'), points: readInt(json, 'points'));
  }
}

/// A lead, as returned by `GET /v1/leads` and `GET /v1/leads/{id}`.
class Lead {
  const Lead({
    required this.id,
    required this.firstName,
    required this.status,
    required this.score,
    required this.effectiveScore,
    required this.scoreFactors,
    this.lastName,
    this.email,
    this.phone,
    this.companyName,
    this.source,
    this.ownerId,
    this.contactId,
    this.scoreOverride,
    this.createdAt,
  });

  final String id;
  final String firstName;
  final String? lastName;
  final String? email;
  final String? phone;
  final String? companyName;
  final String? source;
  final String status;
  final String? ownerId;
  final String? contactId;
  final int score;
  final int? scoreOverride;
  final int effectiveScore;
  final List<ScoreFactor> scoreFactors;
  final DateTime? createdAt;

  String get fullName {
    final last = lastName;
    return last == null || last.isEmpty ? firstName : '$firstName $last';
  }

  bool get isConverted => status == 'converted' || contactId != null;

  factory Lead.fromJson(Map<String, dynamic> json) {
    final factors = json['score_factors'];
    return Lead(
      id: readString(json, 'id'),
      firstName: readString(json, 'first_name'),
      lastName: readOptionalString(json, 'last_name'),
      email: readOptionalString(json, 'email'),
      phone: readOptionalString(json, 'phone'),
      companyName: readOptionalString(json, 'company_name'),
      source: readOptionalString(json, 'source'),
      status: readString(json, 'status'),
      ownerId: readOptionalString(json, 'owner_id'),
      contactId: readOptionalString(json, 'contact_id'),
      score: readInt(json, 'score'),
      scoreOverride: json['score_override'] is num ? (json['score_override'] as num).toInt() : null,
      effectiveScore: readInt(json, 'effective_score'),
      scoreFactors: factors is List
          ? factors.map((item) => ScoreFactor.fromJson(asJsonMap(item))).toList(growable: false)
          : const [],
      createdAt: readOptionalDateTime(json, 'created_at'),
    );
  }
}

/// Fields the lead form sends when a lead is created.
class LeadDraft {
  const LeadDraft({
    required this.firstName,
    this.lastName,
    this.email,
    this.phone,
    this.companyName,
    this.source,
  });

  final String firstName;
  final String? lastName;
  final String? email;
  final String? phone;
  final String? companyName;
  final String? source;

  Map<String, dynamic> toJson() {
    return {
      'first_name': firstName,
      if (_present(lastName)) 'last_name': lastName,
      if (_present(email)) 'email': email,
      if (_present(phone)) 'phone': phone,
      if (_present(companyName)) 'company_name': companyName,
      if (_present(source)) 'source': source,
    };
  }

  static bool _present(String? value) => value != null && value.trim().isNotEmpty;
}

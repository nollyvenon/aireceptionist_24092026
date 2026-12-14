import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

/// Statuses a lead can be set to, as offered by the web leads page.
const List<String> kLeadStatuses = [
  'new',
  'contacted',
  'qualified',
  'unqualified',
  'junk'
];

class ScoreFactor {
  const ScoreFactor({required this.rule, required this.points});

  factory ScoreFactor.fromJson(Map<String, dynamic> json) => ScoreFactor(
        rule: json['rule'] as String? ?? '',
        points: crmInt(json['points']),
      );

  final String rule;
  final int points;
}

class Lead {
  const Lead({
    required this.id,
    required this.firstName,
    required this.lastName,
    required this.email,
    required this.companyName,
    required this.status,
    required this.effectiveScore,
    required this.scoreFactors,
    required this.contactId,
  });

  factory Lead.fromJson(Map<String, dynamic> json) => Lead(
        id: json['id'] as String,
        firstName: json['first_name'] as String? ?? '',
        lastName: json['last_name'] as String?,
        email: json['email'] as String?,
        companyName: json['company_name'] as String?,
        status: json['status'] as String? ?? 'new',
        effectiveScore: crmInt(json['effective_score']),
        scoreFactors:
            crmItems(json['score_factors']).map(ScoreFactor.fromJson).toList(),
        contactId: json['contact_id'] as String?,
      );

  final String id;
  final String firstName;
  final String? lastName;
  final String? email;
  final String? companyName;
  final String status;
  final int effectiveScore;
  final List<ScoreFactor> scoreFactors;
  final String? contactId;

  String get fullName =>
      [firstName, lastName ?? ''].where((part) => part.isNotEmpty).join(' ');

  bool get isConverted => status == 'converted' || contactId != null;

  String get contactLine {
    final parts = [email, companyName]
        .whereType<String>()
        .where((part) => part.isNotEmpty);
    return parts.isEmpty ? 'No contact details' : parts.join(' · ');
  }
}

class LeadPage {
  const LeadPage({required this.total, required this.items});

  factory LeadPage.fromJson(Map<String, dynamic> json) => LeadPage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(Lead.fromJson).toList(),
      );

  final int total;
  final List<Lead> items;
}

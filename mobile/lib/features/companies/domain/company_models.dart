import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class Company {
  const Company(
      {required this.id,
      required this.name,
      required this.industry,
      required this.website});

  factory Company.fromJson(Map<String, dynamic> json) => Company(
        id: json['id'] as String,
        name: json['name'] as String? ?? '',
        industry: json['industry'] as String?,
        website: json['website'] as String?,
      );

  final String id;
  final String name;
  final String? industry;
  final String? website;
}

class CompanyPage {
  const CompanyPage({required this.total, required this.items});

  factory CompanyPage.fromJson(Map<String, dynamic> json) => CompanyPage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(Company.fromJson).toList(),
      );

  final int total;
  final List<Company> items;
}

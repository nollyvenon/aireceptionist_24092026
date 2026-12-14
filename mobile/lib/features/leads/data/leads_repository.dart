import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/leads/domain/lead_models.dart';

class LeadDraft {
  const LeadDraft({
    required this.firstName,
    this.email,
    this.phone,
    this.companyName,
    this.source,
  });

  final String firstName;
  final String? email;
  final String? phone;
  final String? companyName;
  final String? source;

  /// Only the fields the person filled in are sent, as the web page does.
  Map<String, dynamic> toJson() => {
        'first_name': firstName,
        if (email != null) 'email': email,
        if (phone != null) 'phone': phone,
        if (companyName != null) 'company_name': companyName,
        if (source != null) 'source': source,
      };
}

class LeadsRepository {
  LeadsRepository(this._http);

  final CrmHttp _http;

  Future<LeadPage> list() async {
    return LeadPage.fromJson(
        crmMap(await _http.get('/v1/leads', query: {'page_size': 100})));
  }

  Future<Lead> create(LeadDraft draft) async {
    return Lead.fromJson(
        crmMap(await _http.post('/v1/leads', body: draft.toJson())));
  }

  Future<Lead> setStatus(
      {required String leadId, required String status}) async {
    final data =
        await _http.patch('/v1/leads/$leadId', body: {'status': status});
    return Lead.fromJson(crmMap(data));
  }

  Future<void> delete(String leadId) async {
    await _http.delete('/v1/leads/$leadId');
  }

  /// Converts the lead into a contact. The server answers with the lead, its contact id and company id.
  Future<void> convert(String leadId) async {
    crmMap(await _http.post('/v1/leads/$leadId/convert'));
  }
}

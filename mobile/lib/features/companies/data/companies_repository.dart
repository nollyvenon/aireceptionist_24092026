import 'package:voicedesk_mobile/features/companies/domain/company_models.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class CompaniesRepository {
  CompaniesRepository(this._http);

  final CrmHttp _http;

  /// [search] is optional. Empty text is not sent, so the full list comes back.
  Future<CompanyPage> list({String? search}) async {
    final term = search?.trim();
    final data = await _http.get(
      '/v1/companies',
      query: {
        'page_size': 100,
        if (term != null && term.isNotEmpty) 'search': term,
      },
    );
    return CompanyPage.fromJson(crmMap(data));
  }

  Future<Company> create(String name) async {
    return Company.fromJson(
        crmMap(await _http.post('/v1/companies', body: {'name': name})));
  }

  Future<void> delete(String companyId) async {
    await _http.delete('/v1/companies/$companyId');
  }
}

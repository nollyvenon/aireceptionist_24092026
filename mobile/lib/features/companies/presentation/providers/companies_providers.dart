import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/companies/data/companies_repository.dart';
import 'package:voicedesk_mobile/features/companies/domain/company_models.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

final companiesRepositoryProvider = Provider<CompaniesRepository>(
  (ref) => CompaniesRepository(ref.watch(crmHttpProvider)),
);

final companySearchProvider = StateProvider.autoDispose<String>((ref) => '');

final companiesProvider = FutureProvider.autoDispose<CompanyPage>((ref) {
  final search = ref.watch(companySearchProvider);
  return ref.watch(companiesRepositoryProvider).list(search: search);
});

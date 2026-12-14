import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/leads/data/leads_repository.dart';
import 'package:voicedesk_mobile/features/leads/domain/lead_models.dart';

final leadsRepositoryProvider = Provider<LeadsRepository>(
    (ref) => LeadsRepository(ref.watch(crmHttpProvider)));

final leadsProvider = FutureProvider.autoDispose<LeadPage>(
    (ref) => ref.watch(leadsRepositoryProvider).list());

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/campaigns/data/campaigns_repository.dart';
import 'package:voicedesk_mobile/features/campaigns/data/templates_repository.dart';
import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

final campaignsRepositoryProvider = Provider<CampaignsRepository>(
  (ref) => CampaignsRepository(ref.watch(crmHttpProvider)),
);

final campaignsProvider = FutureProvider.autoDispose<CampaignPage>(
  (ref) => ref.watch(campaignsRepositoryProvider).list(),
);

final templatesRepositoryProvider = Provider<TemplatesRepository>(
  (ref) => TemplatesRepository(ref.watch(crmHttpProvider)),
);

final messageTemplatesProvider = FutureProvider.autoDispose<TemplatePage>(
  (ref) => ref.watch(templatesRepositoryProvider).list(),
);

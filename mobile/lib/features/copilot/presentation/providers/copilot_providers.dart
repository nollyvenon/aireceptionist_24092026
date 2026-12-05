import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/copilot/data/copilot_repository.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';

final copilotRepositoryProvider = Provider<CopilotRepository>((ref) => CopilotRepository(ApiClient().dio));

final copilotLeadsProvider = FutureProvider.autoDispose<List<CopilotItem>>(
  (ref) => ref.watch(copilotRepositoryProvider).leads(),
);

final copilotDealsProvider = FutureProvider.autoDispose<List<CopilotItem>>(
  (ref) => ref.watch(copilotRepositoryProvider).deals(),
);

final copilotCallsProvider = FutureProvider.autoDispose<List<CopilotItem>>(
  (ref) => ref.watch(copilotRepositoryProvider).calls(),
);

final copilotConversationsProvider = FutureProvider.autoDispose<List<CopilotItem>>(
  (ref) => ref.watch(copilotRepositoryProvider).conversations(),
);

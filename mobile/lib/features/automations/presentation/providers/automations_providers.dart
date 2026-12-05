import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/automations/data/automations_repository.dart';
import 'package:voicedesk_mobile/features/automations/domain/automation_models.dart';

final automationsRepositoryProvider = Provider<AutomationsRepository>((ref) {
  return AutomationsRepository();
});

final automationRulesProvider = FutureProvider.autoDispose<List<AutomationRule>>((ref) {
  return ref.watch(automationsRepositoryProvider).fetchRules();
});

/// Run history for one status filter. A null status means every status.
final automationRunsProvider =
    FutureProvider.autoDispose.family<List<AutomationRun>, String?>((ref, status) {
  return ref.watch(automationsRepositoryProvider).fetchRuns(status: status);
});

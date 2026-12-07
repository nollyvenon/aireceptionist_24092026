import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/integrations/data/integrations_repository.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';

final integrationsRepositoryProvider = Provider<IntegrationsRepository>((ref) {
  return IntegrationsRepository();
});

/// The workspace's integrations. Invalidate it to reload after a failure.
final integrationsProvider = FutureProvider.autoDispose<List<IntegrationStatus>>((ref) {
  return ref.watch(integrationsRepositoryProvider).fetchAll();
});

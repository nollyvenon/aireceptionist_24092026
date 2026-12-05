import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/integrations/data/integrations_repository.dart';
import 'package:voicedesk_mobile/features/integrations/domain/integration_status.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/providers/integrations_provider.dart';

/// Replaces the network read with a fixed result and counts how often the provider asks for it.
class _StubRepository extends IntegrationsRepository {
  _StubRepository(this.result);

  final List<IntegrationStatus> result;
  int calls = 0;

  @override
  Future<List<IntegrationStatus>> fetchAll() async {
    calls += 1;
    return result;
  }
}

void main() {
  test('the repository provider builds the production repository', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);

    expect(container.read(integrationsRepositoryProvider), isA<IntegrationsRepository>());
  });

  test('the list provider loads its items through the repository provider', () async {
    final repository = _StubRepository([
      const IntegrationStatus(
        provider: 'slack',
        label: 'Slack',
        description: 'Post booking alerts to a channel.',
        kind: IntegrationKind.notification,
        available: true,
        state: IntegrationState.notConnected,
      ),
    ]);
    final container = ProviderContainer(
      overrides: [integrationsRepositoryProvider.overrideWithValue(repository)],
    );
    addTearDown(container.dispose);
    final subscription = container.listen(integrationsProvider, (previous, next) {});
    addTearDown(subscription.close);

    final items = await container.read(integrationsProvider.future);

    expect(items.single.provider, 'slack');
    expect(repository.calls, 1);
  });
}

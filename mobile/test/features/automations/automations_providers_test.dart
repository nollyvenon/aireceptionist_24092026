import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/automations/data/automations_repository.dart';
import 'package:voicedesk_mobile/features/automations/presentation/providers/automations_providers.dart';

void main() {
  test('the repository provider builds a repository with the app API client by default', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);

    expect(container.read(automationsRepositoryProvider), isA<AutomationsRepository>());
  });
}

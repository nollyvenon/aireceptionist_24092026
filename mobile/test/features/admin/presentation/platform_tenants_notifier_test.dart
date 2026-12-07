import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_admin_exception.dart';
import 'package:voicedesk_mobile/features/admin/presentation/providers/platform_tenants_provider.dart';

import '../support/platform_admin_fakes.dart';

/// Lets every future that has already completed run to the end.
Future<void> settle() => Future<void>.delayed(Duration.zero);

void main() {
  group('loading the list', () {
    test('loads the first page when the notifier is created', () async {
      final repository = FakePlatformTenantRepository();
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      expect(repository.listCalls.single, (query: '', limit: platformTenantsPageSize, offset: 0));
      expect(notifier.state.tenants, [acmeTenant, globexTenant]);
      expect(notifier.state.total, 2);
      expect(notifier.state.isLoading, isFalse);
      expect(notifier.state.errorMessage, isNull);
    });

    test('is loading while the first page is pending', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()..listGate = gate;
      final notifier = PlatformTenantsNotifier(repository);
      await settle();
      expect(notifier.state.isLoading, isTrue);

      gate.complete();
      await settle();

      expect(notifier.state.isLoading, isFalse);
      expect(notifier.state.tenants, hasLength(2));
    });

    test('shows the server explanation when a load is refused', () async {
      final repository = FakePlatformTenantRepository()
        ..listError = const PlatformAdminException('Not enough permissions');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      expect(notifier.state.errorMessage, 'Not enough permissions');
      expect(notifier.state.tenants, isEmpty);
      expect(notifier.state.isLoading, isFalse);
    });

    test('uses the fixed sentence for an unexpected load failure', () async {
      final repository = FakePlatformTenantRepository()..listError = StateError('boom');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      expect(notifier.state.errorMessage, 'The tenants could not be loaded.');
    });

    test('clears an earlier load error when the list is loaded again', () async {
      final repository = FakePlatformTenantRepository()
        ..listError = const PlatformAdminException('Not enough permissions');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();
      expect(notifier.state.errorMessage, isNotNull);

      repository.listError = null;
      await notifier.load();

      expect(notifier.state.errorMessage, isNull);
      expect(notifier.state.tenants, hasLength(2));
    });

    test('drops a successful load that finishes after the notifier was disposed', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()..listGate = gate;
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      notifier.dispose();
      gate.complete();
      await settle();

      expect(repository.listCalls, hasLength(1));
    });

    test('drops a failed load that finishes after the notifier was disposed', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()
        ..listGate = gate
        ..listError = StateError('boom');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      notifier.dispose();
      gate.complete();
      await settle();

      expect(repository.listCalls, hasLength(1));
    });
  });

  group('search and paging', () {
    test('searches with the trimmed text and starts again from the first page', () async {
      final repository = FakePlatformTenantRepository(total: 60, tenants: const [acmeTenant]);
      final notifier = PlatformTenantsNotifier(repository);
      await settle();
      await notifier.nextPage();
      expect(notifier.state.offset, 25);

      await notifier.search('  globex  ');

      expect(notifier.state.query, 'globex');
      expect(notifier.state.offset, 0);
      expect(repository.listCalls.last, (query: 'globex', limit: platformTenantsPageSize, offset: 0));
    });

    test('moves forward one page at a time and stops at the last page', () async {
      final repository = FakePlatformTenantRepository(total: 60, tenants: const [acmeTenant]);
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      await notifier.nextPage();
      await notifier.nextPage();
      expect(notifier.state.offset, 50);
      final callsAtLastPage = repository.listCalls.length;

      await notifier.nextPage();

      expect(notifier.state.offset, 50);
      expect(repository.listCalls, hasLength(callsAtLastPage));
    });

    test('moves back one page at a time and stops at the first page', () async {
      final repository = FakePlatformTenantRepository(total: 60, tenants: const [acmeTenant]);
      final notifier = PlatformTenantsNotifier(repository);
      await settle();
      await notifier.nextPage();

      await notifier.previousPage();
      expect(notifier.state.offset, 0);
      final callsAtFirstPage = repository.listCalls.length;

      await notifier.previousPage();

      expect(notifier.state.offset, 0);
      expect(repository.listCalls, hasLength(callsAtFirstPage));
    });
  });

  group('suspending and reactivating', () {
    test('suspends the tenant, announces it and reloads the list', () async {
      final repository = FakePlatformTenantRepository();
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final succeeded = await notifier.suspend(acmeTenant, 'Chargeback');

      expect(succeeded, isTrue);
      expect(repository.actions, ['suspend:t1:Chargeback']);
      expect(
        notifier.state.notice,
        'Acme Dental is suspended. Its users are signed out and cannot sign in until it is reactivated.',
      );
      expect(notifier.state.busyTenantId, isNull);
      expect(repository.listCalls, hasLength(2));
    });

    test('shows the server explanation when a suspension is refused', () async {
      final repository = FakePlatformTenantRepository()
        ..actionError = const PlatformAdminException('Tenant is already suspended');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final succeeded = await notifier.suspend(acmeTenant, 'Fraud');

      expect(succeeded, isFalse);
      expect(notifier.state.errorMessage, 'Tenant is already suspended');
      expect(notifier.state.notice, isNull);
      expect(notifier.state.busyTenantId, isNull);
    });

    test('uses the fixed sentence when a suspension fails unexpectedly', () async {
      final repository = FakePlatformTenantRepository()..actionError = StateError('boom');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      await notifier.suspend(acmeTenant, 'Fraud');

      expect(notifier.state.errorMessage, 'The tenant could not be suspended.');
    });

    test('reactivates the tenant and announces it', () async {
      final repository = FakePlatformTenantRepository();
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final succeeded = await notifier.reactivate(globexTenant);

      expect(succeeded, isTrue);
      expect(repository.actions, ['reactivate:t2']);
      expect(notifier.state.notice, 'Globex is active again.');
    });

    test('shows the server explanation when a reactivation is refused', () async {
      final repository = FakePlatformTenantRepository()
        ..actionError = const PlatformAdminException('Tenant is not suspended');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      await notifier.reactivate(globexTenant);

      expect(notifier.state.errorMessage, 'Tenant is not suspended');
    });

    test('uses the fixed sentence when a reactivation fails unexpectedly', () async {
      final repository = FakePlatformTenantRepository()..actionError = StateError('boom');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      await notifier.reactivate(globexTenant);

      expect(notifier.state.errorMessage, 'The tenant could not be reactivated.');
    });

    test('marks the tenant busy while its action is pending', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()..actionGate = gate;
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final pending = notifier.suspend(acmeTenant, 'Fraud');
      await settle();
      expect(notifier.state.busyTenantId, 't1');

      gate.complete();

      expect(await pending, isTrue);
      expect(notifier.state.busyTenantId, isNull);
    });

    test('still reports success, without reloading, when disposed during the action', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()..actionGate = gate;
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final pending = notifier.suspend(acmeTenant, 'Fraud');
      await settle();
      notifier.dispose();
      gate.complete();

      expect(await pending, isTrue);
      expect(repository.listCalls, hasLength(1));
    });

    test('reports failure, without touching state, when disposed during a failing action', () async {
      final gate = Completer<void>();
      final repository = FakePlatformTenantRepository()
        ..actionGate = gate
        ..actionError = StateError('boom');
      final notifier = PlatformTenantsNotifier(repository);
      await settle();

      final pending = notifier.reactivate(globexTenant);
      await settle();
      notifier.dispose();
      gate.complete();

      expect(await pending, isFalse);
    });
  });
}

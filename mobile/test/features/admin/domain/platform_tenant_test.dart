import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_tenant.dart';

Map<String, dynamic> _tenantJson([Map<String, dynamic> overrides = const {}]) {
  return {
    'id': 't1',
    'name': 'Acme Dental',
    'slug': 'acme-dental',
    'email': 'owner@acme.example.com',
    'plan': 'starter',
    'is_active': true,
    'suspended_at': null,
    'suspension_reason': null,
    'created_at': '2026-01-02T03:04:05',
    ...overrides,
  };
}

void main() {
  group('PlatformTenant.fromJson', () {
    test('reads every field of an active tenant', () {
      final tenant = PlatformTenant.fromJson(_tenantJson());

      expect(tenant.id, 't1');
      expect(tenant.name, 'Acme Dental');
      expect(tenant.slug, 'acme-dental');
      expect(tenant.email, 'owner@acme.example.com');
      expect(tenant.plan, 'starter');
      expect(tenant.isActive, isTrue);
      expect(tenant.suspendedAt, isNull);
      expect(tenant.suspensionReason, isNull);
      expect(tenant.createdAt, DateTime.parse('2026-01-02T03:04:05'));
    });

    test('reads the suspension time and reason of a suspended tenant', () {
      final tenant = PlatformTenant.fromJson(
        _tenantJson({
          'is_active': false,
          'suspended_at': '2026-02-01T00:00:00',
          'suspension_reason': 'Fraud review',
        }),
      );

      expect(tenant.isActive, isFalse);
      expect(tenant.suspendedAt, DateTime.parse('2026-02-01T00:00:00'));
      expect(tenant.suspensionReason, 'Fraud review');
    });

    test('treats a missing date as absent', () {
      final tenant = PlatformTenant.fromJson(_tenantJson({'created_at': null}));

      expect(tenant.createdAt, isNull);
    });

    test('treats a date that is not text as absent', () {
      final tenant = PlatformTenant.fromJson(_tenantJson({'created_at': 1700000000}));

      expect(tenant.createdAt, isNull);
    });

    test('treats a date text that cannot be parsed as absent', () {
      final tenant = PlatformTenant.fromJson(_tenantJson({'created_at': 'not a date'}));

      expect(tenant.createdAt, isNull);
    });

    test('fails when a required field has the wrong type', () {
      expect(
        () => PlatformTenant.fromJson(_tenantJson({'is_active': 'yes'})),
        throwsA(isA<TypeError>()),
      );
    });

    test('two tenants with the same fields are equal', () {
      expect(
        PlatformTenant.fromJson(_tenantJson()),
        equals(PlatformTenant.fromJson(_tenantJson())),
      );
    });
  });

  group('TenantPage.fromJson', () {
    test('reads the tenants and the paging numbers', () {
      final page = TenantPage.fromJson({
        'items': [_tenantJson()],
        'total': 31,
        'limit': 25,
        'offset': 25,
      });

      expect(page.items.single.name, 'Acme Dental');
      expect(page.total, 31);
      expect(page.limit, 25);
      expect(page.offset, 25);
    });

    test('fails when the items are not a list', () {
      expect(
        () => TenantPage.fromJson({'items': 'none', 'total': 0, 'limit': 25, 'offset': 0}),
        throwsA(isA<TypeError>()),
      );
    });

    test('two pages with the same contents are equal', () {
      final json = {'items': <Object>[], 'total': 0, 'limit': 25, 'offset': 0};

      expect(TenantPage.fromJson(json), equals(TenantPage.fromJson(json)));
    });
  });
}

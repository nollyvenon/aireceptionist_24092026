import 'dart:async';

import 'package:voicedesk_mobile/features/admin/data/platform_tenant_repository.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_tenant.dart';

const acmeTenant = PlatformTenant(
  id: 't1',
  name: 'Acme Dental',
  slug: 'acme-dental',
  email: 'owner@acme.example.com',
  plan: 'starter',
  isActive: true,
);

const globexTenant = PlatformTenant(
  id: 't2',
  name: 'Globex',
  slug: 'globex',
  email: 'owner@globex.example.com',
  plan: 'business',
  isActive: false,
  suspensionReason: 'Fraud review',
);

/// Scripted stand-in for [PlatformTenantRepository]. Every call is recorded. A test can make a call
/// fail with [listError] or [actionError], or hold it open with [listGate] or [actionGate].
class FakePlatformTenantRepository implements PlatformTenantRepository {
  FakePlatformTenantRepository({
    this.tenants = const [acmeTenant, globexTenant],
    this.total = 2,
  });

  final List<PlatformTenant> tenants;
  final int total;
  final List<({String query, int limit, int offset})> listCalls = [];
  final List<String> actions = [];
  Object? listError;
  Object? actionError;
  Completer<void>? listGate;
  Completer<void>? actionGate;

  @override
  Future<TenantPage> listTenants({String query = '', int limit = 25, int offset = 0}) async {
    listCalls.add((query: query, limit: limit, offset: offset));
    final gate = listGate;
    if (gate != null) await gate.future;
    final error = listError;
    if (error != null) throw error;
    return TenantPage(items: tenants, total: total, limit: limit, offset: offset);
  }

  @override
  Future<void> suspend(String tenantId, String reason) => _act('suspend:$tenantId:$reason');

  @override
  Future<void> reactivate(String tenantId) => _act('reactivate:$tenantId');

  Future<void> _act(String record) async {
    actions.add(record);
    final gate = actionGate;
    if (gate != null) await gate.future;
    final error = actionError;
    if (error != null) throw error;
  }
}

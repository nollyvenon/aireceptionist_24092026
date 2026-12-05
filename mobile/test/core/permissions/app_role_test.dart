import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';

void main() {
  group('AppRole.fromApi', () {
    test('maps every role name the backend sends', () {
      expect(AppRole.fromApi('tenant_owner'), AppRole.tenantOwner);
      expect(AppRole.fromApi('manager'), AppRole.manager);
      expect(AppRole.fromApi('receptionist'), AppRole.receptionist);
      expect(AppRole.fromApi('sales'), AppRole.sales);
      expect(AppRole.fromApi('support'), AppRole.support);
      expect(AppRole.fromApi('viewer'), AppRole.viewer);
      expect(AppRole.fromApi('super_admin'), AppRole.superAdmin);
    });

    test('treats a missing or unknown name as unknown, which grants nothing', () {
      expect(AppRole.fromApi(null), AppRole.unknown);
      expect(AppRole.fromApi('auditor'), AppRole.unknown);
    });
  });

  group('permissions', () {
    test('staff who create and edit records may write', () {
      for (final role in [AppRole.tenantOwner, AppRole.manager, AppRole.receptionist, AppRole.sales, AppRole.support]) {
        expect(role.canWrite, isTrue, reason: role.name);
      }
      expect(AppRole.viewer.canWrite, isFalse);
      expect(AppRole.superAdmin.canWrite, isFalse);
      expect(AppRole.unknown.canWrite, isFalse);
    });

    test('only owners and managers may delete records', () {
      expect(AppRole.tenantOwner.canDelete, isTrue);
      expect(AppRole.manager.canDelete, isTrue);
      expect(AppRole.receptionist.canDelete, isFalse);
      expect(AppRole.sales.canDelete, isFalse);
      expect(AppRole.unknown.canDelete, isFalse);
    });
  });
}

/// Tenant roles, as the backend names them. Mirrors backend/app/security/permissions.py.
enum AppRole {
  tenantOwner('tenant_owner'),
  manager('manager'),
  receptionist('receptionist'),
  sales('sales'),
  support('support'),
  viewer('viewer'),
  superAdmin('super_admin'),
  unknown('');

  const AppRole(this.apiValue);

  final String apiValue;

  static AppRole fromApi(String? value) {
    for (final role in AppRole.values) {
      if (role.apiValue == value) {
        return role;
      }
    }
    return AppRole.unknown;
  }

  /// Staff who create and edit day-to-day records (WRITE_ROLES on the backend).
  bool get canWrite => const {tenantOwner, manager, receptionist, sales, support}.contains(this);

  /// Managers and owners who may delete records (DELETE_ROLES on the backend).
  bool get canDelete => const {tenantOwner, manager}.contains(this);
}

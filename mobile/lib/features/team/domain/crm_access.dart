/// Role rules mirrored from backend/app/security/permissions.py. The server enforces them;
/// the app uses them only to hide actions that would be refused.
const Set<String> kCrmWriteRoles = {
  'tenant_owner',
  'manager',
  'receptionist',
  'sales',
  'support'
};
const Set<String> kCrmDeleteRoles = {'tenant_owner', 'manager'};
const Set<String> kMemberManageRoles = {'tenant_owner', 'manager'};

class CrmAccess {
  const CrmAccess({required this.role});

  /// The signed-in member's role. Empty while the role is still loading, which grants nothing.
  final String role;

  bool get canWrite => kCrmWriteRoles.contains(role);

  bool get canDelete => kCrmDeleteRoles.contains(role);

  bool get canManageMembers => kMemberManageRoles.contains(role);
}

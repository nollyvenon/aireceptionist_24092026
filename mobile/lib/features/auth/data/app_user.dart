import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';

/// The signed-in user, as returned by `GET /v1/auth/me`.
class AppUser {
  const AppUser({
    required this.id,
    required this.email,
    required this.role,
    required this.isActive,
    this.firstName,
    this.lastName,
  });

  final String id;
  final String email;
  final AppRole role;
  final bool isActive;
  final String? firstName;
  final String? lastName;

  String get displayName {
    final name = [firstName, lastName].whereType<String>().where((part) => part.isNotEmpty).join(' ');
    return name.isEmpty ? email : name;
  }

  factory AppUser.fromJson(Map<String, dynamic> json) {
    return AppUser(
      id: readString(json, 'id'),
      email: readString(json, 'email'),
      role: AppRole.fromApi(readOptionalString(json, 'role')),
      isActive: readBool(json, 'is_active', fallback: true),
      firstName: readOptionalString(json, 'first_name'),
      lastName: readOptionalString(json, 'last_name'),
    );
  }
}

import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class CurrentUser {
  const CurrentUser({
    required this.id,
    required this.email,
    required this.firstName,
    required this.lastName,
    required this.role,
    required this.isActive,
  });

  factory CurrentUser.fromJson(Map<String, dynamic> json) => CurrentUser(
        id: json['id'] as String,
        email: json['email'] as String,
        firstName: json['first_name'] as String? ?? '',
        lastName: json['last_name'] as String? ?? '',
        role: json['role'] as String,
        isActive: json['is_active'] as bool? ?? true,
      );

  final String id;
  final String email;
  final String firstName;
  final String lastName;
  final String role;
  final bool isActive;
}

class TeamMember {
  const TeamMember({
    required this.id,
    required this.email,
    required this.firstName,
    required this.lastName,
    required this.role,
    required this.isActive,
  });

  factory TeamMember.fromJson(Map<String, dynamic> json) => TeamMember(
        id: json['id'] as String,
        email: json['email'] as String,
        firstName: json['first_name'] as String? ?? '',
        lastName: json['last_name'] as String? ?? '',
        role: json['role'] as String,
        isActive: json['is_active'] as bool? ?? true,
      );

  final String id;
  final String email;
  final String firstName;
  final String lastName;
  final String role;
  final bool isActive;

  String get displayName => '$firstName $lastName'.trim();
}

class TeamInvitation {
  const TeamInvitation(
      {required this.id,
      required this.email,
      required this.role,
      required this.expiresAt});

  factory TeamInvitation.fromJson(Map<String, dynamic> json) => TeamInvitation(
        id: json['id'] as String,
        email: json['email'] as String,
        role: json['role'] as String,
        expiresAt: crmDateTime(json['expires_at']),
      );

  final String id;
  final String email;
  final String role;
  final DateTime? expiresAt;
}

/// Roles offered when inviting or changing a member. Matches the web team page.
const List<String> kTeamRoles = [
  'manager',
  'receptionist',
  'sales',
  'support',
  'viewer'
];

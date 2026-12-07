import 'package:equatable/equatable.dart';

/// A workspace as the platform console lists it. Mirrors `TenantSummary` returned by
/// `GET /api/v1/platform/tenants`.
class PlatformTenant extends Equatable {
  const PlatformTenant({
    required this.id,
    required this.name,
    required this.slug,
    required this.email,
    required this.plan,
    required this.isActive,
    this.suspendedAt,
    this.suspensionReason,
    this.createdAt,
  });

  factory PlatformTenant.fromJson(Map<String, dynamic> json) {
    return PlatformTenant(
      id: json['id'] as String,
      name: json['name'] as String,
      slug: json['slug'] as String,
      email: json['email'] as String,
      plan: json['plan'] as String,
      isActive: json['is_active'] as bool,
      suspendedAt: _parseDate(json['suspended_at']),
      suspensionReason: json['suspension_reason'] as String?,
      createdAt: _parseDate(json['created_at']),
    );
  }

  final String id;
  final String name;
  final String slug;
  final String email;
  final String plan;
  final bool isActive;
  final DateTime? suspendedAt;
  final String? suspensionReason;
  final DateTime? createdAt;

  static DateTime? _parseDate(Object? value) => value is String ? DateTime.tryParse(value) : null;

  @override
  List<Object?> get props => [
        id,
        name,
        slug,
        email,
        plan,
        isActive,
        suspendedAt,
        suspensionReason,
        createdAt,
      ];
}

/// One page of `GET /api/v1/platform/tenants`.
class TenantPage extends Equatable {
  const TenantPage({
    required this.items,
    required this.total,
    required this.limit,
    required this.offset,
  });

  factory TenantPage.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'] as List<dynamic>;
    return TenantPage(
      items: rawItems
          .map((item) => PlatformTenant.fromJson(item as Map<String, dynamic>))
          .toList(growable: false),
      total: json['total'] as int,
      limit: json['limit'] as int,
      offset: json['offset'] as int,
    );
  }

  final List<PlatformTenant> items;
  final int total;
  final int limit;
  final int offset;

  @override
  List<Object?> get props => [items, total, limit, offset];
}

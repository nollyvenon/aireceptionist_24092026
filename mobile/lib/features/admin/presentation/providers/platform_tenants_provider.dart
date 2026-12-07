import 'package:equatable/equatable.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/admin/data/platform_tenant_repository.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_admin_exception.dart';
import 'package:voicedesk_mobile/features/admin/domain/platform_tenant.dart';

const int platformTenantsPageSize = 25;

final platformTenantRepositoryProvider = Provider<PlatformTenantRepository>((ref) {
  return PlatformTenantRepository(ApiClient());
});

final platformTenantsProvider =
    StateNotifierProvider.autoDispose<PlatformTenantsNotifier, PlatformTenantsState>((ref) {
  return PlatformTenantsNotifier(ref.watch(platformTenantRepositoryProvider));
});

class PlatformTenantsState extends Equatable {
  const PlatformTenantsState({
    this.tenants = const [],
    this.total = 0,
    this.offset = 0,
    this.query = '',
    this.isLoading = false,
    this.busyTenantId,
    this.errorMessage,
    this.notice,
  });

  final List<PlatformTenant> tenants;
  final int total;
  final int offset;
  final String query;
  final bool isLoading;
  final String? busyTenantId;
  final String? errorMessage;
  final String? notice;

  PlatformTenantsState copyWith({
    List<PlatformTenant>? tenants,
    int? total,
    int? offset,
    String? query,
    bool? isLoading,
    String? busyTenantId,
    bool clearBusy = false,
    String? errorMessage,
    bool clearError = false,
    String? notice,
    bool clearNotice = false,
  }) {
    return PlatformTenantsState(
      tenants: tenants ?? this.tenants,
      total: total ?? this.total,
      offset: offset ?? this.offset,
      query: query ?? this.query,
      isLoading: isLoading ?? this.isLoading,
      busyTenantId: clearBusy ? null : (busyTenantId ?? this.busyTenantId),
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      notice: clearNotice ? null : (notice ?? this.notice),
    );
  }

  @override
  List<Object?> get props => [
        tenants,
        total,
        offset,
        query,
        isLoading,
        busyTenantId,
        errorMessage,
        notice,
      ];
}

/// Holds the tenant list, its search and paging, and the suspend and reactivate actions.
class PlatformTenantsNotifier extends StateNotifier<PlatformTenantsState> {
  PlatformTenantsNotifier(this._repository, {this.pageSize = platformTenantsPageSize})
      : super(const PlatformTenantsState()) {
    load();
  }

  static const _loadFailed = 'The tenants could not be loaded.';
  static const _suspendFailed = 'The tenant could not be suspended.';
  static const _reactivateFailed = 'The tenant could not be reactivated.';

  final PlatformTenantRepository _repository;
  final int pageSize;

  Future<void> load() async {
    state = state.copyWith(isLoading: true, clearError: true);
    try {
      final page = await _repository.listTenants(
        query: state.query,
        limit: pageSize,
        offset: state.offset,
      );
      if (!mounted) return;
      state = state.copyWith(tenants: page.items, total: page.total, isLoading: false);
    } catch (error) {
      if (!mounted) return;
      state = state.copyWith(isLoading: false, errorMessage: _messageFor(error, _loadFailed));
    }
  }

  Future<void> search(String text) {
    state = state.copyWith(query: text.trim(), offset: 0);
    return load();
  }

  Future<void> nextPage() {
    if (state.offset + pageSize >= state.total) return Future.value();
    state = state.copyWith(offset: state.offset + pageSize);
    return load();
  }

  Future<void> previousPage() {
    if (state.offset == 0) return Future.value();
    state = state.copyWith(offset: state.offset > pageSize ? state.offset - pageSize : 0);
    return load();
  }

  Future<bool> suspend(PlatformTenant tenant, String reason) {
    return _mutate(
      tenant,
      () => _repository.suspend(tenant.id, reason),
      '${tenant.name} is suspended. Its users are signed out and cannot sign in until it is reactivated.',
      _suspendFailed,
    );
  }

  Future<bool> reactivate(PlatformTenant tenant) {
    return _mutate(
      tenant,
      () => _repository.reactivate(tenant.id),
      '${tenant.name} is active again.',
      _reactivateFailed,
    );
  }

  Future<bool> _mutate(
    PlatformTenant tenant,
    Future<void> Function() action,
    String successNotice,
    String failureMessage,
  ) async {
    state = state.copyWith(busyTenantId: tenant.id, clearError: true, clearNotice: true);
    try {
      await action();
      if (!mounted) return true;
      state = state.copyWith(notice: successNotice);
      await load();
      return true;
    } catch (error) {
      if (mounted) {
        state = state.copyWith(errorMessage: _messageFor(error, failureMessage));
      }
      return false;
    } finally {
      if (mounted) {
        state = state.copyWith(clearBusy: true);
      }
    }
  }

  /// Shows the server's own explanation when the repository gave one; anything else gets the fixed sentence.
  String _messageFor(Object error, String fallback) {
    return error is PlatformAdminException ? error.message : fallback;
  }
}

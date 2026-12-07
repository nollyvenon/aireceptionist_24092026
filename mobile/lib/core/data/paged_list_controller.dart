import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';

/// What a paginated list screen shows.
class PagedListState<T> {
  const PagedListState({
    this.items = const [],
    this.total = 0,
    this.loadedPage = 0,
    this.hasMore = false,
    this.isLoading = false,
    this.isLoadingMore = false,
    this.failure,
    this.fromCache = false,
    this.savedAt,
    this.filters = const {},
  });

  final List<T> items;
  final int total;
  final int loadedPage;
  final bool hasMore;

  /// True while the first page (or a refresh) is loading.
  final bool isLoading;

  /// True while the next page is loading.
  final bool isLoadingMore;

  /// The last failure, shown above the items. Cleared when the next load starts.
  final ApiFailure? failure;

  /// True when the items are a saved copy because the server could not be reached.
  final bool fromCache;
  final DateTime? savedAt;

  /// Active filters. A null value means "not filtered".
  final Map<String, String?> filters;

  bool get hasLoaded => loadedPage > 0;

  PagedListState<T> copyWith({
    List<T>? items,
    int? total,
    int? loadedPage,
    bool? hasMore,
    bool? isLoading,
    bool? isLoadingMore,
    ApiFailure? failure,
    bool clearFailure = false,
    bool? fromCache,
    DateTime? savedAt,
    Map<String, String?>? filters,
  }) {
    return PagedListState<T>(
      items: items ?? this.items,
      total: total ?? this.total,
      loadedPage: loadedPage ?? this.loadedPage,
      hasMore: hasMore ?? this.hasMore,
      isLoading: isLoading ?? this.isLoading,
      isLoadingMore: isLoadingMore ?? this.isLoadingMore,
      failure: clearFailure ? null : (failure ?? this.failure),
      fromCache: fromCache ?? this.fromCache,
      savedAt: savedAt ?? this.savedAt,
      filters: filters ?? this.filters,
    );
  }
}

/// Loads pages in order and keeps the screen's items. A response that arrives after a newer load
/// started is ignored, so a slow old page never overwrites the filter the user chose last.
abstract class PagedListController<T> extends StateNotifier<PagedListState<T>> {
  PagedListController({Map<String, String?> filters = const {}})
      : super(PagedListState<T>(filters: filters));

  static const pageSize = 20;

  /// Fetches one page for the given filters. Implementations return a [CachedResult] so offline reads work.
  Future<CachedResult<Page<T>>> fetchPage({
    required int page,
    required Map<String, String?> filters,
  });

  int _generation = 0;

  /// Loads the first page with the current filters.
  Future<void> loadFirstPage() => _load(page: 1, append: false);

  /// Loads the next page, when the server reported more.
  Future<void> loadMore() {
    if (!state.hasMore || state.isLoading || state.isLoadingMore) {
      return Future<void>.value();
    }
    return _load(page: state.loadedPage + 1, append: true);
  }

  /// Replaces the filters and loads from the first page. The old items are cleared first.
  Future<void> setFilters(Map<String, String?> filters) {
    state = PagedListState<T>(filters: filters, isLoading: true);
    return _load(page: 1, append: false);
  }

  /// Reloads the first page with the current filters, keeping the items on screen until the reply arrives.
  Future<void> refresh() => _load(page: 1, append: false);

  Future<void> _load({required int page, required bool append}) async {
    final generation = ++_generation;
    final filters = state.filters;
    state = append
        ? state.copyWith(isLoadingMore: true, clearFailure: true)
        : state.copyWith(isLoading: true, clearFailure: true);
    try {
      final result = await fetchPage(page: page, filters: filters);
      if (generation != _generation || !mounted) {
        return;
      }
      final loaded = result.data;
      state = state.copyWith(
        items: append ? [...state.items, ...loaded.items] : loaded.items,
        total: loaded.total,
        loadedPage: loaded.page,
        hasMore: loaded.hasMore,
        isLoading: false,
        isLoadingMore: false,
        fromCache: result.fromCache,
        savedAt: result.savedAt,
      );
    } catch (error) {
      if (generation != _generation || !mounted) {
        return;
      }
      state = state.copyWith(
        isLoading: false,
        isLoadingMore: false,
        failure: ApiFailure.from(error),
      );
    }
  }
}

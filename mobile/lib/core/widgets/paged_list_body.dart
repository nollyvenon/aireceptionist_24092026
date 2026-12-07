import 'package:flutter/material.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';

/// The body of every paginated list: first-load spinner, error with retry, empty message, pull to
/// refresh, and a "Load more" button while the server reports more pages.
class PagedListBody<T> extends StatelessWidget {
  const PagedListBody({
    required this.state,
    required this.onRefresh,
    required this.onLoadMore,
    required this.itemBuilder,
    required this.emptyIcon,
    required this.emptyMessage,
    required this.listKey,
    super.key,
  });

  final PagedListState<T> state;
  final Future<void> Function() onRefresh;
  final Future<void> Function() onLoadMore;
  final Widget Function(BuildContext context, T item) itemBuilder;
  final IconData emptyIcon;
  final String emptyMessage;
  final Key listKey;

  @override
  Widget build(BuildContext context) {
    final failure = state.failure;
    if (state.isLoading && state.items.isEmpty) {
      return const LoadingView();
    }
    if (failure != null && state.items.isEmpty) {
      return ErrorView(message: failure.message, onRetry: onRefresh);
    }
    if (state.items.isEmpty) {
      return EmptyView(icon: emptyIcon, message: emptyMessage);
    }
    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView.builder(
        key: listKey,
        itemCount: state.items.length + 2,
        itemBuilder: (context, index) {
          if (index == 0) {
            return failure == null
                ? const SizedBox.shrink()
                : Padding(
                    padding: const EdgeInsets.all(12),
                    child: Text(failure.message, key: const Key('list-error')),
                  );
          }
          if (index == state.items.length + 1) {
            return _LoadMoreFooter(state: state, onLoadMore: onLoadMore);
          }
          return itemBuilder(context, state.items[index - 1]);
        },
      ),
    );
  }
}

class _LoadMoreFooter<T> extends StatelessWidget {
  const _LoadMoreFooter({required this.state, required this.onLoadMore});

  final PagedListState<T> state;
  final Future<void> Function() onLoadMore;

  @override
  Widget build(BuildContext context) {
    if (state.isLoadingMore) {
      return const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()));
    }
    if (!state.hasMore) {
      return const SizedBox(height: 72);
    }
    return Padding(
      padding: const EdgeInsets.all(16),
      child: Center(
        child: OutlinedButton(
          key: const Key('load-more'),
          onPressed: onLoadMore,
          child: const Text('Load more'),
        ),
      ),
    );
  }
}

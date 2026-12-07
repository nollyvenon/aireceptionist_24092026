import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/paged_list_body.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';
import 'package:voicedesk_mobile/features/deals/presentation/deals_providers.dart';

/// Deals for one pipeline, with the forecast for that pipeline above the list.
class DealsScreen extends ConsumerWidget {
  const DealsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pipelines = ref.watch(pipelinesProvider);
    final canWrite = ref.watch(currentRoleProvider).canWrite;
    final pipelineList = pipelines.valueOrNull?.data ?? const <Pipeline>[];
    final selectedId = ref.watch(selectedPipelineIdProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Deals')),
      floatingActionButton: canWrite && pipelineList.isNotEmpty
          ? FloatingActionButton.extended(
              key: const Key('new-deal-button'),
              // The new deal goes into the pipeline the user is looking at.
              onPressed: () => context.push(
                Uri(path: '/deals/new', queryParameters: {'pipelineId': _pickPipeline(pipelineList, selectedId).id})
                    .toString(),
              ),
              icon: const Icon(Icons.add),
              label: const Text('New deal'),
            )
          : null,
      body: pipelines.when(
        loading: () => const LoadingView(),
        error: (error, _) => ErrorView(
          message: ApiFailure.from(error).message,
          onRetry: () => ref.invalidate(pipelinesProvider),
        ),
        data: (result) {
          if (result.data.isEmpty) {
            return _NoPipeline(canWrite: canWrite, offline: result.fromCache);
          }
          return _DealsBody(pipelines: result.data, savedAt: result.fromCache ? result.savedAt : null);
        },
      ),
    );
  }
}

class _NoPipeline extends ConsumerWidget {
  const _NoPipeline({required this.canWrite, required this.offline});

  final bool canWrite;
  final bool offline;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.view_kanban_outlined, size: 48),
            const SizedBox(height: 12),
            const Text(
              'This workspace has no sales pipeline yet.',
              textAlign: TextAlign.center,
              key: Key('no-pipeline-message'),
            ),
            if (canWrite && !offline) ...[
              const SizedBox(height: 16),
              FilledButton(
                key: const Key('create-pipeline-button'),
                onPressed: () async {
                  try {
                    await ref.read(dealsRepositoryProvider).createPipeline('Sales');
                    ref.invalidate(pipelinesProvider);
                  } on ApiFailure catch (failure) {
                    if (context.mounted) {
                      showFailure(context, failure.message);
                    }
                  }
                },
                child: const Text('Create a Sales pipeline'),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _DealsBody extends ConsumerWidget {
  const _DealsBody({required this.pipelines, required this.savedAt});

  final List<Pipeline> pipelines;
  final DateTime? savedAt;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final selectedId = ref.watch(selectedPipelineIdProvider);
    final pipeline = _pickPipeline(pipelines, selectedId);
    final status = ref.watch(_dealStatusFilterProvider);
    final query = (pipelineId: pipeline.id, status: status);
    final state = ref.watch(dealsListProvider(query));
    final controller = ref.read(dealsListProvider(query).notifier);
    final forecast = ref.watch(forecastProvider(pipeline.id));

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
          child: DropdownButtonFormField<String>(
            key: const Key('pipeline-picker'),
            decoration: const InputDecoration(labelText: 'Pipeline'),
            initialValue: pipeline.id,
            items: [
              for (final item in pipelines) DropdownMenuItem(value: item.id, child: Text(item.name)),
            ],
            onChanged: (value) => ref.read(selectedPipelineIdProvider.notifier).state = value,
          ),
        ),
        _ForecastCard(forecast: forecast),
        SizedBox(
          height: 56,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            children: [
              for (final option in <String?>[...DealStatus.filterOptions, null])
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    key: Key('deal-filter-${option ?? 'all'}'),
                    label: Text(option == null ? 'All' : option[0].toUpperCase() + option.substring(1)),
                    selected: status == option,
                    onSelected: (_) => ref.read(_dealStatusFilterProvider.notifier).state = option,
                  ),
                ),
            ],
          ),
        ),
        if (savedAt != null) OfflineBanner(savedAt: savedAt!),
        Expanded(
          child: PagedListBody<Deal>(
            state: state,
            onRefresh: controller.refresh,
            onLoadMore: controller.loadMore,
            emptyIcon: Icons.handshake_outlined,
            emptyMessage: 'No deals match this filter.',
            listKey: const Key('deals-list'),
            itemBuilder: (context, deal) => _DealTile(deal: deal, pipeline: pipeline),
          ),
        ),
      ],
    );
  }
}

/// The pipeline the screen shows: the one the user picked, otherwise the workspace's first pipeline.
Pipeline _pickPipeline(List<Pipeline> pipelines, String? selectedId) {
  return pipelines.firstWhere(
    (candidate) => candidate.id == selectedId,
    orElse: () => pipelines.first,
  );
}

/// The status filter the deals list shows. Open deals first, as the sales team works from them.
final _dealStatusFilterProvider = StateProvider.autoDispose<String?>((ref) => DealStatus.open);

/// Open, weighted and won totals for the pipeline. The server answers 422 when a pipeline holds several
/// currencies; that message is shown in place of the totals.
class _ForecastCard extends StatelessWidget {
  const _ForecastCard({required this.forecast});

  final AsyncValue<CachedResult<Forecast>> forecast;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return forecast.when(
      loading: () => const Padding(
        padding: EdgeInsets.all(12),
        child: LinearProgressIndicator(),
      ),
      error: (error, _) => Padding(
        padding: const EdgeInsets.all(12),
        child: Text(ApiFailure.from(error).message, key: const Key('forecast-error')),
      ),
      data: (result) {
        final figures = result.data;
        final winRate = figures.winRatePercent;
        return Card(
          key: const Key('forecast-card'),
          margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Forecast (${figures.currency})', style: theme.textTheme.titleMedium),
                const SizedBox(height: 6),
                Text(
                  'Open: ${figures.openDeals} deals, ${formatMoney(figures.openAmount, figures.currency)}',
                  key: const Key('forecast-open'),
                ),
                Text(
                  'Weighted: ${formatMoney(figures.weightedOpenAmount, figures.currency)}',
                  key: const Key('forecast-weighted'),
                ),
                Text(
                  'Won: ${figures.wonDeals} deals, ${formatMoney(figures.wonAmount, figures.currency)} · '
                  'Win rate: ${winRate == null ? '-' : '${winRate.toStringAsFixed(0)}%'}',
                  key: const Key('forecast-won'),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _DealTile extends StatelessWidget {
  const _DealTile({required this.deal, required this.pipeline});

  final Deal deal;
  final Pipeline pipeline;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      key: Key('deal-${deal.id}'),
      title: Text(deal.title),
      subtitle: Text('${pipeline.stageName(deal.stageKey)} · ${deal.status}'),
      trailing: Text(formatMoney(deal.amount, deal.currency)),
      onTap: () => context.push('/deals/${deal.id}'),
    );
  }
}

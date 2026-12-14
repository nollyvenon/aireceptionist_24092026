import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/pipeline/data/pipeline_repository.dart';
import 'package:voicedesk_mobile/features/pipeline/domain/pipeline_models.dart';

final pipelineRepositoryProvider = Provider<PipelineRepository>(
  (ref) => PipelineRepository(ref.watch(crmHttpProvider)),
);

final pipelinesProvider = FutureProvider.autoDispose<List<Pipeline>>(
  (ref) => ref.watch(pipelineRepositoryProvider).listPipelines(),
);

/// The pipeline the screen is showing. Null means the first pipeline is used.
final selectedPipelineIdProvider =
    StateProvider.autoDispose<String?>((ref) => null);

final pipelineBoardProvider =
    FutureProvider.autoDispose.family<PipelineBoard, String>(
  (ref, pipelineId) =>
      ref.watch(pipelineRepositoryProvider).loadBoard(pipelineId),
);

import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';

/// Pipelines and deals. Reads are cached for offline use; every change goes straight to the server.
class DealsRepository {
  DealsRepository({required ApiClient api, required CachedReader reader})
      : _api = api,
        _reader = reader;

  final ApiClient _api;
  final CachedReader _reader;

  Future<CachedResult<List<Pipeline>>> listPipelines() {
    return _reader.read(
      key: cacheKey('/v1/pipelines'),
      fetch: () async => (await _api.get<Object?>('/v1/pipelines')).data,
      parse: (json) {
        if (json is! List) {
          throw const FormatException('Pipeline list is not a list');
        }
        return json.map((item) => Pipeline.fromJson(asJsonMap(item))).toList(growable: false);
      },
    );
  }

  Future<Pipeline> createPipeline(String name) {
    return guardedCall(() async {
      final response = await _api.post<Object?>('/v1/pipelines', data: {'name': name});
      return Pipeline.fromJson(asJsonMap(response.data));
    });
  }

  Future<CachedResult<Page<Deal>>> listDeals({
    required int page,
    required int pageSize,
    String? pipelineId,
    String? status,
  }) {
    final query = <String, dynamic>{
      'page': page,
      'page_size': pageSize,
      'pipeline_id': pipelineId,
      'status': status,
    };
    return _reader.read(
      key: cacheKey('/v1/deals', query),
      fetch: () async => (await _api.get<Object?>('/v1/deals', queryParameters: _withoutNulls(query))).data,
      parse: (json) => Page.fromJson(json, Deal.fromJson),
    );
  }

  Future<CachedResult<Deal>> getDeal(String id) {
    return _reader.read(
      key: cacheKey('/v1/deals/$id'),
      fetch: () async => (await _api.get<Object?>('/v1/deals/$id')).data,
      parse: (json) => Deal.fromJson(asJsonMap(json)),
    );
  }

  Future<CachedResult<Forecast>> getForecast(String pipelineId) {
    return _reader.read(
      key: cacheKey('/v1/deals/forecast', {'pipeline_id': pipelineId}),
      fetch: () async => (await _api.get<Object?>(
        '/v1/deals/forecast',
        queryParameters: {'pipeline_id': pipelineId},
      ))
          .data,
      parse: (json) => Forecast.fromJson(asJsonMap(json)),
    );
  }

  Future<Deal> createDeal({
    required String pipelineId,
    required String title,
    required String currency,
    String? stageKey,
    double? amount,
    DateTime? expectedCloseDate,
  }) {
    return guardedCall(() async {
      final response = await _api.post<Object?>(
        '/v1/deals',
        data: {
          'pipeline_id': pipelineId,
          'title': title,
          'currency': currency,
          if (stageKey != null) 'stage_key': stageKey,
          if (amount != null) 'amount': amount,
          if (expectedCloseDate != null) 'expected_close_date': _dateOnly(expectedCloseDate),
        },
      );
      return Deal.fromJson(asJsonMap(response.data));
    });
  }

  Future<Deal> moveStage(String id, String stageKey) {
    return _dealAction(() => _api.post<Object?>('/v1/deals/$id/stage', data: {'stage_key': stageKey}));
  }

  Future<Deal> markWon(String id) {
    return _dealAction(() => _api.post<Object?>('/v1/deals/$id/won'));
  }

  Future<Deal> markLost(String id, String reason) {
    return _dealAction(() => _api.post<Object?>('/v1/deals/$id/lost', data: {'reason': reason}));
  }

  Future<void> deleteDeal(String id) {
    return guardedCall(() async {
      await _api.delete<Object?>('/v1/deals/$id');
    });
  }

  Future<Deal> _dealAction(Future<Response<Object?>> Function() request) {
    return guardedCall(() async {
      final response = await request();
      return Deal.fromJson(asJsonMap(response.data));
    });
  }
}

String _dateOnly(DateTime value) {
  final local = value.toLocal();
  return '${local.year.toString().padLeft(4, '0')}-${local.month.toString().padLeft(2, '0')}-${local.day.toString().padLeft(2, '0')}';
}

Map<String, dynamic> _withoutNulls(Map<String, dynamic> source) {
  return {for (final entry in source.entries) if (entry.value != null) entry.key: entry.value};
}

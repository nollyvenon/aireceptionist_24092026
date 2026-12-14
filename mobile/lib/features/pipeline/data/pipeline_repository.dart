import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/pipeline/domain/pipeline_models.dart';

class PipelineRepository {
  PipelineRepository(this._http);

  final CrmHttp _http;

  Future<List<Pipeline>> listPipelines() async {
    return crmItems(await _http.get('/v1/pipelines'))
        .map(Pipeline.fromJson)
        .toList();
  }

  /// Creates the default sales pipeline, as the web page does when no pipeline exists.
  Future<Pipeline> createSalesPipeline() async {
    final data = await _http.post('/v1/pipelines', body: {'name': 'Sales'});
    return Pipeline.fromJson(crmMap(data));
  }

  /// Open deals and the forecast for one pipeline, loaded together.
  Future<PipelineBoard> loadBoard(String pipelineId) async {
    final results = await Future.wait([
      _http.get('/v1/deals', query: {
        'pipeline_id': pipelineId,
        'status': 'open',
        'page_size': 100
      }),
      _http.get('/v1/deals/forecast', query: {'pipeline_id': pipelineId}),
    ]);
    final deals =
        crmItems(crmMap(results[0])['items']).map(Deal.fromJson).toList();
    return PipelineBoard(
        deals: deals, forecast: PipelineForecast.fromJson(crmMap(results[1])));
  }

  Future<Deal> createDeal(
      {required String pipelineId,
      required String title,
      String? amount}) async {
    final data = await _http.post(
      '/v1/deals',
      body: {
        'pipeline_id': pipelineId,
        'title': title,
        if (amount != null && amount.isNotEmpty) 'amount': amount,
      },
    );
    return Deal.fromJson(crmMap(data));
  }

  Future<Deal> moveDeal(
      {required String dealId, required String stageKey}) async {
    final data = await _http
        .post('/v1/deals/$dealId/stage', body: {'stage_key': stageKey});
    return Deal.fromJson(crmMap(data));
  }

  Future<void> deleteDeal(String dealId) async {
    await _http.delete('/v1/deals/$dealId');
  }

  Future<Deal> markWon(String dealId) async {
    return Deal.fromJson(crmMap(await _http.post('/v1/deals/$dealId/won')));
  }

  Future<Deal> markLost(
      {required String dealId, required String reason}) async {
    final data =
        await _http.post('/v1/deals/$dealId/lost', body: {'reason': reason});
    return Deal.fromJson(crmMap(data));
  }
}

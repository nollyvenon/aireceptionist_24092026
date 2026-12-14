import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

String _isoDay(DateTime day) =>
    '${day.year.toString().padLeft(4, '0')}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

class CampaignsRepository {
  CampaignsRepository(this._http);

  final CrmHttp _http;

  Future<CampaignPage> list() async {
    return CampaignPage.fromJson(
        crmMap(await _http.get('/v1/campaigns', query: {'page_size': 100})));
  }

  Future<Campaign> create(CampaignDraft draft) async {
    return Campaign.fromJson(
        crmMap(await _http.post('/v1/campaigns', body: draft.toJson())));
  }

  /// Writes an AI draft. Nothing is sent from it; the person reviews the text before saving.
  Future<AiCampaignDraft> draftWithAi(
      {required String brief, required String channel}) async {
    final data = await _http.post('/v1/campaigns/drafts',
        body: {'brief': brief, 'channel': channel});
    return AiCampaignDraft.fromJson(crmMap(data));
  }

  Future<CampaignAudience> audience(String campaignId) async {
    return CampaignAudience.fromJson(
        crmMap(await _http.get('/v1/campaigns/$campaignId/audience')));
  }

  Future<Campaign> schedule(String campaignId) async {
    return Campaign.fromJson(crmMap(await _http.post(
        '/v1/campaigns/$campaignId/schedule',
        body: <String, dynamic>{})));
  }

  Future<Campaign> pause(String campaignId) async {
    return Campaign.fromJson(
        crmMap(await _http.post('/v1/campaigns/$campaignId/pause')));
  }

  Future<Campaign> resume(String campaignId) async {
    return Campaign.fromJson(
        crmMap(await _http.post('/v1/campaigns/$campaignId/resume')));
  }

  Future<Campaign> cancel(String campaignId) async {
    return Campaign.fromJson(
        crmMap(await _http.post('/v1/campaigns/$campaignId/cancel')));
  }

  Future<List<CampaignCalendarItem>> calendar(
      {required DateTime start, required DateTime end}) async {
    final data = crmMap(
      await _http.get('/v1/campaigns/calendar',
          query: {'start': _isoDay(start), 'end': _isoDay(end)}),
    );
    return crmItems(data['items']).map(CampaignCalendarItem.fromJson).toList();
  }
}

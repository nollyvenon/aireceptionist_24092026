import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';

/// Lead reads (cached for offline use) and lead changes (never queued offline).
class LeadsRepository {
  LeadsRepository({required ApiClient api, required CachedReader reader})
      : _api = api,
        _reader = reader;

  final ApiClient _api;
  final CachedReader _reader;

  Future<CachedResult<Page<Lead>>> listLeads({
    required int page,
    required int pageSize,
    String? status,
    String? search,
  }) {
    final query = <String, dynamic>{'page': page, 'page_size': pageSize, 'status': status, 'search': search};
    return _reader.read(
      key: cacheKey('/v1/leads', query),
      fetch: () async => (await _api.get<Object?>('/v1/leads', queryParameters: _withoutNulls(query))).data,
      parse: (json) => Page.fromJson(json, Lead.fromJson),
    );
  }

  Future<CachedResult<Lead>> getLead(String id) {
    return _reader.read(
      key: cacheKey('/v1/leads/$id'),
      fetch: () async => (await _api.get<Object?>('/v1/leads/$id')).data,
      parse: (json) => Lead.fromJson(asJsonMap(json)),
    );
  }

  Future<Lead> createLead(LeadDraft draft) {
    return guardedCall(() async {
      final response = await _api.post<Object?>('/v1/leads', data: draft.toJson());
      return Lead.fromJson(asJsonMap(response.data));
    });
  }

  /// Changes the status, and sets or clears the manual score override. Pass [clearOverride] to remove it.
  Future<Lead> updateLead(
    String id, {
    String? status,
    int? scoreOverride,
    bool clearOverride = false,
  }) {
    return guardedCall(() async {
      final body = <String, dynamic>{
        if (status != null) 'status': status,
        if (scoreOverride != null) 'score_override': scoreOverride,
        if (clearOverride) 'score_override': null,
      };
      final response = await _api.patch<Object?>('/v1/leads/$id', data: body);
      return Lead.fromJson(asJsonMap(response.data));
    });
  }

  /// Converts a lead into a contact. The backend returns the lead with its contact id.
  Future<String> convertLead(String id) {
    return guardedCall(() async {
      final response = await _api.post<Object?>('/v1/leads/$id/convert');
      return readString(asJsonMap(response.data), 'contact_id');
    });
  }

  Future<void> deleteLead(String id) {
    return guardedCall(() async {
      await _api.delete<Object?>('/v1/leads/$id');
    });
  }
}

Map<String, dynamic> _withoutNulls(Map<String, dynamic> source) {
  return {for (final entry in source.entries) if (entry.value != null) entry.key: entry.value};
}

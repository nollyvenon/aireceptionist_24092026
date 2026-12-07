import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';

/// Calls and outbound calling. Reads are cached for offline use; starting a call is never queued.
class CallsRepository {
  CallsRepository({required ApiClient api, required CachedReader reader})
      : _api = api,
        _reader = reader;

  final ApiClient _api;
  final CachedReader _reader;

  Future<CachedResult<Page<Call>>> listCalls({
    required int page,
    required int pageSize,
    String? status,
  }) {
    final query = <String, dynamic>{'page': page, 'page_size': pageSize, 'status': status};
    return _reader.read(
      key: cacheKey('/v1/calls', query),
      fetch: () async => (await _api.get<Object?>('/v1/calls', queryParameters: _withoutNulls(query))).data,
      parse: (json) => Page.fromJson(json, Call.fromJson),
    );
  }

  Future<CachedResult<Call>> getCall(String id) {
    return _reader.read(
      key: cacheKey('/v1/calls/$id'),
      fetch: () async => (await _api.get<Object?>('/v1/calls/$id')).data,
      parse: (json) => Call.fromJson(asJsonMap(json)),
    );
  }

  /// Places an outbound call. The backend checks consent, business hours and capacity before dialling.
  Future<Call> startOutbound({
    required String contactId,
    required String phoneNumberId,
    required String purpose,
  }) {
    return guardedCall(() async {
      final response = await _api.post<Object?>(
        '/v1/calls/outbound',
        data: {'contact_id': contactId, 'phone_number_id': phoneNumberId, 'purpose': purpose},
      );
      return Call.fromJson(asJsonMap(response.data));
    });
  }

  Future<CachedResult<List<PhoneNumber>>> listPhoneNumbers() {
    return _reader.read(
      key: cacheKey('/v1/phone-numbers'),
      fetch: () async => (await _api.get<Object?>('/v1/phone-numbers')).data,
      parse: (json) {
        final items = asJsonMap(json)['items'];
        if (items is! List) {
          throw const FormatException('Phone number list has no items');
        }
        return items.map((item) => PhoneNumber.fromJson(asJsonMap(item))).toList(growable: false);
      },
    );
  }
}

Map<String, dynamic> _withoutNulls(Map<String, dynamic> source) {
  return {for (final entry in source.entries) if (entry.value != null) entry.key: entry.value};
}

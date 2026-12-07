import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';

/// Talks to the copilot and to the records it works from, through the shared API client.
class CopilotRepository {
  CopilotRepository(this._dio);

  final Dio _dio;

  Future<NextActionsResult> leadNextActions(String leadId) =>
      _guard(() => _dio.post<dynamic>('/v1/copilot/leads/$leadId/next-actions'), (data) => NextActionsResult.fromJson(readMap(data)));

  Future<NextActionsResult> dealNextActions(String dealId) =>
      _guard(() => _dio.post<dynamic>('/v1/copilot/deals/$dealId/next-actions'), (data) => NextActionsResult.fromJson(readMap(data)));

  Future<CallSummaryResult> callSummary(String callId) =>
      _guard(() => _dio.post<dynamic>('/v1/copilot/calls/$callId/summary'), (data) => CallSummaryResult.fromJson(readMap(data)));

  Future<ReplyDraftResult> replyDraft(String conversationId) => _guard(
        () => _dio.post<dynamic>('/v1/copilot/conversations/$conversationId/reply-draft'),
        (data) => ReplyDraftResult.fromJson(readMap(data)),
      );

  Future<List<CopilotItem>> leads() => _guard(
        () => _dio.get<dynamic>('/v1/leads', queryParameters: {'page_size': 20}),
        (data) => _items(data, (item) => CopilotItem(
              id: readString(item, 'id'),
              title: _joinName(item['first_name'], item['last_name'], fallback: 'Lead'),
              subtitle: 'Score ${item['effective_score'] ?? 0}',
            )),
      );

  Future<List<CopilotItem>> deals() => _guard(
        () => _dio.get<dynamic>('/v1/deals', queryParameters: {'status': 'open', 'page_size': 20}),
        (data) => _items(data, (item) => CopilotItem(
              id: readString(item, 'id'),
              title: readString(item, 'title'),
              subtitle: item['amount'] == null ? 'No amount' : '${item['amount']} ${item['currency'] ?? ''}'.trim(),
            )),
      );

  Future<List<CopilotItem>> calls() => _guard(
        () => _dio.get<dynamic>('/v1/calls', queryParameters: {'page': 1, 'page_size': 20}),
        (data) => _items(data, (item) => CopilotItem(
              id: readString(item, 'id'),
              title: '${readString(item, 'from_number')} to ${readString(item, 'to_number')}',
              subtitle: '${readString(item, 'status')} · ${item['duration_seconds'] ?? 0}s',
            )),
      );

  Future<List<CopilotItem>> conversations() => _guard(
        () => _dio.get<dynamic>('/v1/conversations', queryParameters: {'page_size': 20}),
        (data) => _items(data, (item) => CopilotItem(
              id: readString(item, 'id'),
              title: readString(item, 'contact_name'),
              subtitle: readString(item, 'channel'),
            )),
      );

  Future<T> _guard<T>(Future<Response<dynamic>> Function() request, T Function(dynamic data) parse) async {
    try {
      final response = await request();
      return parse(response.data);
    } on DioException catch (error) {
      throw CopilotException(_detailOf(error));
    }
  }

  List<CopilotItem> _items(dynamic data, CopilotItem Function(Map<String, dynamic> item) build) {
    final items = readList(readMap(data), 'items');
    return items.map((item) => build(readMap(item))).toList(growable: false);
  }

  static String _joinName(dynamic first, dynamic last, {required String fallback}) {
    final name = [first, last].whereType<String>().where((part) => part.isNotEmpty).join(' ');
    return name.isEmpty ? fallback : name;
  }

  static String _detailOf(DioException error) {
    final data = error.response?.data;
    if (data is Map && data['detail'] is String) return data['detail'] as String;
    return 'The copilot is unavailable right now. Check your connection and try again.';
  }
}

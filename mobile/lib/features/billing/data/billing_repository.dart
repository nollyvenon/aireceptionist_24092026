import 'package:dio/dio.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_models.dart';

/// Performs a GET against the API and returns the raw response. Injectable so tests need no network.
typedef BillingGet = Future<Response<dynamic>> Function(String path);

const String _loadFailed = 'Billing could not be loaded.';

/// A billing read that failed. The message is safe to show the user.
class BillingException implements Exception {
  const BillingException(this.message);

  final String message;

  @override
  String toString() => message;
}

class BillingRepository {
  BillingRepository({BillingGet? get}) : _get = get ?? _defaultGet;

  final BillingGet _get;

  static Future<Response<dynamic>> _defaultGet(String path) => ApiClient().get<dynamic>(path);

  /// Loads the workspace's subscription and this period's usage.
  Future<BillingSummary> fetchSummary() async {
    final subscription = await _fetchJson('/v1/billing/subscription');
    final usage = await _fetchJson('/v1/billing/usage');
    return BillingSummary(
      subscription: BillingSubscription.fromJson(subscription),
      usage: BillingUsage.fromJson(usage),
    );
  }

  Future<Map<String, dynamic>> _fetchJson(String path) async {
    try {
      final response = await _get(path);
      final data = response.data;
      if (data is Map<String, dynamic>) return data;
      throw const BillingException(_loadFailed);
    } on DioException catch (error) {
      throw BillingException(_reason(error));
    }
  }

  /// The server's own reason when it gave one, so the user sees why, otherwise a plain fallback.
  static String _reason(DioException error) {
    final data = error.response?.data;
    if (data is Map) {
      final detail = data['detail'];
      if (detail is String && detail.isNotEmpty) return detail;
    }
    return _loadFailed;
  }
}

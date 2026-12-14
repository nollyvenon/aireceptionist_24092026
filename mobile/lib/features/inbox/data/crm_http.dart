import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

/// Shared HTTP layer for the CRM features (inbox, pipeline, leads, tasks, companies, campaigns, team).
///
/// By default it uses the same Dio as ApiClient, so the base URL, timeouts and session token are
/// shared and there is one HTTP stack. A Dio passed in explicitly gets the session interceptors added.
const String kCrmUnreachable =
    'Could not reach the server. Check your connection and try again.';
const String kCrmUnexpected = 'The server returned an unexpected response.';
const String kCrmFailed = 'Something went wrong. Try again.';

/// A failure the screens can show. [message] is the server's own message when it gave one.
class CrmException implements Exception {
  const CrmException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// The JSON transport used by every CRM repository. Returns the decoded response body.
abstract class CrmHttp {
  Future<dynamic> get(String path, {Map<String, dynamic>? query});

  Future<dynamic> post(String path, {Object? body});

  Future<dynamic> patch(String path, {Object? body});

  Future<dynamic> delete(String path);
}

final crmHttpProvider = Provider<CrmHttp>((ref) => DioCrmHttp());

class DioCrmHttp implements CrmHttp {
  DioCrmHttp({Dio? dio, ApiClient? session})
      : _session = session ?? ApiClient(),
        _dio = dio ?? (session ?? ApiClient()).http {
    if (dio != null) {
      _attachSessionInterceptors(dio);
    }
  }

  final Dio _dio;
  final ApiClient _session;

  void _attachSessionInterceptors(Dio dio) {
    dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) async {
          final token = await _session.getToken();
          if (token != null) {
            options.headers['Authorization'] = 'Bearer $token';
          }
          handler.next(options);
        },
        onError: (error, handler) async {
          if (error.response?.statusCode == 401) {
            await _session.clearToken();
          }
          handler.next(error);
        },
      ),
    );
  }

  @override
  Future<dynamic> get(String path, {Map<String, dynamic>? query}) =>
      _run(() => _dio.get<dynamic>(path, queryParameters: query));

  @override
  Future<dynamic> post(String path, {Object? body}) =>
      _run(() => _dio.post<dynamic>(path, data: body));

  @override
  Future<dynamic> patch(String path, {Object? body}) =>
      _run(() => _dio.patch<dynamic>(path, data: body));

  @override
  Future<dynamic> delete(String path) => _run(() => _dio.delete<dynamic>(path));

  Future<dynamic> _run(Future<Response<dynamic>> Function() request) async {
    try {
      final response = await request();
      return response.data;
    } on DioException catch (error) {
      throw CrmException(crmMessageForDioError(error));
    }
  }
}

/// No response means the server was never reached. Otherwise the server's `detail` is shown.
String crmMessageForDioError(DioException error) {
  if (error.response == null) {
    return kCrmUnreachable;
  }
  return crmServerMessage(error.response?.data);
}

/// Reads FastAPI's `detail`, which is a string for HTTP errors and a list of field errors for validation.
String crmServerMessage(Object? data) {
  if (data is Map) {
    final detail = data['detail'];
    if (detail is String && detail.trim().isNotEmpty) {
      return detail;
    }
    if (detail is List) {
      final messages = detail
          .whereType<Map>()
          .map((item) => item['msg'])
          .whereType<String>()
          .where((text) => text.trim().isNotEmpty)
          .toList();
      if (messages.isNotEmpty) {
        return messages.join('. ');
      }
    }
  }
  return kCrmFailed;
}

/// The text a screen shows for any error raised by a CRM provider.
String crmErrorText(Object error) {
  if (error is CrmException) {
    return error.message;
  }
  return kCrmFailed;
}

Map<String, dynamic> crmMap(Object? data) {
  if (data is Map<String, dynamic>) {
    return data;
  }
  throw const CrmException(kCrmUnexpected);
}

List<Map<String, dynamic>> crmItems(Object? data) {
  if (data is List) {
    return data.whereType<Map<String, dynamic>>().toList();
  }
  throw const CrmException(kCrmUnexpected);
}

/// Stored timestamps are naive UTC. A value without an offset is read as UTC and shown in local time.
DateTime? crmDateTime(Object? value) {
  if (value is! String || value.isEmpty) {
    return null;
  }
  final hasZone =
      value.endsWith('Z') || RegExp(r'[+-]\d{2}:?\d{2}$').hasMatch(value);
  final parsed = DateTime.tryParse(hasZone ? value : '${value}Z');
  return parsed?.toLocal();
}

String? crmText(Object? value) => value?.toString();

int crmInt(Object? value) => value is num ? value.toInt() : 0;

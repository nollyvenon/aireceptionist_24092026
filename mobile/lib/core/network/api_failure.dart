import 'dart:io';

import 'package:dio/dio.dart';

/// What went wrong, in terms the screens can act on.
enum ApiFailureKind {
  /// The server could not be reached. Reads fall back to saved data; writes are refused.
  offline,
  /// The session is missing or expired. The app returns to sign-in.
  unauthorized,
  /// The signed-in role may not perform this action.
  forbidden,
  /// The record does not exist in this workspace.
  notFound,
  /// The feature is switched off for this workspace (the backend answers 404 "Not found").
  moduleDisabled,
  /// The request conflicts with the record's current state, for example a closed deal.
  conflict,
  /// The server rejected the input.
  validation,
  /// A dependency is not connected, for example the telephony provider.
  unavailable,
  /// The server failed. Its details are not shown.
  server,
  /// Anything else.
  unexpected,
}

/// A failure from the backend, already translated into a message that is safe to show.
class ApiFailure implements Exception {
  const ApiFailure({required this.kind, required this.message, this.statusCode});

  static const offlineMessage = "You're offline. Connect to the internet and try again.";
  static const unexpectedMessage = 'Something went wrong. Try again.';
  static const serverMessage = 'The server could not complete this request. Try again shortly.';
  static const moduleDisabledMessage = 'This feature is not turned on for your workspace.';

  final ApiFailureKind kind;
  final String message;
  final int? statusCode;

  bool get isOffline => kind == ApiFailureKind.offline;

  /// Maps any error thrown by a request to a failure. Server text is shown only when the server
  /// provided it as a string in `detail`; transport and exception text never reach the screen.
  factory ApiFailure.from(Object error) {
    if (error is ApiFailure) {
      return error;
    }
    if (error is DioException) {
      return _fromDio(error);
    }
    return const ApiFailure(kind: ApiFailureKind.unexpected, message: unexpectedMessage);
  }

  static ApiFailure _fromDio(DioException error) {
    return switch (error.type) {
      DioExceptionType.connectionError ||
      DioExceptionType.connectionTimeout ||
      DioExceptionType.sendTimeout ||
      DioExceptionType.receiveTimeout =>
        const ApiFailure(kind: ApiFailureKind.offline, message: offlineMessage),
      DioExceptionType.unknown when error.error is SocketException =>
        const ApiFailure(kind: ApiFailureKind.offline, message: offlineMessage),
      DioExceptionType.badResponse => _fromResponse(error),
      DioExceptionType.unknown ||
      DioExceptionType.badCertificate ||
      DioExceptionType.cancel ||
      DioExceptionType.transformTimeout =>
        const ApiFailure(kind: ApiFailureKind.unexpected, message: unexpectedMessage),
    };
  }

  static ApiFailure _fromResponse(DioException error) {
    final status = error.response?.statusCode;
    final detail = _detailOf(error.response?.data);
    ApiFailure of(ApiFailureKind kind, String message) =>
        ApiFailure(kind: kind, message: message, statusCode: status);

    switch (status) {
      case 401:
        return of(ApiFailureKind.unauthorized, 'Your session has ended. Sign in again.');
      case 403:
        return of(ApiFailureKind.forbidden, detail ?? 'Your role does not allow this action.');
      case 404:
        if (detail == null || detail == 'Not found') {
          return of(ApiFailureKind.moduleDisabled, moduleDisabledMessage);
        }
        return of(ApiFailureKind.notFound, detail);
      case 409:
        return of(ApiFailureKind.conflict, detail ?? 'This action conflicts with the current record.');
      case 422:
        return of(ApiFailureKind.validation, _validationMessage(error.response?.data) ?? 'Check the highlighted fields.');
      case 503:
        return of(ApiFailureKind.unavailable, detail ?? 'This service is not available right now.');
    }
    if (status != null && status >= 500) {
      return of(ApiFailureKind.server, serverMessage);
    }
    return of(ApiFailureKind.unexpected, detail ?? unexpectedMessage);
  }

  static String? _detailOf(Object? data) {
    if (data is Map && data['detail'] is String) {
      final text = (data['detail'] as String).trim();
      return text.isEmpty ? null : text;
    }
    return null;
  }

  /// FastAPI reports validation as a list of `{loc, msg}`. Only the messages are shown.
  static String? _validationMessage(Object? data) {
    if (data is Map && data['detail'] is List) {
      final messages = <String>[];
      for (final item in data['detail'] as List) {
        if (item is Map && item['msg'] is String) {
          messages.add(item['msg'] as String);
        }
      }
      if (messages.isNotEmpty) {
        return messages.join('. ');
      }
    }
    return _detailOf(data);
  }

  @override
  String toString() => message;
}

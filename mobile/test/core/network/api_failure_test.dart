import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';

RequestOptions _request() => RequestOptions(path: '/v1/example');

DioException _status(int status, Object? body) {
  final request = _request();
  return DioException(
    requestOptions: request,
    type: DioExceptionType.badResponse,
    response: Response<Object?>(requestOptions: request, statusCode: status, data: body),
  );
}

void main() {
  group('ApiFailure.from', () {
    test('passes an existing failure through unchanged', () {
      const failure = ApiFailure(kind: ApiFailureKind.conflict, message: 'Already closed');

      expect(identical(ApiFailure.from(failure), failure), isTrue);
    });

    test('maps every transport timeout and connection error to offline', () {
      for (final type in [
        DioExceptionType.connectionError,
        DioExceptionType.connectionTimeout,
        DioExceptionType.sendTimeout,
        DioExceptionType.receiveTimeout,
      ]) {
        final failure = ApiFailure.from(DioException(requestOptions: _request(), type: type));

        expect(failure.isOffline, isTrue, reason: type.name);
        expect(failure.message, ApiFailure.offlineMessage);
      }
    });

    test('treats an unknown error caused by a socket failure as offline', () {
      final failure = ApiFailure.from(
        DioException(
          requestOptions: _request(),
          type: DioExceptionType.unknown,
          error: const SocketException('no route to host'),
        ),
      );

      expect(failure.kind, ApiFailureKind.offline);
    });

    test('treats other unknown, certificate, cancel and transform failures as unexpected', () {
      for (final type in [
        DioExceptionType.unknown,
        DioExceptionType.badCertificate,
        DioExceptionType.cancel,
        DioExceptionType.transformTimeout,
      ]) {
        final failure = ApiFailure.from(DioException(requestOptions: _request(), type: type));

        expect(failure.kind, ApiFailureKind.unexpected, reason: type.name);
        expect(failure.message, ApiFailure.unexpectedMessage);
      }
    });

    test('maps a non-Dio error to unexpected without exposing its text', () {
      final failure = ApiFailure.from(StateError('secret internal detail'));

      expect(failure.kind, ApiFailureKind.unexpected);
      expect(failure.message, isNot(contains('secret')));
    });

    test('maps 401 to unauthorized with the sign-in message', () {
      final failure = ApiFailure.from(_status(401, {'detail': 'Could not validate credentials'}));

      expect(failure.kind, ApiFailureKind.unauthorized);
      expect(failure.statusCode, 401);
      expect(failure.message, 'Your session has ended. Sign in again.');
    });

    test('shows the server detail for 403, or a default when there is none', () {
      expect(ApiFailure.from(_status(403, {'detail': 'Only owners may delete'})).message, 'Only owners may delete');
      expect(ApiFailure.from(_status(403, {'detail': '   '})).message, 'Your role does not allow this action.');
      expect(ApiFailure.from(_status(403, null)).kind, ApiFailureKind.forbidden);
    });

    test('maps a bare 404 to module disabled, and a 404 with a record detail to not found', () {
      expect(ApiFailure.from(_status(404, {'detail': 'Not found'})).kind, ApiFailureKind.moduleDisabled);
      expect(ApiFailure.from(_status(404, null)).message, ApiFailure.moduleDisabledMessage);

      final missing = ApiFailure.from(_status(404, {'detail': 'Lead not found'}));
      expect(missing.kind, ApiFailureKind.notFound);
      expect(missing.message, 'Lead not found');
    });

    test('maps 409 to conflict with the server detail or a default', () {
      expect(ApiFailure.from(_status(409, {'detail': 'Deal is closed'})).message, 'Deal is closed');
      expect(ApiFailure.from(_status(409, null)).message, 'This action conflicts with the current record.');
    });

    test('joins FastAPI validation messages and falls back to the detail string or a default', () {
      final list = ApiFailure.from(
        _status(422, {
          'detail': [
            {'loc': ['body', 'name'], 'msg': 'Field required'},
            {'loc': ['body', 'email'], 'msg': 'Invalid email'},
            'not a map',
          ],
        }),
      );
      expect(list.kind, ApiFailureKind.validation);
      expect(list.message, 'Field required. Invalid email');

      expect(ApiFailure.from(_status(422, {'detail': 'Amount must be positive'})).message, 'Amount must be positive');
      expect(ApiFailure.from(_status(422, {'detail': <Object>[]})).message, 'Check the highlighted fields.');
      expect(ApiFailure.from(_status(422, null)).message, 'Check the highlighted fields.');
    });

    test('maps 503 to unavailable with the server detail or a default', () {
      expect(ApiFailure.from(_status(503, {'detail': 'Telephony is not connected'})).kind, ApiFailureKind.unavailable);
      expect(
        ApiFailure.from(_status(503, {'detail': 'Telephony is not connected'})).message,
        'Telephony is not connected',
      );
      expect(ApiFailure.from(_status(503, null)).message, 'This service is not available right now.');
    });

    test('hides the details of server failures', () {
      final failure = ApiFailure.from(_status(500, {'detail': 'NullPointerException at line 4'}));

      expect(failure.kind, ApiFailureKind.server);
      expect(failure.message, ApiFailure.serverMessage);
      expect(failure.message, isNot(contains('NullPointer')));
    });

    test('shows the detail for other client errors and a default when there is none', () {
      expect(ApiFailure.from(_status(418, {'detail': 'Short and stout'})).message, 'Short and stout');
      expect(ApiFailure.from(_status(418, null)).message, ApiFailure.unexpectedMessage);
    });

    test('shows the default for a failure with no response at all', () {
      final failure = ApiFailure.from(DioException(requestOptions: _request(), type: DioExceptionType.badResponse));

      expect(failure.kind, ApiFailureKind.unexpected);
      expect(failure.message, ApiFailure.unexpectedMessage);
    });

    test('toString is the message', () {
      expect(const ApiFailure(kind: ApiFailureKind.server, message: 'Try later').toString(), 'Try later');
    });
  });

  group('guardedCall', () {
    test('returns the value when the request succeeds', () async {
      expect(await guardedCall(() async => 7), 7);
    });

    test('rethrows any error as an ApiFailure', () async {
      await expectLater(
        guardedCall<int>(() async => throw _status(409, {'detail': 'Closed'})),
        throwsA(isA<ApiFailure>().having((failure) => failure.message, 'message', 'Closed')),
      );
    });
  });
}

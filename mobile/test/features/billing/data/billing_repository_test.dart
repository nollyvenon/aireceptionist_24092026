import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_repository.dart';

Response<dynamic> _ok(String path, Object? data) => Response<dynamic>(
      requestOptions: RequestOptions(path: path),
      data: data,
      statusCode: 200,
    );

DioException _refused(String path, Object? data) => DioException(
      requestOptions: RequestOptions(path: path),
      type: DioExceptionType.badResponse,
      response: Response<dynamic>(
        requestOptions: RequestOptions(path: path),
        data: data,
        statusCode: 402,
      ),
    );

const _subscription = {'plan': 'professional', 'status': 'active', 'amount_monthly': 149};
const _usage = {'plan': 'professional', 'calls_this_month': 40, 'calls_limit': 3000};

void main() {
  test('loads the subscription, then the usage, and combines them into one summary', () async {
    final requested = <String>[];
    final repository = BillingRepository(
      get: (path) async {
        requested.add(path);
        return _ok(path, path.endsWith('subscription') ? _subscription : _usage);
      },
    );

    final summary = await repository.fetchSummary();

    expect(requested, ['/v1/billing/subscription', '/v1/billing/usage']);
    expect(summary.subscription.plan, 'professional');
    expect(summary.subscription.monthlyAmount, 149.0);
    expect(summary.usage.meters.first.used, 40.0);
    expect(summary.usage.meters.first.limit, 3000.0);
  });

  test('shows the reason the server gives when a read is refused', () async {
    final repository = BillingRepository(
      get: (path) async => throw _refused(path, {'detail': 'Your session has expired'}),
    );

    await expectLater(
      repository.fetchSummary(),
      throwsA(isA<BillingException>().having((e) => e.message, 'message', 'Your session has expired')),
    );
  });

  test('falls back to a plain message when the refusal carries no reason', () async {
    final repository = BillingRepository(
      get: (path) async => throw _refused(path, {'detail': ''}),
    );

    await expectLater(
      repository.fetchSummary(),
      throwsA(isA<BillingException>().having((e) => e.message, 'message', 'Billing could not be loaded.')),
    );
  });

  test('falls back to a plain message when the refusal body is not a map', () async {
    final repository = BillingRepository(
      get: (path) async => throw _refused(path, 'Bad Gateway'),
    );

    await expectLater(
      repository.fetchSummary(),
      throwsA(isA<BillingException>().having((e) => e.message, 'message', 'Billing could not be loaded.')),
    );
  });

  test('falls back to a plain message on a network failure with no response', () async {
    final repository = BillingRepository(
      get: (path) async => throw DioException(
        requestOptions: RequestOptions(path: path),
        type: DioExceptionType.connectionError,
      ),
    );

    await expectLater(
      repository.fetchSummary(),
      throwsA(isA<BillingException>().having((e) => e.message, 'message', 'Billing could not be loaded.')),
    );
  });

  test('treats a response body that is not an object as a failed load', () async {
    final repository = BillingRepository(
      get: (path) async => _ok(path, ['not', 'an', 'object']),
    );

    await expectLater(
      repository.fetchSummary(),
      throwsA(isA<BillingException>().having((e) => e.message, 'message', 'Billing could not be loaded.')),
    );
  });

  test('does not read the usage when the subscription cannot be loaded', () async {
    final requested = <String>[];
    final repository = BillingRepository(
      get: (path) async {
        requested.add(path);
        throw _refused(path, {'detail': 'Subscription not found'});
      },
    );

    await expectLater(repository.fetchSummary(), throwsA(isA<BillingException>()));
    expect(requested, ['/v1/billing/subscription']);
  });

  test('exposes the message as its string form', () {
    expect(const BillingException('Billing is off').toString(), 'Billing is off');
  });
}

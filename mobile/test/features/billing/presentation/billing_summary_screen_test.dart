import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/intl.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_models.dart';
import 'package:voicedesk_mobile/features/billing/data/billing_repository.dart';
import 'package:voicedesk_mobile/features/billing/presentation/providers/billing_providers.dart';
import 'package:voicedesk_mobile/features/billing/presentation/screens/billing_summary_screen.dart';

const _renewalIso = '2026-12-31T12:00:00';

final _renewalText = DateFormat.yMMMd().format(parseServerDate(_renewalIso)!);

const _professional = {
  'plan': 'professional',
  'status': 'active',
  'billing_cycle_end': _renewalIso,
  'amount_monthly': 149,
  'cancel_at_period_end': false,
};

const _usage = {
  'plan': 'professional',
  'period_end': _renewalIso,
  'calls_this_month': 40,
  'calls_limit': 3000,
  'minutes_this_month': 12.5,
  'minutes_limit': 12000,
  'seats_used': 2,
  'seats_limit': 10,
  'sms_sent': 0,
  'sms_limit': 500,
  'storage_gb': 0.5,
  'storage_limit': 10,
};

Response<dynamic> _ok(String path, Object? data) => Response<dynamic>(
      requestOptions: RequestOptions(path: path),
      data: data,
      statusCode: 200,
    );

/// A repository whose reads return the given bodies, keyed by path.
BillingRepository _repository(Map<String, Object?> bodies) {
  return BillingRepository(get: (path) async => _ok(path, bodies[path]));
}

Widget _app(BillingRepository repository) {
  return ProviderScope(
    overrides: [billingRepositoryProvider.overrideWithValue(repository)],
    child: const MaterialApp(home: BillingSummaryScreen()),
  );
}

void _tallSurface(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 2400);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
}

void main() {
  testWidgets('shows a progress indicator while the summary loads', (tester) async {
    final pending = Completer<Response<dynamic>>();
    final repository = BillingRepository(get: (path) => pending.future);

    await tester.pumpWidget(_app(repository));

    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    pending.complete(_ok('/v1/billing/subscription', _professional));
  });

  testWidgets('shows the paid plan with its price, renewal and usage meters', (tester) async {
    _tallSurface(tester);
    await tester.pumpWidget(_app(_repository({
      '/v1/billing/subscription': _professional,
      '/v1/billing/usage': _usage,
    })));
    await tester.pumpAndSettle();

    expect(find.text('Current plan'), findsOneWidget);
    expect(find.text('Professional'), findsOneWidget);
    expect(find.text(r'$149.00 per month'), findsOneWidget);
    expect(find.text('Renews on $_renewalText'), findsOneWidget);
    expect(find.text('40 of 3000'), findsOneWidget);
    expect(find.text('12.5 of 12000'), findsOneWidget);
    expect(find.text('2 of 10'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNWidgets(5));
    expect(find.textContaining('billing page on the web dashboard'), findsOneWidget);
  });

  testWidgets('shows the free starter plan without a price or renewal', (tester) async {
    _tallSurface(tester);
    await tester.pumpWidget(_app(_repository({
      '/v1/billing/subscription': {'plan': 'starter', 'status': 'cancelled'},
      '/v1/billing/usage': {'plan': 'starter', 'calls_this_month': 3, 'calls_limit': 500},
    })));
    await tester.pumpAndSettle();

    expect(find.text('Starter'), findsOneWidget);
    expect(find.text('Free plan'), findsOneWidget);
    expect(find.textContaining('per month'), findsNothing);
    expect(find.textContaining('Renews on'), findsNothing);
  });

  testWidgets('says a scheduled cancellation ends on the date, not renews', (tester) async {
    _tallSurface(tester);
    await tester.pumpWidget(_app(_repository({
      '/v1/billing/subscription': {..._professional, 'cancel_at_period_end': true},
      '/v1/billing/usage': _usage,
    })));
    await tester.pumpAndSettle();

    expect(find.text('Ends on $_renewalText'), findsOneWidget);
    expect(find.textContaining('Renews on'), findsNothing);
  });

  testWidgets('reads a meter with no cap as unlimited', (tester) async {
    _tallSurface(tester);
    await tester.pumpWidget(_app(_repository({
      '/v1/billing/subscription': _professional,
      '/v1/billing/usage': {..._usage, 'calls_limit': null},
    })));
    await tester.pumpAndSettle();

    expect(find.text('40 · unlimited'), findsOneWidget);
  });

  testWidgets('shows the server reason and loads again when the user tries again', (tester) async {
    _tallSurface(tester);
    var attempts = 0;
    final repository = BillingRepository(get: (path) async {
      attempts++;
      if (attempts == 1) {
        throw DioException(
          requestOptions: RequestOptions(path: path),
          type: DioExceptionType.badResponse,
          response: Response<dynamic>(
            requestOptions: RequestOptions(path: path),
            data: {'detail': 'Your session has expired'},
            statusCode: 401,
          ),
        );
      }
      return _ok(path, path.endsWith('subscription') ? _professional : _usage);
    });

    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    expect(find.text('Your session has expired'), findsOneWidget);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Professional'), findsOneWidget);
    expect(attempts, 3);
  });

  testWidgets('shows a plain message for an error that is not a billing error', (tester) async {
    final repository = BillingRepository(get: (path) async => throw StateError('unexpected'));

    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    expect(find.text('Billing could not be loaded.'), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
  });
}

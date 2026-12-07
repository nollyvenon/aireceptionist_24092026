import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';
import 'package:voicedesk_mobile/main.dart';

import '../test/support/fakes.dart';

const _email = 'ada@example.com';
const _password = 'correct-horse-battery';

const _user = {
  'id': 'u-1',
  'email': _email,
  'role': 'manager',
  'is_active': true,
  'first_name': 'Ada',
  'last_name': 'Lovelace',
};

const _overview = {
  'total_calls': 10,
  'answered_calls': 7,
  'missed_calls': 3,
  'answer_rate': '70.00',
  'appointments_booked': 2,
  'qualified_leads': 4,
  'conversion_rate': '20.00',
  'period_days': 30,
};

const _call = {
  'id': 'c-1',
  'from_number': '+15550100',
  'to_number': '+15550199',
  'direction': 'inbound',
  'status': 'completed',
  'duration_seconds': 60,
  'appointment_scheduled': false,
  'transcript': null,
  'summary': null,
  'sentiment': null,
  'lead_score': null,
  'started_at': '2026-12-04T09:30:00Z',
  'ended_at': '2026-12-04T09:31:00Z',
  'created_at': '2026-12-04T09:29:50Z',
};

/// A stand-in for the backend. It issues a token only for the right password and answers every other
/// route only when the request carries that token, the way the real API does.
FakeAdapter _backend() {
  return FakeAdapter((options) {
    final path = options.path;
    if (path == '/v1/auth/login' && options.method == 'POST') {
      final body = options.data as Map<dynamic, dynamic>;
      if (body['email'] == _email && body['password'] == _password) {
        return jsonReply({'access_token': 'access-1', 'refresh_token': 'refresh-1'});
      }
      return jsonReply({'detail': 'Invalid email or password'}, status: 401);
    }
    if (options.headers['Authorization'] != 'Bearer access-1') {
      return jsonReply({'detail': 'Not authenticated'}, status: 401);
    }
    if (path == '/v1/auth/me') {
      return jsonReply(_user);
    }
    if (path == '/v1/analytics/overview') {
      return jsonReply(_overview);
    }
    if (path == '/v1/conversations') {
      return jsonReply({'total': 0, 'page': 1, 'page_size': 20, 'items': <Object>[]});
    }
    if (path == '/v1/calls') {
      return jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_call]});
    }
    if (path == '/v1/auth/logout') {
      return ResponseBody.fromString('', 204);
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('signs in, shows the dashboard, opens calls and signs out', (tester) async {
    final store = MemorySessionStore();
    final adapter = _backend();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          apiClientProvider.overrideWithValue(apiFor(adapter, store: store)),
          readCacheProvider.overrideWithValue(MemoryReadCache()),
          sessionStoreProvider.overrideWithValue(store),
        ],
        child: const MyApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Sign In'), findsOneWidget);

    await tester.enterText(find.byType(TextFormField).at(0), _email);
    await tester.enterText(find.byType(TextFormField).at(1), _password);
    await tester.tap(find.text('Sign In'));
    await tester.pumpAndSettle();

    expect(tester.widget<Text>(find.byKey(const Key('kpi-total-calls'))).data, '10');

    await tester.tap(find.text('Calls'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('call-c-1')), findsOneWidget);

    // The section opens on top of Home, so its back button returns to the bottom bar.
    await tester.tap(find.byTooltip('Back'));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Settings'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Logout'));
    await tester.tap(find.text('Logout'));
    await tester.pumpAndSettle();

    expect(find.text('Sign In'), findsOneWidget);
    expect(store.values.containsKey(SessionKeys.accessToken), isFalse);
  });
}

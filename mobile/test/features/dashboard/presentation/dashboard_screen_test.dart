import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/app/providers/session_providers.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/auth/data/app_user.dart';
import 'package:voicedesk_mobile/features/dashboard/presentation/screens/dashboard_screen.dart';

import '../../../support/fakes.dart';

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

const _user = CachedResult<AppUser>(
  data: AppUser(
    id: 'u-1',
    email: 'ada@example.com',
    role: AppRole.manager,
    isActive: true,
    firstName: 'Ada',
    lastName: 'Lovelace',
  ),
);

GoRouter _router() {
  Widget stub(String label) => Text(label);
  return GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const DashboardScreen()),
      GoRoute(path: '/settings/notifications', builder: (context, state) => stub('Push settings')),
      GoRoute(path: '/deals', builder: (context, state) => stub('Deals list')),
      GoRoute(path: '/calls', builder: (context, state) => stub('Calls list')),
      GoRoute(path: '/inbox', builder: (context, state) => stub('Inbox list')),
      GoRoute(path: '/leads', builder: (context, state) => stub('Leads list')),
      GoRoute(path: '/settings', builder: (context, state) => stub('Settings')),
    ],
  );
}

Widget _app(ApiClient api, {MemoryReadCache? cache}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
      currentUserProvider.overrideWith((ref) => Future.value(_user)),
    ],
    child: MaterialApp.router(routerConfig: _router()),
  );
}

FakeAdapter _server({int unread = 3, bool overviewFails = false}) {
  return FakeAdapter((options) {
    if (options.path == '/v1/analytics/overview') {
      return overviewFails ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(_overview);
    }
    if (options.path == '/v1/conversations') {
      return jsonReply({'total': unread, 'page': 1, 'page_size': 20, 'items': <Object>[]});
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

String _valueOf(WidgetTester tester, Key key) => tester.widget<Text>(find.byKey(key)).data ?? '';

void main() {
  group('DashboardScreen', () {
    testWidgets('greets the user and shows the period figures and the unread count', (tester) async {
      await tester.pumpWidget(_app(apiFor(_server())));
      await tester.pumpAndSettle();

      expect(find.text('Welcome back, Ada Lovelace'), findsOneWidget);
      expect(_valueOf(tester, const Key('kpi-total-calls')), '10');
      expect(_valueOf(tester, const Key('kpi-appointments')), '2');
      expect(_valueOf(tester, const Key('kpi-qualified-leads')), '4');
      expect(find.text('70%'), findsOneWidget);
      expect(find.text('20% conversion'), findsOneWidget);
      expect(find.text('3'), findsOneWidget);
    });

    testWidgets('opens push settings from the notifications bell', (tester) async {
      await tester.pumpWidget(_app(apiFor(_server())));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('open-notifications')));
      await tester.pumpAndSettle();

      expect(find.text('Push settings'), findsOneWidget);
    });

    testWidgets('opens a workspace section from its quick link', (tester) async {
      await tester.pumpWidget(_app(apiFor(_server())));
      await tester.pumpAndSettle();

      // The quick links sit below the fold, and the list builds them only once they scroll into view.
      await tester.scrollUntilVisible(
        find.text('Deals'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.tap(find.text('Deals'));
      await tester.pumpAndSettle();

      expect(find.text('Deals list'), findsOneWidget);
    });

    testWidgets('switches tabs from the bottom navigation', (tester) async {
      await tester.pumpWidget(_app(apiFor(_server())));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Calls'));
      await tester.pumpAndSettle();

      expect(find.text('Calls list'), findsOneWidget);
    });

    testWidgets('shows the failure with a retry when the figures cannot load', (tester) async {
      final adapter = _server(overviewFails: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('dashboard-error')), findsOneWidget);
      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(adapter.requests.where((request) => request.path == '/v1/analytics/overview'), hasLength(2));
    });

    testWidgets('shows the saved figures with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter((options) {
        if (!online) {
          return unreachable(options);
        }
        return options.path == '/v1/analytics/overview' ? jsonReply(_overview) : jsonReply({'total': 0, 'page': 1, 'page_size': 20, 'items': <Object>[]});
      });
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(_valueOf(tester, const Key('kpi-total-calls')), '10');
    });
  });
}

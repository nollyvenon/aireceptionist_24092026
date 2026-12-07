import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/start_call_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _number(String id, String number, {bool active = true}) {
  return {'id': id, 'number': number, 'is_active': active, 'country': 'US'};
}

Map<String, dynamic> _callJson(String id) {
  return {
    'id': id,
    'from_number': '+15550100',
    'to_number': '+15550123',
    'direction': 'outbound',
    'status': 'queued',
    'duration_seconds': 0,
    'appointment_scheduled': false,
    'transcript': null,
    'summary': null,
    'sentiment': null,
    'lead_score': null,
    'started_at': null,
    'ended_at': null,
    'created_at': '2026-12-04T09:30:00Z',
  };
}

ResponseBody _callReply(
  RequestOptions options, {
  required List<Map<String, dynamic>> numbers,
  bool contactsFail = false,
  bool callRefused = false,
}) {
  final path = options.path;
  if (options.method == 'GET' && path == '/v1/phone-numbers') {
    return jsonReply({'items': numbers});
  }
  if (options.method == 'GET' && path == '/v1/contacts') {
    if (contactsFail) {
      return jsonReply({'detail': 'boom'}, status: 500);
    }
    final matches = options.queryParameters['search'] == 'gr';
    final items = matches
        ? [
            {
              'id': 'ct-1',
              'first_name': 'Grace',
              'last_name': 'Hopper',
              'phone': '+15550123',
              'email': null,
            },
          ]
        : <Map<String, dynamic>>[];
    return jsonReply({'total': items.length, 'page': 1, 'page_size': 20, 'items': items});
  }
  if (options.method == 'POST' && path == '/v1/calls/outbound') {
    return callRefused
        ? jsonReply({'detail': 'This contact has opted out of calls.'}, status: 409)
        : jsonReply(_callJson('call-9'), status: 201);
  }
  return jsonReply({'detail': 'unexpected'}, status: 500);
}

FakeAdapter _callServer({
  List<Map<String, dynamic>>? numbers,
  bool contactsFail = false,
  bool callRefused = false,
}) {
  final phoneNumbers = numbers ??
      [
        _number('pn-1', '+15550100'),
        _number('pn-2', '+15550101', active: false),
      ];
  return FakeAdapter(
    (options) => _callReply(
      options,
      numbers: phoneNumbers,
      contactsFail: contactsFail,
      callRefused: callRefused,
    ),
  );
}

Widget _app(ApiClient api) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => const StartCallScreen()),
      GoRoute(path: '/calls/:id', builder: (context, state) => Text('Call ${state.pathParameters['id']}')),
    ],
  );
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(MemoryReadCache()),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

Future<void> _tapInPage(WidgetTester tester, Key key) async {
  await tester.ensureVisible(find.byKey(key));
  await tester.tap(find.byKey(key));
  await tester.pumpAndSettle();
}

/// Types into the contact search and lets the debounce fire, so the search is sent.
Future<void> _search(WidgetTester tester, String text) async {
  await tester.enterText(find.byKey(const Key('contact-search')), text);
  await tester.pump(const Duration(milliseconds: 400));
  await tester.pumpAndSettle();
}

Future<void> _pickGrace(WidgetTester tester) async {
  await _search(tester, 'gr');
  await tester.tap(find.byKey(const Key('contact-result-ct-1')));
  await tester.pumpAndSettle();
}

List<RequestOptions> _posts(FakeAdapter adapter) {
  return adapter.requests.where((request) => request.method == 'POST' && request.path == '/v1/calls/outbound').toList();
}

List<RequestOptions> _contactSearches(FakeAdapter adapter) {
  return adapter.requests.where((request) => request.path == '/v1/contacts').toList();
}

/// A snackbar message, so the same text in the form does not count as a match.
Finder _snack(String text) {
  return find.descendant(of: find.byType(SnackBar), matching: find.text(text));
}

void main() {
  group('StartCallScreen', () {
    testWidgets('offers only the active numbers and starts with the first one', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('+15550100'), findsOneWidget);
      expect(find.text('+15550101'), findsNothing);
    });

    testWidgets('says so when no active number is set up', (tester) async {
      final adapter = _callServer(numbers: [_number('pn-2', '+15550101', active: false)]);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text('No active phone number is set up for this workspace.'), findsOneWidget);
    });

    testWidgets('finds contacts once two characters are typed', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _search(tester, 'gr');

      expect(find.byKey(const Key('contact-result-ct-1')), findsOneWidget);
      expect(_contactSearches(adapter).single.queryParameters['search'], 'gr');
    });

    testWidgets('does not search for a single character', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _search(tester, 'g');

      expect(_contactSearches(adapter), isEmpty);
    });

    testWidgets('says when no contact matches the search', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _search(tester, 'zz');

      expect(find.text('No contacts match "zz".'), findsOneWidget);
    });

    testWidgets('shows the failure when the search cannot run', (tester) async {
      final adapter = _callServer(contactsFail: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _search(tester, 'gr');

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);
    });

    testWidgets('selects a contact and lets the user choose another', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _pickGrace(tester);
      expect(find.byKey(const Key('selected-contact')), findsOneWidget);
      expect(find.byKey(const Key('contact-search')), findsNothing);

      await tester.tap(find.byTooltip('Choose another contact'));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('contact-search')), findsOneWidget);
      expect(find.byKey(const Key('selected-contact')), findsNothing);
    });

    testWidgets('asks for a contact before placing the call', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _tapInPage(tester, const Key('place-call-button'));

      expect(_snack('Choose a contact to call.'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('asks for a purpose of at least three characters', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _pickGrace(tester);
      await tester.enterText(find.byKey(const Key('purpose-field')), 'Hi');
      await _tapInPage(tester, const Key('place-call-button'));

      expect(find.text('Describe the purpose in at least 3 characters'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('places the call from the first active number and opens it', (tester) async {
      final adapter = _callServer();
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _pickGrace(tester);
      await tester.enterText(find.byKey(const Key('purpose-field')), 'Confirm the demo');
      await _tapInPage(tester, const Key('place-call-button'));

      expect(_posts(adapter).single.data, {
        'contact_id': 'ct-1',
        'phone_number_id': 'pn-1',
        'purpose': 'Confirm the demo',
      });
      expect(find.text('Call call-9'), findsOneWidget);
    });

    testWidgets('asks the user to set up a number before placing a call', (tester) async {
      final adapter = _callServer(numbers: []);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _pickGrace(tester);
      await _tapInPage(tester, const Key('place-call-button'));

      expect(_snack('Set up a phone number before placing a call.'), findsOneWidget);
      expect(_posts(adapter), isEmpty);
    });

    testWidgets('shows the reason when the server will not place the call', (tester) async {
      final adapter = _callServer(callRefused: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await _pickGrace(tester);
      await tester.enterText(find.byKey(const Key('purpose-field')), 'Confirm the demo');
      await _tapInPage(tester, const Key('place-call-button'));

      expect(_snack('This contact has opted out of calls.'), findsOneWidget);
    });
  });
}

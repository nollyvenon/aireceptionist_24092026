import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/call_detail_screen.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _callJson({
  String direction = 'outbound',
  String status = 'completed',
  double? leadScore = 72.4,
  String? summary = 'Booked a demo',
  String? transcript = 'Hello, this is Ada.',
  String? sentiment = 'positive',
}) {
  return {
    'id': 'call-1',
    'from_number': '+15550100',
    'to_number': '+15550199',
    'direction': direction,
    'status': status,
    'duration_seconds': 125,
    'appointment_scheduled': true,
    'transcript': transcript,
    'summary': summary,
    'sentiment': sentiment,
    'lead_score': leadScore,
    'started_at': '2026-12-04T09:30:00Z',
    'ended_at': '2026-12-04T09:32:05Z',
    'created_at': '2026-12-04T09:29:50Z',
  };
}

FakeAdapter _callServer(Map<String, dynamic> call, {bool detailFails = false}) {
  return FakeAdapter((options) {
    if (options.method == 'GET' && options.path == '/v1/calls/call-1') {
      return detailFails ? jsonReply({'detail': 'boom'}, status: 500) : jsonReply(call);
    }
    return jsonReply({'detail': 'unexpected'}, status: 500);
  });
}

Widget _app(ApiClient api, {MemoryReadCache? cache}) {
  return ProviderScope(
    overrides: [
      apiClientProvider.overrideWithValue(api),
      readCacheProvider.overrideWithValue(cache ?? MemoryReadCache()),
    ],
    child: const MaterialApp(home: CallDetailScreen(callId: 'call-1')),
  );
}

List<RequestOptions> _gets(FakeAdapter adapter) {
  return adapter.requests.where((request) => request.method == 'GET' && request.path == '/v1/calls/call-1').toList();
}

void main() {
  group('CallDetailScreen', () {
    testWidgets('shows an outbound call with its figures, summary and transcript', (tester) async {
      final adapter = _callServer(_callJson());
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(tester.widget<Text>(find.byKey(const Key('call-number'))).data, '+15550199');
      expect(tester.widget<Text>(find.byKey(const Key('call-status'))).data, 'Outbound · Completed');
      expect(find.text('2:05'), findsOneWidget);
      expect(find.text('72'), findsOneWidget);
      expect(find.text('Yes'), findsOneWidget);
      expect(find.text('Positive'), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const Key('call-summary'))).data, 'Booked a demo');
      expect(tester.widget<SelectableText>(find.byKey(const Key('call-transcript'))).data, 'Hello, this is Ada.');
    });

    testWidgets('shows the caller of an inbound call and says what is not there yet', (tester) async {
      final adapter = _callServer(
        _callJson(direction: 'inbound', leadScore: null, summary: null, transcript: null, sentiment: null),
      );
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(tester.widget<Text>(find.byKey(const Key('call-number'))).data, '+15550100');
      expect(tester.widget<Text>(find.byKey(const Key('call-status'))).data, 'Inbound · Completed');
      expect(tester.widget<Text>(find.byKey(const Key('call-summary'))).data, 'No summary yet.');
      expect(tester.widget<SelectableText>(find.byKey(const Key('call-transcript'))).data, 'No transcript yet.');
    });

    testWidgets('refresh asks the server for the call again', (tester) async {
      final adapter = _callServer(_callJson());
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('refresh-call')));
      await tester.pumpAndSettle();

      expect(_gets(adapter), hasLength(2));
    });

    testWidgets('shows the failure with a retry when the call cannot load', (tester) async {
      final adapter = _callServer(_callJson(), detailFails: true);
      await tester.pumpWidget(_app(apiFor(adapter)));
      await tester.pumpAndSettle();

      expect(find.text(ApiFailure.serverMessage), findsOneWidget);

      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();

      expect(_gets(adapter), hasLength(2));
    });

    testWidgets('shows the saved call with an offline notice when the server cannot be reached', (tester) async {
      final cache = MemoryReadCache();
      var online = true;
      final adapter = FakeAdapter((options) {
        if (!online) {
          return unreachable(options);
        }
        return jsonReply(_callJson());
      });
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      online = false;
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(_app(apiFor(adapter), cache: cache));
      await tester.pumpAndSettle();

      expect(find.byKey(const Key('offline-banner')), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const Key('call-number'))).data, '+15550199');
    });
  });
}

import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';
import 'package:voicedesk_mobile/features/calls/data/calls_repository.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _callJson({String id = 'call-1', String direction = 'inbound', String status = 'completed'}) {
  return {
    'id': id,
    'from_number': '+15550001',
    'to_number': '+15550002',
    'direction': direction,
    'status': status,
    'duration_seconds': 65,
    'appointment_scheduled': true,
    'transcript': 'Hello',
    'summary': null,
    'sentiment': 'positive',
    'lead_score': '42.50',
    'started_at': '2026-12-04T09:30:00',
    'ended_at': null,
    'created_at': '2026-12-04T09:30:00Z',
  };
}

Map<String, dynamic> _page(List<Map<String, dynamic>> items) {
  return {'total': items.length, 'page': 1, 'page_size': 20, 'items': items};
}

CallsRepository _repository(FakeAdapter adapter, {MemoryReadCache? cache}) {
  return CallsRepository(api: apiFor(adapter), reader: CachedReader(cache: cache ?? MemoryReadCache()));
}

void main() {
  group('CallsRepository', () {
    test('listCalls sends the page and no filter that was not chosen', () async {
      final adapter = FakeAdapter((_) => jsonReply(_page([_callJson()])));

      final result = await _repository(adapter).listCalls(page: 1, pageSize: 20);

      expect(adapter.requests.single.path, '/v1/calls');
      expect(adapter.requests.single.queryParameters, {'page': 1, 'page_size': 20});
      expect(result.data.items.single.id, 'call-1');
      expect(result.fromCache, isFalse);
      expect(result.savedAt, isNotNull);
    });

    test('listCalls passes the status filter when one is chosen', () async {
      final adapter = FakeAdapter((_) => jsonReply(_page([])));

      await _repository(adapter).listCalls(page: 2, pageSize: 20, status: 'missed');

      expect(adapter.requests.single.queryParameters, {'page': 2, 'page_size': 20, 'status': 'missed'});
    });

    test('listCalls shows the saved copy when the server cannot be reached', () async {
      var online = true;
      final cache = MemoryReadCache();
      final adapter = FakeAdapter(
        (options) => online ? jsonReply(_page([_callJson()])) : unreachable(options),
      );
      final repository = _repository(adapter, cache: cache);
      await repository.listCalls(page: 1, pageSize: 20);
      online = false;

      final result = await repository.listCalls(page: 1, pageSize: 20);

      expect(result.fromCache, isTrue);
      expect(result.data.items.single.id, 'call-1');
    });

    test('getCall parses one call and reports its direction', () async {
      final adapter = FakeAdapter((_) => jsonReply(_callJson(id: 'call-7', direction: 'outbound')));

      final result = await _repository(adapter).getCall('call-7');

      expect(adapter.requests.single.path, '/v1/calls/call-7');
      expect(result.data.isOutbound, isTrue);
      expect(result.data.counterpartNumber, '+15550002');
      expect(result.data.leadScore, 42.5);
      expect(result.data.appointmentScheduled, isTrue);
    });

    test('startOutbound posts the contact, number and purpose and returns the new call', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply(_callJson(direction: 'outbound', status: 'ringing'), status: 201),
      );

      final call = await _repository(adapter).startOutbound(
        contactId: 'c-1',
        phoneNumberId: 'p-1',
        purpose: 'follow_up',
      );

      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.path, '/v1/calls/outbound');
      expect(adapter.requests.single.data, {'contact_id': 'c-1', 'phone_number_id': 'p-1', 'purpose': 'follow_up'});
      expect(call.isLive, isTrue);
    });

    test('startOutbound surfaces a refusal such as missing consent', () async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'Contact has not consented to calls'}, status: 409));

      await expectLater(
        _repository(adapter).startOutbound(contactId: 'c-1', phoneNumberId: 'p-1', purpose: 'follow_up'),
        throwsA(
          isA<ApiFailure>()
              .having((failure) => failure.kind, 'kind', ApiFailureKind.conflict)
              .having((failure) => failure.message, 'message', 'Contact has not consented to calls'),
        ),
      );
    });

    test('listPhoneNumbers parses the numbers and rejects a reply without items', () async {
      final ok = FakeAdapter(
        (_) => jsonReply({
          'items': [
            {'id': 'p-1', 'number': '+15550009', 'is_active': true, 'country': 'US'},
          ],
        }),
      );
      final numbers = await _repository(ok).listPhoneNumbers();

      expect(numbers.data.single.number, '+15550009');
      expect(numbers.data.single.country, 'US');
      expect(numbers.data.single.isActive, isTrue);

      final bad = FakeAdapter((_) => jsonReply({'total': 0}));
      await expectLater(_repository(bad).listPhoneNumbers(), throwsA(isA<FormatException>()));
    });

    test('a call that is still ringing is live, and a finished one is not', () {
      final ringing = Call.fromJson(_callJson(status: 'ringing'));
      final finished = Call.fromJson(_callJson());

      expect(ringing.isLive, isTrue);
      expect(finished.isLive, isFalse);
      expect(finished.counterpartNumber, '+15550001');
    });
  });
}

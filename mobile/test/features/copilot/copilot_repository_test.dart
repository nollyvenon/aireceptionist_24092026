import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/copilot/data/copilot_repository.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';

/// Test double for the HTTP layer: answers each request from a script and keeps every request it saw.
class ScriptedAdapter implements HttpClientAdapter {
  ScriptedAdapter(this._script);

  final ({int status, Object? body}) Function(RequestOptions options) _script;
  final List<RequestOptions> requests = [];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    requests.add(options);
    final reply = _script(options);
    return ResponseBody.fromString(
      jsonEncode(reply.body),
      reply.status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

const _base = 'http://test.local/api';

CopilotRepository _repository(ScriptedAdapter adapter) {
  final dio = Dio(BaseOptions(baseUrl: _base))..httpClientAdapter = adapter;
  return CopilotRepository(dio);
}

ScriptedAdapter _answering(Object? body, {int status = 200}) =>
    ScriptedAdapter((_) => (status: status, body: body));

void main() {
  group('next actions', () {
    test('posts to the lead route and reads the suggestions and note', () async {
      final adapter = _answering({
        'suggestions': [
          {'title': 'Call Ada', 'rationale': 'Asked for a quote.', 'channel': 'call'},
        ],
        'note': 'Check it first.',
      });

      final result = await _repository(adapter).leadNextActions('l1');

      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.uri.toString(), '$_base/v1/copilot/leads/l1/next-actions');
      expect(result.note, 'Check it first.');
      expect(result.suggestions.single.title, 'Call Ada');
      expect(result.suggestions.single.rationale, 'Asked for a quote.');
      expect(result.suggestions.single.channel, 'call');
    });

    test('posts to the deal route', () async {
      final adapter = _answering({'suggestions': <Object>[], 'note': 'n'});

      final result = await _repository(adapter).dealNextActions('d1');

      expect(adapter.requests.single.uri.toString(), '$_base/v1/copilot/deals/d1/next-actions');
      expect(result.suggestions, isEmpty);
    });
  });

  test('a call summary posts to the call route', () async {
    final adapter = _answering({'summary': 'A visit was requested.', 'note': 'Check it.'});

    final result = await _repository(adapter).callSummary('c1');

    expect(adapter.requests.single.uri.toString(), '$_base/v1/copilot/calls/c1/summary');
    expect(result.summary, 'A visit was requested.');
    expect(result.note, 'Check it.');
  });

  test('a reply draft posts to the conversation route and reads every field', () async {
    final adapter = _answering({'channel': 'email', 'subject': 'Your visit', 'body': 'Friday works.', 'note': 'Review.'});

    final result = await _repository(adapter).replyDraft('cv1');

    expect(adapter.requests.single.uri.toString(), '$_base/v1/copilot/conversations/cv1/reply-draft');
    expect(result.channel, 'email');
    expect(result.subject, 'Your visit');
    expect(result.body, 'Friday works.');
    expect(result.note, 'Review.');
  });

  test('a refusal carries the server reason to the screen', () async {
    final adapter = _answering({'detail': 'The copilot daily limit of 5 calls has been reached.'}, status: 429);

    await expectLater(
      _repository(adapter).leadNextActions('l1'),
      throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('daily limit of 5'))),
    );
  });

  test('a failure without a readable reason gets a plain message', () async {
    final adapter = _answering('<html>Bad gateway</html>', status: 502);

    await expectLater(
      _repository(adapter).callSummary('c1'),
      throwsA(
        isA<CopilotException>().having(
          (e) => e.message,
          'message',
          'The copilot is unavailable right now. Check your connection and try again.',
        ),
      ),
    );
  });

  test('a reply missing a field is reported instead of shown half-read', () async {
    final adapter = _answering({'suggestions': 'none', 'note': 'n'});

    await expectLater(
      _repository(adapter).leadNextActions('l1'),
      throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('"suggestions"'))),
    );
  });

  test('a reply with an unexpected shape is reported', () async {
    final adapter = _answering({'suggestions': ['not an object'], 'note': 'n'});

    await expectLater(
      _repository(adapter).leadNextActions('l1'),
      throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('unexpected shape'))),
    );
  });

  group('record lists', () {
    test('leads are listed with their name and score', () async {
      final adapter = _answering({
        'items': [
          {'id': 'l1', 'first_name': 'Ada', 'last_name': 'Lovelace', 'effective_score': 80},
          {'id': 'l2', 'first_name': null, 'last_name': null},
        ],
      });

      final items = await _repository(adapter).leads();

      expect(adapter.requests.single.queryParameters, {'page_size': 20});
      expect(items[0].id, 'l1');
      expect(items[0].title, 'Ada Lovelace');
      expect(items[0].subtitle, 'Score 80');
      expect(items[1].title, 'Lead');
      expect(items[1].subtitle, 'Score 0');
    });

    test('open deals show their amount in its currency, or say there is none', () async {
      final adapter = _answering({
        'items': [
          {'id': 'd1', 'title': 'Website', 'amount': '2500.00', 'currency': 'GBP'},
          {'id': 'd2', 'title': 'Retainer', 'amount': null, 'currency': 'GBP'},
          {'id': 'd3', 'title': 'Pilot', 'amount': '10.00'},
        ],
      });

      final items = await _repository(adapter).deals();

      expect(adapter.requests.single.queryParameters, {'status': 'open', 'page_size': 20});
      expect(items.map((item) => item.subtitle), ['2500.00 GBP', 'No amount', '10.00']);
    });

    test('calls are titled by their numbers and subtitled by status and length', () async {
      final adapter = _answering({
        'items': [
          {
            'id': 'c1',
            'from_number': '+447700900123',
            'to_number': '+442079460000',
            'status': 'completed',
            'duration_seconds': 95,
          },
          {'id': 'c2', 'from_number': '+1', 'to_number': '+2', 'status': 'missed', 'duration_seconds': null},
        ],
      });

      final items = await _repository(adapter).calls();

      expect(adapter.requests.single.queryParameters, {'page': 1, 'page_size': 20});
      expect(items[0].title, '+447700900123 to +442079460000');
      expect(items[0].subtitle, 'completed · 95s');
      expect(items[1].subtitle, 'missed · 0s');
    });

    test('conversations are titled by the contact and subtitled by channel', () async {
      final adapter = _answering({
        'items': [
          {'id': 'cv1', 'contact_name': 'Ada Lovelace', 'channel': 'sms'},
        ],
      });

      final items = await _repository(adapter).conversations();

      expect(adapter.requests.single.queryParameters, {'page_size': 20});
      expect(items.single.title, 'Ada Lovelace');
      expect(items.single.subtitle, 'sms');
    });

    test('a list without items is reported', () async {
      await expectLater(
        _repository(_answering({'data': <Object>[]})).leads(),
        throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('"items"'))),
      );
    });

    test('a list entry without an id is reported', () async {
      await expectLater(
        _repository(_answering({'items': [{'first_name': 'Ada'}]})).leads(),
        throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('"id"'))),
      );
    });

    test('a list entry that is not an object is reported', () async {
      await expectLater(
        _repository(_answering({'items': ['x']})).conversations(),
        throwsA(isA<CopilotException>().having((e) => e.message, 'message', contains('unexpected shape'))),
      );
    });
  });

  test('a copilot exception reads as its message', () {
    expect(const CopilotException('Try again.').toString(), 'Try again.');
  });
}

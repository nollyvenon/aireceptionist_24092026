import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/features/deals/data/deal.dart';
import 'package:voicedesk_mobile/features/deals/data/deals_repository.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _pipelineJson() {
  return {
    'id': 'pl-1',
    'name': 'Sales',
    'stages': [
      {'key': 'new', 'name': 'New', 'probability': 10},
      {'key': 'proposal', 'name': 'Proposal sent', 'probability': 50},
    ],
  };
}

Map<String, dynamic> _dealJson({String id = 'd-1', String status = 'open'}) {
  return {
    'id': id,
    'pipeline_id': 'pl-1',
    'title': 'Renewal',
    'stage_key': 'proposal',
    'currency': 'USD',
    'probability': 50,
    'status': status,
    'amount': '1200.00',
    'lost_reason': null,
    'contact_id': null,
    'company_id': null,
    'expected_close_date': '2026-12-31',
    'closed_at': null,
    'created_at': '2026-12-04T09:30:00Z',
    'stage_history': [
      {'stage_key': 'new', 'at': '2026-12-01T10:00:00Z'},
    ],
  };
}

DealsRepository _repository(FakeAdapter adapter, {MemoryReadCache? cache}) {
  return DealsRepository(api: apiFor(adapter), reader: CachedReader(cache: cache ?? MemoryReadCache()));
}

void main() {
  group('DealsRepository pipelines', () {
    test('listPipelines parses the pipeline list', () async {
      final adapter = FakeAdapter((_) => jsonReply([_pipelineJson()]));

      final result = await _repository(adapter).listPipelines();

      expect(adapter.requests.single.path, '/v1/pipelines');
      expect(result.data.single.name, 'Sales');
      expect(result.data.single.stages.last.probability, 50);
    });

    test('listPipelines rejects a reply that is not a list', () async {
      final adapter = FakeAdapter((_) => jsonReply({'items': <Object>[]}));

      await expectLater(_repository(adapter).listPipelines(), throwsA(isA<FormatException>()));
    });

    test('createPipeline posts the name and returns the pipeline', () async {
      final adapter = FakeAdapter((_) => jsonReply(_pipelineJson(), status: 201));

      final pipeline = await _repository(adapter).createPipeline('Sales');

      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.path, '/v1/pipelines');
      expect(adapter.requests.single.data, {'name': 'Sales'});
      expect(pipeline.id, 'pl-1');
    });
  });

  group('DealsRepository deals', () {
    test('listDeals sends the pipeline and status filters that are set', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_dealJson()]}),
      );

      final result = await _repository(adapter).listDeals(
        page: 1,
        pageSize: 20,
        pipelineId: 'pl-1',
        status: 'open',
      );

      expect(adapter.requests.single.queryParameters, {
        'page': 1,
        'page_size': 20,
        'pipeline_id': 'pl-1',
        'status': 'open',
      });
      expect(result.data.items.single.amount, 1200.0);
    });

    test('listDeals without filters sends only the paging', () async {
      final adapter = FakeAdapter((_) => jsonReply({'total': 0, 'page': 1, 'page_size': 20, 'items': <Object>[]}));

      await _repository(adapter).listDeals(page: 1, pageSize: 20);

      expect(adapter.requests.single.queryParameters, {'page': 1, 'page_size': 20});
    });

    test('getDeal parses the deal and its stage history', () async {
      final adapter = FakeAdapter((_) => jsonReply(_dealJson(id: 'd-9')));

      final result = await _repository(adapter).getDeal('d-9');

      expect(adapter.requests.single.path, '/v1/deals/d-9');
      expect(result.data.stageHistory.single['stage_key'], 'new');
      expect(result.data.expectedCloseDate, DateTime.parse('2026-12-31'));
      expect(result.data.isOpen, isTrue);
    });

    test('getForecast asks for the pipeline and parses the figures', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({
          'currency': 'USD',
          'open_deals': 3,
          'open_amount': '4500.00',
          'weighted_open_amount': '2100.00',
          'won_deals': 2,
          'won_amount': '3000.00',
          'lost_deals': 1,
          'win_rate_percent': '66.67',
        }),
      );

      final result = await _repository(adapter).getForecast('pl-1');

      expect(adapter.requests.single.path, '/v1/deals/forecast');
      expect(adapter.requests.single.queryParameters, {'pipeline_id': 'pl-1'});
      expect(result.data.openAmount, 4500);
      expect(result.data.winRatePercent, closeTo(66.67, 0.001));
    });

    test('createDeal sends the optional fields when they are given', () async {
      final adapter = FakeAdapter((_) => jsonReply(_dealJson(), status: 201));

      await _repository(adapter).createDeal(
        pipelineId: 'pl-1',
        title: 'Renewal',
        currency: 'USD',
        stageKey: 'proposal',
        amount: 1200.5,
        expectedCloseDate: DateTime(2026, 12, 31),
      );

      expect(adapter.requests.single.data, {
        'pipeline_id': 'pl-1',
        'title': 'Renewal',
        'currency': 'USD',
        'stage_key': 'proposal',
        'amount': 1200.5,
        'expected_close_date': '2026-12-31',
      });
    });

    test('createDeal sends only the required fields when nothing else is given', () async {
      final adapter = FakeAdapter((_) => jsonReply(_dealJson(), status: 201));

      await _repository(adapter).createDeal(pipelineId: 'pl-1', title: 'Renewal', currency: 'EUR');

      expect(adapter.requests.single.data, {'pipeline_id': 'pl-1', 'title': 'Renewal', 'currency': 'EUR'});
    });

    test('moveStage, markWon and markLost call their own endpoints', () async {
      final adapter = FakeAdapter((_) => jsonReply(_dealJson()));
      final repository = _repository(adapter);

      await repository.moveStage('d-1', 'proposal');
      await repository.markWon('d-1');
      await repository.markLost('d-1', 'Chose a competitor');

      expect(adapter.requests.map((request) => request.path).toList(), [
        '/v1/deals/d-1/stage',
        '/v1/deals/d-1/won',
        '/v1/deals/d-1/lost',
      ]);
      expect(adapter.requests[0].data, {'stage_key': 'proposal'});
      expect(adapter.requests[2].data, {'reason': 'Chose a competitor'});
    });

    test('a closed deal refuses another stage move with a conflict', () async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'Deal is closed'}, status: 409));

      await expectLater(
        _repository(adapter).moveStage('d-1', 'new'),
        throwsA(
          isA<ApiFailure>()
              .having((failure) => failure.kind, 'kind', ApiFailureKind.conflict)
              .having((failure) => failure.message, 'message', 'Deal is closed'),
        ),
      );
    });

    test('deleteDeal removes the deal by id', () async {
      final adapter = FakeAdapter((_) => ResponseBody.fromString('', 204));

      await _repository(adapter).deleteDeal('d-1');

      expect(adapter.requests.single.method, 'DELETE');
      expect(adapter.requests.single.path, '/v1/deals/d-1');
    });
  });

  group('Deal and pipeline models', () {
    test('a stage that was renamed or removed shows its key', () {
      final pipeline = Pipeline.fromJson(_pipelineJson());

      expect(pipeline.stageName('proposal'), 'Proposal sent');
      expect(pipeline.stageName('retired'), 'retired');
    });

    test('currency defaults to USD and a missing amount stays empty', () {
      final json = {..._dealJson(), 'currency': null, 'amount': null};

      final deal = Deal.fromJson(json);

      expect(deal.currency, 'USD');
      expect(deal.amount, isNull);
      expect(formatMoney(deal.amount, deal.currency), '-');
    });

    test('formats an amount with its currency code', () {
      expect(formatMoney(1200, 'USD'), 'USD 1200.00');
    });

    test('a won or lost deal is not open', () {
      expect(Deal.fromJson(_dealJson(status: 'won')).isOpen, isFalse);
      expect(Deal.fromJson(_dealJson(status: 'lost')).isOpen, isFalse);
    });

    test('a stage history and a close date that are absent come back empty', () {
      final deal = Deal.fromJson({
        ..._dealJson(),
        'stage_history': null,
        'expected_close_date': '',
      });

      expect(deal.stageHistory, isEmpty);
      expect(deal.expectedCloseDate, isNull);
    });
  });
}

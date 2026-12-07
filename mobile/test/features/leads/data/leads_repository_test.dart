import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';
import 'package:voicedesk_mobile/features/leads/data/leads_repository.dart';

import '../../../support/fakes.dart';

Map<String, dynamic> _leadJson({String id = 'lead-1', String? contactId}) {
  return {
    'id': id,
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'email': 'ada@example.com',
    'phone': null,
    'company_name': 'Analytical',
    'source': 'web',
    'status': 'new',
    'owner_id': null,
    'contact_id': contactId,
    'score': 60,
    'score_override': null,
    'effective_score': 60,
    'score_factors': [
      {'rule': 'has_email', 'points': 15},
    ],
    'created_at': '2026-12-04T09:30:00Z',
  };
}

LeadsRepository _repository(FakeAdapter adapter, {MemoryReadCache? cache}) {
  return LeadsRepository(api: apiFor(adapter), reader: CachedReader(cache: cache ?? MemoryReadCache()));
}

void main() {
  group('LeadsRepository reads', () {
    test('listLeads sends paging and the chosen status and search only', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_leadJson()]}),
      );

      final result = await _repository(adapter).listLeads(page: 1, pageSize: 20, status: 'new', search: 'ada');

      expect(adapter.requests.single.path, '/v1/leads');
      expect(adapter.requests.single.queryParameters, {'page': 1, 'page_size': 20, 'status': 'new', 'search': 'ada'});
      expect(result.data.items.single.fullName, 'Ada Lovelace');
    });

    test('listLeads without filters sends only the paging', () async {
      final adapter = FakeAdapter(
        (_) => jsonReply({'total': 0, 'page': 1, 'page_size': 20, 'items': <Object>[]}),
      );

      await _repository(adapter).listLeads(page: 1, pageSize: 20);

      expect(adapter.requests.single.queryParameters, {'page': 1, 'page_size': 20});
    });

    test('listLeads shows the saved copy offline', () async {
      var online = true;
      final cache = MemoryReadCache();
      final adapter = FakeAdapter(
        (options) => online
            ? jsonReply({'total': 1, 'page': 1, 'page_size': 20, 'items': [_leadJson()]})
            : unreachable(options),
      );
      final repository = _repository(adapter, cache: cache);
      await repository.listLeads(page: 1, pageSize: 20);
      online = false;

      final result = await repository.listLeads(page: 1, pageSize: 20);

      expect(result.fromCache, isTrue);
      expect(result.data.items.single.id, 'lead-1');
    });

    test('getLead parses one lead with its score factors', () async {
      final adapter = FakeAdapter((_) => jsonReply(_leadJson(id: 'lead-9', contactId: 'ct-1')));

      final result = await _repository(adapter).getLead('lead-9');

      expect(adapter.requests.single.path, '/v1/leads/lead-9');
      expect(result.data.scoreFactors.single.rule, 'has_email');
      expect(result.data.scoreFactors.single.points, 15);
      expect(result.data.isConverted, isTrue);
    });
  });

  group('LeadsRepository changes', () {
    test('createLead posts only the fields that have a value', () async {
      final adapter = FakeAdapter((_) => jsonReply(_leadJson(), status: 201));
      const draft = LeadDraft(firstName: 'Ada', email: 'ada@example.com', phone: '   ');

      final lead = await _repository(adapter).createLead(draft);

      expect(adapter.requests.single.method, 'POST');
      expect(adapter.requests.single.path, '/v1/leads');
      expect(adapter.requests.single.data, {'first_name': 'Ada', 'email': 'ada@example.com'});
      expect(lead.id, 'lead-1');
    });

    test('updateLead sends only the status when only the status changes', () async {
      final adapter = FakeAdapter((_) => jsonReply(_leadJson()));

      await _repository(adapter).updateLead('lead-1', status: 'qualified');

      expect(adapter.requests.single.method, 'PATCH');
      expect(adapter.requests.single.path, '/v1/leads/lead-1');
      expect(adapter.requests.single.data, {'status': 'qualified'});
    });

    test('updateLead sends a score override when one is set', () async {
      final adapter = FakeAdapter((_) => jsonReply(_leadJson()));

      await _repository(adapter).updateLead('lead-1', scoreOverride: 80);

      expect(adapter.requests.single.data, {'score_override': 80});
    });

    test('updateLead clears the override when asked to', () async {
      final adapter = FakeAdapter((_) => jsonReply(_leadJson()));

      await _repository(adapter).updateLead('lead-1', clearOverride: true);

      expect(adapter.requests.single.data, {'score_override': null});
    });

    test('convertLead returns the contact the lead became', () async {
      final adapter = FakeAdapter((_) => jsonReply({'contact_id': 'ct-42'}));

      final contactId = await _repository(adapter).convertLead('lead-1');

      expect(adapter.requests.single.path, '/v1/leads/lead-1/convert');
      expect(contactId, 'ct-42');
    });

    test('deleteLead removes the lead by id', () async {
      final adapter = FakeAdapter((_) => ResponseBody.fromString('', 204));

      await _repository(adapter).deleteLead('lead-1');

      expect(adapter.requests.single.method, 'DELETE');
      expect(adapter.requests.single.path, '/v1/leads/lead-1');
    });

    test('a missing lead is reported as not found with the server text', () async {
      final adapter = FakeAdapter((_) => jsonReply({'detail': 'Lead not found'}, status: 404));

      await expectLater(
        _repository(adapter).deleteLead('lead-404'),
        throwsA(
          isA<ApiFailure>()
              .having((failure) => failure.kind, 'kind', ApiFailureKind.notFound)
              .having((failure) => failure.message, 'message', 'Lead not found'),
        ),
      );
    });
  });

  group('Lead model', () {
    test('uses the first name alone when there is no last name', () {
      final lead = Lead.fromJson({..._leadJson(), 'last_name': null});

      expect(lead.fullName, 'Ada');
      expect(lead.isConverted, isFalse);
    });

    test('is converted when the status says so, even without a contact', () {
      final lead = Lead.fromJson({..._leadJson(), 'status': 'converted'});

      expect(lead.isConverted, isTrue);
    });

    test('keeps a blank last name out of the full name', () {
      final lead = Lead.fromJson({..._leadJson(), 'last_name': ''});

      expect(lead.fullName, 'Ada');
    });

    test('a draft leaves out blank optional fields', () {
      const draft = LeadDraft(firstName: 'Grace', lastName: ' ', companyName: 'Navy', source: 'referral');

      expect(draft.toJson(), {'first_name': 'Grace', 'company_name': 'Navy', 'source': 'referral'});
    });
  });
}

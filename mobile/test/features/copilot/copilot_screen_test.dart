import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/features/copilot/data/copilot_repository.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/providers/copilot_providers.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/screens/copilot_screen.dart';

const _lead = CopilotItem(id: 'l1', title: 'Ada Lovelace', subtitle: 'Score 80');
const _call = CopilotItem(id: 'c1', title: '+44 to +1', subtitle: 'completed · 95s');
const _conversation = CopilotItem(id: 'cv1', title: 'Grace Hopper', subtitle: 'email');

/// Replaces the network with scripted answers and records which record each request asked about.
class _FakeRepository extends CopilotRepository {
  _FakeRepository({this.nextActionsError}) : super(Dio());

  final CopilotException? nextActionsError;
  final List<String> asked = [];

  @override
  Future<NextActionsResult> leadNextActions(String leadId) async {
    asked.add('lead:$leadId');
    if (nextActionsError != null) throw nextActionsError!;
    return const NextActionsResult(
      suggestions: [
        CopilotSuggestion(title: 'Email Ada the quote', rationale: 'Asked by email.', channel: 'email'),
        CopilotSuggestion(title: 'Odd channel', rationale: 'Unknown channel.', channel: 'pigeon'),
      ],
      note: 'Check before you act.',
    );
  }

  @override
  Future<NextActionsResult> dealNextActions(String dealId) async {
    asked.add('deal:$dealId');
    return const NextActionsResult(suggestions: [], note: 'n');
  }

  @override
  Future<CallSummaryResult> callSummary(String callId) async {
    asked.add('call:$callId');
    return const CallSummaryResult(summary: 'The caller wants a visit.', note: 'Check the call.');
  }

  @override
  Future<ReplyDraftResult> replyDraft(String conversationId) async {
    asked.add('draft:$conversationId');
    return const ReplyDraftResult(channel: 'email', subject: 'Your visit', body: 'Friday works.', note: 'Review it.');
  }
}

/// Every request fails with a generic error, which the tile must present as a plain message.
class _BrokenRepository extends CopilotRepository {
  _BrokenRepository() : super(Dio());

  @override
  Future<NextActionsResult> leadNextActions(String leadId) => Future.error(StateError('socket closed'));
}

Widget _app(CopilotRepository repository, {List<Override> extra = const []}) {
  return ProviderScope(
    overrides: [
      copilotRepositoryProvider.overrideWithValue(repository),
      copilotLeadsProvider.overrideWith((ref) => Future.value([_lead])),
      copilotDealsProvider.overrideWith((ref) => Future.value(const <CopilotItem>[])),
      copilotCallsProvider.overrideWith((ref) => Future.value([_call])),
      copilotConversationsProvider.overrideWith((ref) => Future.value([_conversation])),
      ...extra,
    ],
    child: const MaterialApp(home: CopilotScreen()),
  );
}

void main() {
  testWidgets('a lead gets suggestions with their channels and the AI note', (tester) async {
    final repository = _FakeRepository();
    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    expect(find.text('Ada Lovelace'), findsWidgets);
    await tester.tap(find.text('Suggest next steps').first);
    await tester.pumpAndSettle();

    expect(repository.asked, ['lead:l1']);
    expect(find.text('Email Ada the quote'), findsOneWidget);
    expect(find.text('EMAIL'), findsOneWidget);
    expect(find.text('Asked by email.'), findsOneWidget);
    expect(find.text('NO CHANNEL'), findsOneWidget);
    expect(find.text('Check before you act.'), findsOneWidget);
  });

  testWidgets('a refused request shows the server reason and can be retried', (tester) async {
    final repository = _FakeRepository(nextActionsError: const CopilotException('Copilot is off for this workspace.'));
    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Suggest next steps').first);
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('copilot-error')), findsOneWidget);
    expect(find.text('Copilot is off for this workspace.'), findsOneWidget);
    expect(find.text('Suggest next steps'), findsWidgets);
  });

  testWidgets('an unexpected failure shows a plain message', (tester) async {
    await tester.pumpWidget(_app(_BrokenRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Suggest next steps').first);
    await tester.pumpAndSettle();

    expect(find.text('The copilot could not respond. Try again later.'), findsOneWidget);
  });

  testWidgets('a call is summarized from the calls tab', (tester) async {
    final repository = _FakeRepository();
    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Calls'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Summarize call'));
    await tester.pumpAndSettle();

    expect(repository.asked, ['call:c1']);
    expect(find.text('The caller wants a visit.'), findsOneWidget);
    expect(find.text('Check the call.'), findsOneWidget);
  });

  testWidgets('an email draft from the inbox tab shows its subject and body', (tester) async {
    final repository = _FakeRepository();
    await tester.pumpWidget(_app(repository));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Inbox'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Draft a reply'));
    await tester.pumpAndSettle();

    expect(repository.asked, ['draft:cv1']);
    expect(find.text('Subject: Your visit'), findsOneWidget);
    expect(find.text('Friday works.'), findsOneWidget);
  });

  testWidgets('an empty list of open deals says so', (tester) async {
    await tester.pumpWidget(_app(_FakeRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Deals'));
    await tester.pumpAndSettle();

    expect(find.text('No open deals.'), findsOneWidget);
  });

  testWidgets('an empty list of leads says there are no leads', (tester) async {
    await tester.pumpWidget(_app(
      _FakeRepository(),
      extra: [copilotLeadsProvider.overrideWith((ref) => Future.value(const <CopilotItem>[]))],
    ));
    await tester.pumpAndSettle();

    expect(find.text('No leads yet.'), findsOneWidget);
  });

  testWidgets('an empty conversation list says so', (tester) async {
    await tester.pumpWidget(_app(
      _FakeRepository(),
      extra: [copilotConversationsProvider.overrideWith((ref) => Future.value(const <CopilotItem>[]))],
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Inbox'));
    await tester.pumpAndSettle();

    expect(find.text('No conversations yet.'), findsOneWidget);
  });

  testWidgets('a list that fails to load says so', (tester) async {
    await tester.pumpWidget(_app(
      _FakeRepository(),
      extra: [copilotLeadsProvider.overrideWith((ref) => Future<List<CopilotItem>>.error(StateError('down')))],
    ));
    await tester.pumpAndSettle();

    expect(find.text('Your records could not be loaded. Try again later.'), findsOneWidget);
  });

  testWidgets('a list that is still loading shows progress', (tester) async {
    final pending = Completer<List<CopilotItem>>();
    await tester.pumpWidget(_app(
      _FakeRepository(),
      extra: [copilotLeadsProvider.overrideWith((ref) => pending.future)],
    ));
    await tester.pump();

    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    pending.complete(const <CopilotItem>[]);
    await tester.pumpAndSettle();
  });
}

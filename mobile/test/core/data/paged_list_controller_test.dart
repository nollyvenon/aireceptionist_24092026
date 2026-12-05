import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/data/paged_list_controller.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';

typedef _Fetch = Future<CachedResult<Page<String>>> Function(int page, Map<String, String?> filters);

class _Controller extends PagedListController<String> {
  _Controller(this._fetch, {super.filters = const {}});

  final _Fetch _fetch;

  @override
  Future<CachedResult<Page<String>>> fetchPage({
    required int page,
    required Map<String, String?> filters,
  }) {
    return _fetch(page, filters);
  }
}

CachedResult<Page<String>> _page(int number, List<String> items, {int total = 3, bool fromCache = false}) {
  return CachedResult<Page<String>>(
    data: Page<String>(total: total, page: number, pageSize: 2, items: items),
    fromCache: fromCache,
    savedAt: fromCache ? DateTime.utc(2026, 12, 1) : null,
  );
}

void main() {
  group('PagedListController', () {
    test('loads the first page and reports that more exist', () async {
      final controller = _Controller((page, filters) async => _page(page, ['a', 'b']));

      await controller.loadFirstPage();

      expect(controller.state.items, ['a', 'b']);
      expect(controller.state.loadedPage, 1);
      expect(controller.state.hasMore, isTrue);
      expect(controller.state.isLoading, isFalse);
      expect(controller.state.hasLoaded, isTrue);
    });

    test('appends the next page when more exist', () async {
      final controller = _Controller((page, filters) async => page == 1 ? _page(1, ['a', 'b']) : _page(2, ['c']));
      await controller.loadFirstPage();

      await controller.loadMore();

      expect(controller.state.items, ['a', 'b', 'c']);
      expect(controller.state.hasMore, isFalse);
      expect(controller.state.loadedPage, 2);
    });

    test('does not request another page when the server reported none left', () async {
      var requests = 0;
      final controller = _Controller((page, filters) async {
        requests++;
        return _page(page, ['a'], total: 1);
      });
      await controller.loadFirstPage();

      await controller.loadMore();

      expect(requests, 1);
    });

    test('replaces the filters and clears the old items before loading again', () async {
      Map<String, String?>? seen;
      final controller = _Controller(
        (page, filters) async {
          seen = filters;
          return _page(page, ['x'], total: 1);
        },
        filters: {'status': 'open'},
      );
      await controller.loadFirstPage();

      await controller.setFilters({'status': 'closed'});

      expect(seen, {'status': 'closed'});
      expect(controller.state.items, ['x']);
      expect(controller.state.filters, {'status': 'closed'});
    });

    test('refresh reloads the first page with the same filters', () async {
      var value = 'before';
      final controller = _Controller((page, filters) async => _page(page, [value], total: 1));
      await controller.loadFirstPage();
      value = 'after';

      await controller.refresh();

      expect(controller.state.items, ['after']);
    });

    test('records a failure and keeps the items already on screen', () async {
      var fail = false;
      final controller = _Controller((page, filters) async {
        if (fail) {
          throw const ApiFailure(kind: ApiFailureKind.server, message: 'Try later');
        }
        return _page(page, ['a'], total: 1);
      });
      await controller.loadFirstPage();
      fail = true;

      await controller.refresh();

      expect(controller.state.failure?.message, 'Try later');
      expect(controller.state.items, ['a']);
      expect(controller.state.isLoading, isFalse);
    });

    test('carries the saved-copy flag and time from the reader', () async {
      final controller = _Controller((page, filters) async => _page(page, ['a'], total: 1, fromCache: true));

      await controller.loadFirstPage();

      expect(controller.state.fromCache, isTrue);
      expect(controller.state.savedAt, DateTime.utc(2026, 12, 1));
    });

    test('ignores a slow reply that arrives after a newer load started', () async {
      final slow = Completer<CachedResult<Page<String>>>();
      var calls = 0;
      final controller = _Controller((page, filters) {
        calls++;
        return calls == 1 ? slow.future : Future.value(_page(page, ['new'], total: 1));
      });

      final first = controller.loadFirstPage();
      await controller.refresh();
      slow.complete(_page(1, ['old'], total: 1));
      await first;

      expect(controller.state.items, ['new']);
    });
  });

  group('Page', () {
    test('parses the list envelope and its items', () {
      final page = Page.fromJson(
        {
          'total': 3,
          'page': 2,
          'page_size': 2,
          'items': [
            {'name': 'a'},
            {'name': 'b'},
          ],
        },
        (item) => item['name'] as String,
      );

      expect(page.items, ['a', 'b']);
      expect(page.total, 3);
      expect(page.page, 2);
      expect(page.pageSize, 2);
      expect(page.hasMore, isFalse);
    });

    test('rejects a body with no items list', () {
      expect(
        () => Page.fromJson({'total': 0}, (item) => item.toString()),
        throwsA(isA<FormatException>()),
      );
    });
  });

  group('json readers', () {
    test('asJsonMap accepts a map and rejects anything else', () {
      expect(asJsonMap({'a': 1}), {'a': 1});
      expect(asJsonMap(<Object?, Object?>{1: 'x'}), {'1': 'x'});
      expect(() => asJsonMap('text'), throwsA(isA<FormatException>()));
    });

    test('readString requires text and readOptionalString tolerates absence', () {
      expect(readString({'a': 'x'}, 'a'), 'x');
      expect(() => readString({'a': 1}, 'a'), throwsA(isA<FormatException>()));
      expect(readOptionalString({'a': 1}, 'a'), isNull);
      expect(readOptionalString({'a': 'y'}, 'a'), 'y');
    });

    test('readInt and readBool fall back when the value has the wrong type', () {
      expect(readInt({'n': 2.9}, 'n'), 2);
      expect(readInt({'n': 'two'}, 'n', fallback: 7), 7);
      expect(readBool({'b': true}, 'b'), isTrue);
      expect(readBool({'b': 'yes'}, 'b', fallback: true), isTrue);
    });

    test('readOptionalDecimal accepts numbers and decimal strings', () {
      expect(readOptionalDecimal({'d': 4}, 'd'), 4.0);
      expect(readOptionalDecimal({'d': '12.50'}, 'd'), 12.5);
      expect(readOptionalDecimal({'d': 'not a number'}, 'd'), isNull);
      expect(readOptionalDecimal({'d': true}, 'd'), isNull);
    });

    test('readOptionalDateTime treats a naive timestamp as UTC', () {
      final naive = readOptionalDateTime({'t': '2026-12-04T09:30:00'}, 't');
      final zulu = readOptionalDateTime({'t': '2026-12-04T09:30:00Z'}, 't');
      final offset = readOptionalDateTime({'t': '2026-12-04T11:30:00+02:00'}, 't');

      expect(naive?.toUtc(), DateTime.utc(2026, 12, 4, 9, 30));
      expect(zulu?.toUtc(), DateTime.utc(2026, 12, 4, 9, 30));
      expect(offset?.toUtc(), DateTime.utc(2026, 12, 4, 9, 30));
      expect(readOptionalDateTime({'t': ''}, 't'), isNull);
      expect(readOptionalDateTime({'t': 42}, 't'), isNull);
    });

    test('readStringList keeps only text entries', () {
      expect(readStringList({'l': ['a', 1, 'b']}, 'l'), ['a', 'b']);
      expect(readStringList({'l': 'nope'}, 'l'), isEmpty);
    });
  });
}

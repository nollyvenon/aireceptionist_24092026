import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

/// Scripted stand-in for the CRM HTTP layer. Each response is keyed by "METHOD /path".
/// A [CrmException] value is thrown; any other value is returned as the decoded body.
/// Requests without a scripted response fail the test, so nothing passes by accident.
class FakeCrmHttp implements CrmHttp {
  FakeCrmHttp({String role = 'tenant_owner'}) {
    responses['GET /v1/auth/me'] = {
      'id': 'user-self',
      'email': 'me@example.com',
      'first_name': 'Me',
      'last_name': 'Tester',
      'role': role,
      'is_active': true,
    };
  }

  final Map<String, Object?> responses = {};
  final List<String> calls = [];
  final List<Map<String, dynamic>?> queries = [];
  final List<Object?> bodies = [];

  bool wasCalled(String key) => calls.contains(key);

  /// The body of the most recent request with this key.
  Object? bodyFor(String key) {
    final index = calls.lastIndexOf(key);
    return index < 0 ? null : bodies[index];
  }

  /// The query of the most recent request with this key.
  Map<String, dynamic>? queryFor(String key) {
    final index = calls.lastIndexOf(key);
    return index < 0 ? null : queries[index];
  }

  Future<dynamic> _respond(String key,
      {Map<String, dynamic>? query, Object? body}) async {
    calls.add(key);
    queries.add(query);
    bodies.add(body);
    if (!responses.containsKey(key)) {
      throw StateError('Unscripted CRM request: $key');
    }
    final value = responses[key];
    if (value is CrmException) {
      throw value;
    }
    return value;
  }

  @override
  Future<dynamic> get(String path, {Map<String, dynamic>? query}) =>
      _respond('GET $path', query: query);

  @override
  Future<dynamic> post(String path, {Object? body}) =>
      _respond('POST $path', body: body);

  @override
  Future<dynamic> patch(String path, {Object? body}) =>
      _respond('PATCH $path', body: body);

  @override
  Future<dynamic> delete(String path) => _respond('DELETE $path');
}

/// Wraps [home] in a router so screens can push and pop routes, as they do in the app.
Widget crmTestApp({
  required FakeCrmHttp http,
  required Widget home,
  List<GoRoute> routes = const [],
}) {
  final router = GoRouter(
    routes: [
      GoRoute(path: '/', builder: (context, state) => home),
      ...routes,
    ],
  );
  return ProviderScope(
    overrides: [crmHttpProvider.overrideWithValue(http)],
    child: MaterialApp.router(routerConfig: router),
  );
}

/// A paged list envelope as the CRM list endpoints return it.
Map<String, dynamic> pageOf(List<Map<String, dynamic>> items) => {
      'total': items.length,
      'page': 1,
      'page_size': 100,
      'items': items,
    };

/// Matches a rendered Text whose data contains [fragment]. Used where a line mixes values.
Finder textContaining(String fragment) => find.byWidgetPredicate(
      (widget) => widget is Text && (widget.data ?? '').contains(fragment),
    );

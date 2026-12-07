import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/register_screen.dart';

// Channel used by flutter_secure_storage. AuthNotifier reads it on construction.
const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Replaces the network call with a scripted outcome and records each submission.
class _RecordingAuth extends AuthNotifier {
  _RecordingAuth(this._outcome);

  final Future<AuthState> Function(Map<String, dynamic> data) _outcome;
  final List<Map<String, dynamic>> submissions = [];

  @override
  Future<void> register(Map<String, dynamic> data) async {
    submissions.add(data);
    state = const AuthState.loading();
    state = await _outcome(data);
  }
}

Widget _app(_RecordingAuth notifier) {
  final router = GoRouter(
    initialLocation: '/register',
    routes: [
      GoRoute(path: '/register', builder: (context, state) => const RegisterScreen()),
      GoRoute(path: '/login', builder: (context, state) => const Scaffold(body: Text('Login page'))),
    ],
  );
  return ProviderScope(
    overrides: [authProvider.overrideWith((ref) => notifier)],
    child: MaterialApp.router(routerConfig: router),
  );
}

Finder get _companyField => find.byType(TextFormField).at(0);
Finder get _emailField => find.byType(TextFormField).at(1);
Finder get _passwordField => find.byType(TextFormField).at(2);
Finder get _submit => find.byKey(const Key('register-submit'));

Future<void> _fill(
  WidgetTester tester, {
  String company = 'Acme Ltd',
  String email = 'ada@acme.test',
  String password = 'Secret123',
}) async {
  await tester.enterText(_companyField, company);
  await tester.enterText(_emailField, email);
  await tester.enterText(_passwordField, password);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, (call) async => null);
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, null);
  });

  group('RegisterScreen', () {
    testWidgets('asks for every required field and sends nothing when the form is empty', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.initial());
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await tester.tap(_submit);
      await tester.pump();

      expect(find.text('Company name is required'), findsOneWidget);
      expect(find.text('Email is required'), findsOneWidget);
      expect(find.text('Password is required'), findsOneWidget);
      expect(notifier.submissions, isEmpty);
    });

    testWidgets('rejects a company name that has no letter or digit', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.initial());
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester, company: '!!!');
      await tester.tap(_submit);
      await tester.pump();

      expect(find.text('Company name needs at least one letter or number'), findsOneWidget);
      expect(notifier.submissions, isEmpty);
    });

    testWidgets('rejects an email without an @ sign', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.initial());
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester, email: 'ada.acme.test');
      await tester.tap(_submit);
      await tester.pump();

      expect(find.text('Invalid email'), findsOneWidget);
      expect(notifier.submissions, isEmpty);
    });

    testWidgets('rejects a password that lacks an uppercase letter or a digit', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.initial());
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester, password: 'secret123');
      await tester.tap(_submit);
      await tester.pump();
      expect(find.text('Password must contain an uppercase letter'), findsOneWidget);

      await _fill(tester, password: 'Secretxyz');
      await tester.tap(_submit);
      await tester.pump();
      expect(find.text('Password must contain a digit'), findsOneWidget);
      expect(notifier.submissions, isEmpty);
    });

    testWidgets('submits the trimmed details with a slug derived from the company name', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.initial());
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester, company: '  Acme Ltd  ', email: '  ada@acme.test ');
      await tester.tap(_submit);
      await tester.pump();

      expect(notifier.submissions, hasLength(1));
      expect(notifier.submissions.single, {
        'email': 'ada@acme.test',
        'password': 'Secret123',
        'tenant_name': 'Acme Ltd',
        'tenant_slug': 'acme-ltd',
      });
    });

    testWidgets('shows the server message under the button when the registration is refused', (tester) async {
      final notifier = _RecordingAuth((_) async => const AuthState.error('Email already registered'));
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester);
      await tester.tap(_submit);
      await tester.pump();

      expect(find.byKey(const Key('register-error')), findsOneWidget);
      expect(find.text('Email already registered'), findsOneWidget);
    });

    testWidgets('disables the button and shows progress while the request is in flight', (tester) async {
      final reply = Completer<AuthState>();
      final notifier = _RecordingAuth((_) => reply.future);
      await tester.pumpWidget(_app(notifier));
      await tester.pumpAndSettle();

      await _fill(tester);
      await tester.tap(_submit);
      await tester.pump();

      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(tester.widget<ElevatedButton>(_submit).onPressed, isNull);

      reply.complete(const AuthState.error('Tenant slug already taken'));
      await tester.pump();

      expect(find.text('Tenant slug already taken'), findsOneWidget);
      expect(tester.widget<ElevatedButton>(_submit).onPressed, isNotNull);
    });
  });

  group('tenantSlugFor', () {
    test('lower-cases the name and joins its words with single hyphens', () {
      expect(tenantSlugFor('Acme Ltd.'), 'acme-ltd');
      expect(tenantSlugFor('  Café  Nord 2 '), 'caf-nord-2');
    });

    test('is empty when the name has nothing a slug can keep', () {
      expect(tenantSlugFor('!!!'), isEmpty);
    });
  });

  group('passwordProblem', () {
    test('explains the first rule a password breaks', () {
      expect(passwordProblem(''), 'Password is required');
      expect(passwordProblem('Ab1'), 'Password must be at least 8 characters');
      expect(passwordProblem('secret123'), 'Password must contain an uppercase letter');
      expect(passwordProblem('Secretxyz'), 'Password must contain a digit');
    });

    test('accepts a password that meets every rule, up to 72 bytes', () {
      expect(passwordProblem('Secret123'), isNull);
      expect(passwordProblem('A1${'a' * 70}'), isNull);
      expect(passwordProblem('A1${'a' * 71}'), 'Password must be at most 72 bytes');
    });
  });
}

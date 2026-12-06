import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/register_screen.dart';

const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Replaces the network call with a scripted outcome and records each attempt.
class _FakeAuthNotifier extends AuthNotifier {
  _FakeAuthNotifier(this._outcome);

  final Future<AuthState> Function(Map<String, dynamic> data) _outcome;
  final List<Map<String, dynamic>> attempts = [];

  @override
  Future<void> register(Map<String, dynamic> data) async {
    attempts.add(data);
    state = const AuthState.loading();
    state = await _outcome(data);
  }
}

Widget _buildApp(_FakeAuthNotifier notifier) {
  final router = GoRouter(
    initialLocation: '/register',
    routes: [
      GoRoute(path: '/register', builder: (context, state) => const RegisterScreen()),
      GoRoute(path: '/login', builder: (context, state) => const Scaffold(body: Text('Login page'))),
      GoRoute(
        path: '/dashboard',
        builder: (context, state) => const Scaffold(body: Text('Dashboard home')),
      ),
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
Finder get _createButton => find.byType(ElevatedButton);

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

  test('derives a lowercase hyphenated workspace slug from the company name', () {
    expect(workspaceSlugFor('  Acme Dental & Co.  '), 'acme-dental-co');
    expect(workspaceSlugFor('!!!'), '');
  });

  testWidgets('shows the company, email and password fields', (tester) async {
    await tester.pumpWidget(_buildApp(_FakeAuthNotifier((_) async => const AuthState.initial())));

    expect(find.text('Company Name'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(find.text('Create Account'), findsWidgets);
  });

  testWidgets('blocks submission and reports weak passwords', (tester) async {
    final notifier = _FakeAuthNotifier((_) async => const AuthState.initial());
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_companyField, 'Acme');
    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'lowercase1');
    await tester.tap(_createButton);
    await tester.pump();

    expect(find.text('Password must contain an uppercase letter'), findsOneWidget);
    expect(notifier.attempts, isEmpty);
  });

  testWidgets('refuses a company name with no letters or digits', (tester) async {
    final notifier = _FakeAuthNotifier((_) async => const AuthState.initial());
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_companyField, '!!!');
    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'Password123');
    await tester.tap(_createButton);
    await tester.pump();

    expect(find.text('Company name needs at least one letter or number'), findsOneWidget);
    expect(notifier.attempts, isEmpty);
  });

  testWidgets('sends the registration with the workspace name and slug, then opens the dashboard', (tester) async {
    final notifier = _FakeAuthNotifier((_) async => const AuthState.authenticated('token'));
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_companyField, 'Acme Dental');
    await tester.enterText(_emailField, ' owner@acme.example.com ');
    await tester.enterText(_passwordField, 'Password123');
    await tester.tap(_createButton);
    await tester.pumpAndSettle();

    expect(notifier.attempts, [
      {
        'email': 'owner@acme.example.com',
        'password': 'Password123',
        'tenant_name': 'Acme Dental',
        'tenant_slug': 'acme-dental',
      },
    ]);
    expect(find.text('Dashboard home'), findsOneWidget);
  });

  testWidgets('shows the server error and stays on the form', (tester) async {
    final notifier = _FakeAuthNotifier(
      (_) async => const AuthState.error('Email already registered'),
    );
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_companyField, 'Acme');
    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'Password123');
    await tester.tap(_createButton);
    await tester.pumpAndSettle();

    expect(find.text('Email already registered'), findsOneWidget);
    expect(find.text('Dashboard home'), findsNothing);
  });
}

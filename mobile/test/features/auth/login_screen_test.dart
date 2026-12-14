import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/login_screen.dart';

// Channel used by flutter_secure_storage. AuthNotifier reads it on construction.
const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Replaces the network call with a scripted outcome and records each attempt.
class _FakeAuthNotifier extends AuthNotifier {
  _FakeAuthNotifier(this._outcome);

  final Future<AuthState> Function(String email, String password) _outcome;
  final List<(String, String)> attempts = [];

  @override
  Future<void> login(String email, String password) async {
    attempts.add((email, password));
    state = const AuthState.loading();
    state = await _outcome(email, password);
  }
}

Widget _buildApp(_FakeAuthNotifier notifier, {bool googleEnabled = false}) {
  final router = GoRouter(
    initialLocation: '/login',
    routes: [
      GoRoute(path: '/login', builder: (context, state) => const LoginScreen()),
      GoRoute(
        path: '/register',
        builder: (context, state) => const Scaffold(body: Text('Register page')),
      ),
      GoRoute(
        path: '/dashboard',
        builder: (context, state) => const Scaffold(body: Text('Dashboard home')),
      ),
    ],
  );

  return ProviderScope(
    overrides: [
      authProvider.overrideWith((ref) => notifier),
      googleSignInEnabledProvider.overrideWith((ref) async => googleEnabled),
    ],
    child: MaterialApp.router(routerConfig: router),
  );
}

Finder get _emailField => find.byType(TextFormField).at(0);
Finder get _passwordField => find.byType(TextFormField).at(1);
Finder get _signInButton => find.text('Sign In');

void main() {
  _googleTests();

  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, (call) async => null);
  });

  tearDown(() {
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_secureStorageChannel, null);
  });

  testWidgets('renders the email and password fields with a sign-in button', (tester) async {
    await tester.pumpWidget(_buildApp(_FakeAuthNotifier((_, __) async => const AuthState.initial())));

    expect(find.text('VoiceDesk AI'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(_signInButton, findsOneWidget);
  });

  testWidgets('reports missing fields and does not call the provider', (tester) async {
    final notifier = _FakeAuthNotifier((_, __) async => const AuthState.initial());
    await tester.pumpWidget(_buildApp(notifier));

    await tester.tap(_signInButton);
    await tester.pump();

    expect(find.text('Email is required'), findsOneWidget);
    expect(find.text('Password is required'), findsOneWidget);
    expect(notifier.attempts, isEmpty);
  });

  testWidgets('rejects an email address without an @', (tester) async {
    final notifier = _FakeAuthNotifier((_, __) async => const AuthState.initial());
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_emailField, 'not-an-email');
    await tester.enterText(_passwordField, 'secret');
    await tester.tap(_signInButton);
    await tester.pump();

    expect(find.text('Invalid email'), findsOneWidget);
    expect(notifier.attempts, isEmpty);
  });

  testWidgets('sends the entered credentials to the auth provider', (tester) async {
    final notifier = _FakeAuthNotifier((_, __) => Completer<AuthState>().future);
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'TestPassword123');
    await tester.tap(_signInButton);
    await tester.pump();

    expect(notifier.attempts, [('owner@acme.example.com', 'TestPassword123')]);
  });

  testWidgets('shows the error the provider reports and stays on the screen', (tester) async {
    final notifier = _FakeAuthNotifier(
      (_, __) async => const AuthState.error('Invalid email or password'),
    );
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'wrong-password');
    await tester.tap(_signInButton);
    await tester.pumpAndSettle();

    expect(find.text('Invalid email or password'), findsOneWidget);
    expect(find.text('Dashboard home'), findsNothing);
  });

  testWidgets('disables sign-in and shows progress while the request is pending', (tester) async {
    final notifier = _FakeAuthNotifier((_, __) => Completer<AuthState>().future);
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'TestPassword123');
    await tester.tap(_signInButton);
    await tester.pump();

    expect(find.text('Signing in...'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(tester.widget<ElevatedButton>(find.byType(ElevatedButton)).onPressed, isNull);
  });

  testWidgets('opens the dashboard once the provider authenticates', (tester) async {
    final notifier = _FakeAuthNotifier(
      (_, __) async => const AuthState.authenticated('token-123'),
    );
    await tester.pumpWidget(_buildApp(notifier));

    await tester.enterText(_emailField, 'owner@acme.example.com');
    await tester.enterText(_passwordField, 'TestPassword123');
    await tester.tap(_signInButton);
    await tester.pumpAndSettle();

    expect(find.text('Dashboard home'), findsOneWidget);
  });

  testWidgets('the sign-up link opens the registration page', (tester) async {
    await tester.pumpWidget(_buildApp(_FakeAuthNotifier((_, __) async => const AuthState.initial())));

    await tester.tap(find.text('Sign up'));
    await tester.pumpAndSettle();

    expect(find.text('Register page'), findsOneWidget);
  });
}

/// Records Google sign-in attempts and can hold the request open to show the busy state.
class _GoogleAuthNotifier extends _FakeAuthNotifier {
  _GoogleAuthNotifier({this.hold = false}) : super((email, password) async => const AuthState.initial());

  final bool hold;
  int googleAttempts = 0;

  @override
  Future<void> loginWithGoogle() async {
    googleAttempts++;
    state = const AuthState.loading();
    if (!hold) {
      state = const AuthState.error('Google sign-in was cancelled.');
    }
  }
}

void _googleTests() {
  testWidgets('Google sign-in is not offered when the administrator has not set it up', (tester) async {
    await tester.pumpWidget(_buildApp(_FakeAuthNotifier((e, p) async => const AuthState.initial())));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('google-sign-in')), findsNothing);
  });

  testWidgets('Google sign-in is offered and starts the flow when tapped', (tester) async {
    final notifier = _GoogleAuthNotifier();
    await tester.pumpWidget(_buildApp(notifier, googleEnabled: true));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('google-sign-in')));
    await tester.pumpAndSettle();

    expect(notifier.googleAttempts, 1);
    expect(find.text('Google sign-in was cancelled.'), findsOneWidget);
  });

  testWidgets('the Google button is disabled while a sign-in is in progress', (tester) async {
    final notifier = _GoogleAuthNotifier(hold: true);
    await tester.pumpWidget(_buildApp(notifier, googleEnabled: true));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('google-sign-in')));
    await tester.pump();

    final button = tester.widget<OutlinedButton>(find.byKey(const Key('google-sign-in')));
    expect(button.onPressed, isNull);
    expect(notifier.googleAttempts, 1);
  });
}

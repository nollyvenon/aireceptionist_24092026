import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/config/theme.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const ProviderScope(child: MyApp()));
}

class MyApp extends ConsumerWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final router = GoRouter(
      routes: appRoutes,
      redirect: (context, state) async {
        final authState = ref.watch(authProvider);
        final isLoggedIn = authState.maybeWhen(
          authenticated: (_) => true,
          orElse: () => false,
        );

        if (isLoggedIn) {
          if (state.matchedLocation == '/login' || state.matchedLocation == '/register') {
            return '/dashboard';
          }
        } else {
          // Every screen except sign-in and registration requires a session, including all CRM routes.
          const publicPaths = {'/login', '/register'};
          if (!publicPaths.contains(state.matchedLocation)) {
            return '/login';
          }
        }
        return null;
      },
    );

    return MaterialApp.router(
      title: 'VoiceDesk AI',
      theme: AppTheme.lightTheme,
      darkTheme: AppTheme.darkTheme,
      themeMode: ThemeMode.system,
      routerConfig: router,
    );
  }
}

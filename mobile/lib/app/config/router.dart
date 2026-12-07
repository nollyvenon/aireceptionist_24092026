import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/features/appointments/presentation/screens/appointments_screen.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/login_screen.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/register_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/call_detail_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/start_call_screen.dart';
import 'package:voicedesk_mobile/features/contacts/presentation/screens/contacts_screen.dart';
import 'package:voicedesk_mobile/features/dashboard/presentation/screens/dashboard_screen.dart';
import 'package:voicedesk_mobile/features/deals/presentation/screens/deal_detail_screen.dart';
import 'package:voicedesk_mobile/features/deals/presentation/screens/deal_form_screen.dart';
import 'package:voicedesk_mobile/features/deals/presentation/screens/deals_screen.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/conversation_screen.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/inbox_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/lead_detail_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/lead_form_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/leads_screen.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/screens/notifications_screen.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/screens/integrations_screen.dart';
import 'package:voicedesk_mobile/features/billing/presentation/screens/billing_summary_screen.dart';
import 'package:voicedesk_mobile/features/admin/presentation/screens/platform_tenants_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automation_runs_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automations_screen.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/screens/copilot_screen.dart';

/// Paths a signed-out user may open. Every other path needs a session.
const _publicPaths = {'/login', '/register'};

/// Builds the app's router once. It re-evaluates the redirect when the auth state changes, so
/// signing in or out moves the user without rebuilding the router or losing its place.
final routerProvider = Provider<GoRouter>((ref) {
  final authChanges = ValueNotifier<int>(0);
  ref.listen<AuthState>(authProvider, (_, __) => authChanges.value++);
  ref.onDispose(authChanges.dispose);

  return GoRouter(
    initialLocation: '/dashboard',
    refreshListenable: authChanges,
    routes: appRoutes,
    redirect: (context, state) {
      final signedIn = ref.read(authProvider) is AuthAuthenticated;
      final isPublic = _publicPaths.contains(state.matchedLocation);
      if (!signedIn && !isPublic) {
        return '/login';
      }
      if (signedIn && isPublic) {
        return '/dashboard';
      }
      return null;
    },
  );
});

final List<GoRoute> appRoutes = [
  GoRoute(
    path: '/login',
    builder: (context, state) => const LoginScreen(),
  ),
  GoRoute(
    path: '/register',
    builder: (context, state) => const RegisterScreen(),
  ),
  GoRoute(
    path: '/dashboard',
    builder: (context, state) => const DashboardScreen(),
  ),
  GoRoute(
    path: '/calls',
    builder: (context, state) => const CallsScreen(),
    routes: [
      // Declared before the id route so that "new" is not read as a call id.
      GoRoute(
        path: 'new',
        builder: (context, state) => const StartCallScreen(),
      ),
      GoRoute(
        path: ':callId',
        builder: (context, state) => CallDetailScreen(callId: state.pathParameters['callId']!),
      ),
    ],
  ),
  GoRoute(
    path: '/leads',
    builder: (context, state) => const LeadsScreen(),
    routes: [
      GoRoute(
        path: 'new',
        builder: (context, state) => const LeadFormScreen(),
      ),
      GoRoute(
        path: ':leadId',
        builder: (context, state) => LeadDetailScreen(leadId: state.pathParameters['leadId']!),
      ),
    ],
  ),
  GoRoute(
    path: '/deals',
    builder: (context, state) => const DealsScreen(),
    routes: [
      GoRoute(
        path: 'new',
        builder: (context, state) => DealFormScreen(pipelineId: state.uri.queryParameters['pipelineId']),
      ),
      GoRoute(
        path: ':dealId',
        builder: (context, state) => DealDetailScreen(dealId: state.pathParameters['dealId']!),
      ),
    ],
  ),
  GoRoute(
    path: '/inbox',
    builder: (context, state) => const InboxScreen(),
    routes: [
      GoRoute(
        path: ':conversationId',
        builder: (context, state) => ConversationScreen(conversationId: state.pathParameters['conversationId']!),
      ),
    ],
  ),
  GoRoute(
    path: '/contacts',
    builder: (context, state) => const ContactsScreen(),
  ),
  GoRoute(
    path: '/appointments',
    builder: (context, state) => const AppointmentsScreen(),
  ),
  GoRoute(
    path: '/settings',
    builder: (context, state) => const SettingsScreen(),
    routes: [
      GoRoute(
        path: 'notifications',
        builder: (context, state) => const NotificationsScreen(),
      ),
    ],
  ),
  GoRoute(
    path: '/settings/integrations',
    builder: (context, state) => const IntegrationsScreen(),
  ),
  GoRoute(
    path: '/billing',
    builder: (context, state) => const BillingSummaryScreen(),
  ),
  GoRoute(
    path: '/admin/tenants',
    builder: (context, state) => const PlatformTenantsScreen(),
  ),
  GoRoute(
    path: '/automations',
    builder: (context, state) => const AutomationsScreen(),
  ),
  GoRoute(
    path: '/automations/runs',
    builder: (context, state) => const AutomationRunsScreen(),
  ),
  GoRoute(
    path: '/copilot',
    builder: (context, state) => const CopilotScreen(),
  ),
];

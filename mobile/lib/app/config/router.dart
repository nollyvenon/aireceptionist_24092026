import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/login_screen.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/register_screen.dart';
import 'package:voicedesk_mobile/features/dashboard/presentation/screens/dashboard_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';
import 'package:voicedesk_mobile/features/contacts/presentation/screens/contacts_screen.dart';
import 'package:voicedesk_mobile/features/appointments/presentation/screens/appointments_screen.dart';
import 'package:voicedesk_mobile/features/integrations/presentation/screens/integrations_screen.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';
import 'package:voicedesk_mobile/features/billing/presentation/screens/billing_summary_screen.dart';
import 'package:voicedesk_mobile/features/admin/presentation/screens/platform_tenants_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automation_runs_screen.dart';
import 'package:voicedesk_mobile/features/automations/presentation/screens/automations_screen.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/screens/copilot_screen.dart';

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

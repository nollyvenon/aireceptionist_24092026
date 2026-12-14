import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/login_screen.dart';
import 'package:voicedesk_mobile/features/auth/presentation/screens/register_screen.dart';
import 'package:voicedesk_mobile/features/dashboard/presentation/screens/dashboard_screen.dart';
import 'package:voicedesk_mobile/features/calls/presentation/screens/calls_screen.dart';
import 'package:voicedesk_mobile/features/contacts/presentation/screens/contacts_screen.dart';
import 'package:voicedesk_mobile/features/appointments/presentation/screens/appointments_screen.dart';
import 'package:voicedesk_mobile/features/settings/presentation/screens/settings_screen.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/inbox_screen.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/screens/conversation_screen.dart';
import 'package:voicedesk_mobile/features/pipeline/presentation/screens/pipeline_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/leads_screen.dart';
import 'package:voicedesk_mobile/features/leads/presentation/screens/new_lead_screen.dart';
import 'package:voicedesk_mobile/features/tasks/presentation/screens/tasks_screen.dart';
import 'package:voicedesk_mobile/features/companies/presentation/screens/companies_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/campaigns_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/new_campaign_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/campaign_calendar_screen.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/screens/message_templates_screen.dart';
import 'package:voicedesk_mobile/features/team/presentation/screens/team_screen.dart';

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
    path: '/inbox',
    builder: (context, state) => const InboxScreen(),
    routes: [
      GoRoute(
        path: ':id',
        builder: (context, state) => ConversationScreen(
          conversationId: state.pathParameters['id']!,
        ),
      ),
    ],
  ),
  GoRoute(
    path: '/pipeline',
    builder: (context, state) => const PipelineScreen(),
  ),
  GoRoute(
    path: '/leads',
    builder: (context, state) => const LeadsScreen(),
    routes: [
      GoRoute(
        path: 'new',
        builder: (context, state) => const NewLeadScreen(),
      ),
    ],
  ),
  GoRoute(
    path: '/tasks',
    builder: (context, state) => const TasksScreen(),
  ),
  GoRoute(
    path: '/companies',
    builder: (context, state) => const CompaniesScreen(),
  ),
  GoRoute(
    path: '/campaigns',
    builder: (context, state) => const CampaignsScreen(),
    routes: [
      GoRoute(
        path: 'new',
        builder: (context, state) => const NewCampaignScreen(),
      ),
      GoRoute(
        path: 'calendar',
        builder: (context, state) => const CampaignCalendarScreen(),
      ),
      GoRoute(
        path: 'templates',
        builder: (context, state) => const MessageTemplatesScreen(),
      ),
    ],
  ),
  GoRoute(
    path: '/team',
    builder: (context, state) => const TeamScreen(),
  ),
];

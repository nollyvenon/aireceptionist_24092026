// Runs the full mobile unit and widget suite on a real device or emulator
// (for example the Android build). The same test files are run on the host
// with `flutter test`; this runner executes them on the target device.
import 'package:integration_test/integration_test.dart';

import '../test/app/config/theme_test.dart' as theme_test;
import '../test/app/providers/auth_notifier_test.dart' as auth_notifier_test;
import '../test/app/providers/auth_state_test.dart' as auth_state_test;
import '../test/core/api_client_test.dart' as api_client_test;
import '../test/features/auth/google_sign_in_service_test.dart' as google_sign_in_test;
import '../test/features/auth/login_screen_test.dart' as login_screen_test;
import '../test/features/auth/register_screen_test.dart' as register_screen_test;
import '../test/features/campaigns/campaign_calendar_screen_test.dart' as campaign_calendar_test;
import '../test/features/campaigns/campaigns_screen_test.dart' as campaigns_screen_test;
import '../test/features/campaigns/message_templates_test.dart' as message_templates_test;
import '../test/features/companies/companies_screen_test.dart' as companies_screen_test;
import '../test/features/crm_delete_test.dart' as crm_delete_test;
import '../test/features/inbox/crm_http_test.dart' as crm_http_test;
import '../test/features/inbox/inbox_screen_test.dart' as inbox_screen_test;
import '../test/features/leads/leads_screen_test.dart' as leads_screen_test;
import '../test/features/pipeline/pipeline_screen_test.dart' as pipeline_screen_test;
import '../test/features/tasks/tasks_screen_test.dart' as tasks_screen_test;
import '../test/features/team/team_screen_test.dart' as team_screen_test;

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  theme_test.main();
  auth_notifier_test.main();
  auth_state_test.main();
  api_client_test.main();
  google_sign_in_test.main();
  login_screen_test.main();
  register_screen_test.main();
  campaign_calendar_test.main();
  campaigns_screen_test.main();
  message_templates_test.main();
  companies_screen_test.main();
  crm_delete_test.main();
  crm_http_test.main();
  inbox_screen_test.main();
  leads_screen_test.main();
  pipeline_screen_test.main();
  tasks_screen_test.main();
  team_screen_test.main();
}

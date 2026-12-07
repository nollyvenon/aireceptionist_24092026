import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/config/app_config.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/services/session_store.dart';
import 'package:voicedesk_mobile/features/inbox/data/conversation.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/inbox_providers.dart';
import 'package:voicedesk_mobile/features/notifications/data/devices_repository.dart';
import 'package:voicedesk_mobile/features/notifications/data/firebase_push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/push_registration_controller.dart';

/// The push gateway for this build. Null when push is switched off, not fully configured, or not offered on
/// this platform; the notification settings then say so instead of offering a switch that cannot work.
final pushGatewayProvider = Provider<PushGateway?>((ref) {
  if (!AppConfig.pushConfigured || pushPlatformName() == null) {
    return null;
  }
  return FirebasePushGateway();
});

final sessionStoreProvider = Provider<SessionStore>((ref) => const SecureSessionStore());

final devicesRepositoryProvider = Provider<DevicesRepository>((ref) {
  return DevicesRepository(api: ref.watch(apiClientProvider));
});

/// This device's push registration. Kept for the life of the app so token refreshes are always handled.
final pushRegistrationProvider =
    StateNotifierProvider<PushRegistrationController, PushRegistrationState>((ref) {
  return PushRegistrationController(
    gateway: ref.watch(pushGatewayProvider),
    devices: ref.watch(devicesRepositoryProvider),
    store: ref.watch(sessionStoreProvider),
    platform: pushPlatformName(),
  );
});

const _feedSize = 20;

/// The notification feed: conversations with messages nobody has read yet, newest activity first.
final recentNotificationsProvider = FutureProvider.autoDispose<CachedResult<Page<Conversation>>>((ref) {
  return ref.watch(inboxRepositoryProvider).listConversations(page: 1, pageSize: _feedSize, unreadOnly: true);
});

/// The bell's count: every unread conversation in the workspace. Zero while the count is still loading.
final unreadNotificationCountProvider = Provider<int>((ref) {
  return ref.watch(recentNotificationsProvider).valueOrNull?.data.total ?? 0;
});

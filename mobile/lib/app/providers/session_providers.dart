import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';
import 'package:voicedesk_mobile/app/providers/core_providers.dart';
import 'package:voicedesk_mobile/core/cache/cache_key.dart';
import 'package:voicedesk_mobile/core/cache/cached_reader.dart';
import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/features/auth/data/app_user.dart';

/// The signed-in user. Rebuilt on every auth change, so sign-out clears it.
final currentUserProvider = FutureProvider.autoDispose<CachedResult<AppUser>>((ref) async {
  final session = ref.watch(authProvider);
  if (session is! AuthAuthenticated) {
    throw StateError('No signed-in user');
  }
  final reader = ref.watch(cachedReaderProvider);
  final api = ref.watch(apiClientProvider);
  return reader.read(
    key: cacheKey('/v1/auth/me'),
    fetch: () async => (await api.get<Object?>('/v1/auth/me')).data,
    parse: (json) => AppUser.fromJson(asJsonMap(json)),
  );
});

/// The signed-in user's role. Unknown until the user loads, which hides write actions.
final currentRoleProvider = Provider<AppRole>((ref) {
  return ref.watch(currentUserProvider).valueOrNull?.data.role ?? AppRole.unknown;
});

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/team/data/team_repository.dart';
import 'package:voicedesk_mobile/features/team/domain/crm_access.dart';
import 'package:voicedesk_mobile/features/team/domain/team_models.dart';

final teamRepositoryProvider = Provider<TeamRepository>(
    (ref) => TeamRepository(ref.watch(crmHttpProvider)));

/// The signed-in member. Loaded once and shared by every CRM screen that checks permissions.
final currentUserProvider = FutureProvider<CurrentUser>(
    (ref) => ref.watch(teamRepositoryProvider).fetchMe());

/// Permissions for the signed-in member. Until the role loads, nothing is allowed.
final crmAccessProvider = Provider<CrmAccess>((ref) {
  final user = ref.watch(currentUserProvider).valueOrNull;
  return CrmAccess(role: user?.role ?? '');
});

final teamMembersProvider = FutureProvider.autoDispose<List<TeamMember>>(
  (ref) => ref.watch(teamRepositoryProvider).listMembers(),
);

/// Invitations are managers-only on the server. Viewers and other roles get an empty list, as on the web page.
final teamInvitationsProvider =
    FutureProvider.autoDispose<List<TeamInvitation>>((ref) {
  final access = ref.watch(crmAccessProvider);
  if (!access.canManageMembers) {
    return Future.value(const <TeamInvitation>[]);
  }
  return ref.watch(teamRepositoryProvider).listInvitations();
});

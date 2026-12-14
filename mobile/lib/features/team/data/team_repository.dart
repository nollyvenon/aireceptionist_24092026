import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/team/domain/team_models.dart';

class TeamRepository {
  TeamRepository(this._http);

  final CrmHttp _http;

  Future<CurrentUser> fetchMe() async {
    return CurrentUser.fromJson(crmMap(await _http.get('/v1/auth/me')));
  }

  Future<List<TeamMember>> listMembers() async {
    return crmItems(await _http.get('/v1/users'))
        .map(TeamMember.fromJson)
        .toList();
  }

  Future<List<TeamInvitation>> listInvitations() async {
    return crmItems(await _http.get('/v1/users/invitations'))
        .map(TeamInvitation.fromJson)
        .toList();
  }

  Future<TeamInvitation> invite(
      {required String email, required String role}) async {
    final data = await _http
        .post('/v1/users/invitations', body: {'email': email, 'role': role});
    return TeamInvitation.fromJson(crmMap(data));
  }

  Future<void> revokeInvitation(String invitationId) async {
    await _http.delete('/v1/users/invitations/$invitationId');
  }

  Future<TeamMember> changeRole(
      {required String userId, required String role}) async {
    final data =
        await _http.patch('/v1/users/$userId/role', body: {'role': role});
    return TeamMember.fromJson(crmMap(data));
  }

  Future<TeamMember> setActive(
      {required String userId, required bool isActive}) async {
    final data = await _http
        .patch('/v1/users/$userId/active', body: {'is_active': isActive});
    return TeamMember.fromJson(crmMap(data));
  }
}

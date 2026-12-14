import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/team/domain/team_models.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class TeamScreen extends ConsumerStatefulWidget {
  const TeamScreen({super.key});

  @override
  ConsumerState<TeamScreen> createState() => _TeamScreenState();
}

class _TeamScreenState extends ConsumerState<TeamScreen> {
  final _emailController = TextEditingController();
  String _inviteRole = kTeamRoles.first;
  String? _notice;
  String? _error;

  @override
  void dispose() {
    _emailController.dispose();
    super.dispose();
  }

  void _refresh() {
    ref.invalidate(teamMembersProvider);
    ref.invalidate(teamInvitationsProvider);
  }

  Future<void> _run(Future<void> Function() action,
      {required String success, required String failure}) async {
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await action();
      if (!mounted) return;
      setState(() => _notice = success);
      _refresh();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error is CrmException ? error.message : failure);
    }
  }

  Future<void> _invite() async {
    final email = _emailController.text.trim();
    if (email.isEmpty) {
      setState(() => _error = 'Enter an email address.');
      return;
    }
    final repository = ref.read(teamRepositoryProvider);
    await _run(
      () async {
        await repository.invite(email: email, role: _inviteRole);
        _emailController.clear();
      },
      success: 'Invitation sent to $email.',
      failure: 'The invitation could not be sent.',
    );
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final currentUserId = ref.watch(currentUserProvider).valueOrNull?.id;
    final members = ref.watch(teamMembersProvider);
    final repository = ref.watch(teamRepositoryProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Team')),
      body: members.when(
        loading: () => const CrmLoadingView(),
        error: (error, _) => CrmErrorView(
          message: crmErrorText(error),
          onRetry: _refresh,
        ),
        data: (list) => ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (access.canManageMembers) ...[
              Text('Invite someone',
                  style: Theme.of(context).textTheme.titleMedium),
              TextField(
                controller: _emailController,
                keyboardType: TextInputType.emailAddress,
                decoration: const InputDecoration(labelText: 'Email'),
              ),
              Row(
                children: [
                  const Text('Role: '),
                  DropdownButton<String>(
                    value: _inviteRole,
                    items: [
                      for (final role in kTeamRoles)
                        DropdownMenuItem(value: role, child: Text(role)),
                    ],
                    onChanged: (value) {
                      if (value != null) setState(() => _inviteRole = value);
                    },
                  ),
                  const Spacer(),
                  FilledButton(
                      onPressed: _invite, child: const Text('Send invitation')),
                ],
              ),
              if (_notice != null) CrmNotice(text: _notice!),
              if (_error != null) CrmNotice(text: _error!, isError: true),
              const Divider(height: 32),
            ],
            Text('Members', style: Theme.of(context).textTheme.titleMedium),
            if (list.isEmpty)
              const Padding(
                  padding: EdgeInsets.all(16),
                  child: Text('No team members yet.')),
            for (final member in list)
              _MemberTile(
                member: member,
                isSelf: member.id == currentUserId,
                canManage: access.canManageMembers,
                onRoleChanged: (role) => _run(
                  () => repository.changeRole(userId: member.id, role: role),
                  success: '${member.email} is now $role.',
                  failure: 'The role could not be changed.',
                ),
                onToggleActive: () => _run(
                  () => repository.setActive(
                      userId: member.id, isActive: !member.isActive),
                  success: member.isActive
                      ? '${member.email} was deactivated.'
                      : '${member.email} was reactivated.',
                  failure: 'The member could not be updated.',
                ),
              ),
            if (access.canManageMembers) ...[
              const Divider(height: 32),
              Text('Pending invitations',
                  style: Theme.of(context).textTheme.titleMedium),
              const _InvitationList(),
            ],
          ],
        ),
      ),
    );
  }
}

class _MemberTile extends StatelessWidget {
  const _MemberTile({
    required this.member,
    required this.isSelf,
    required this.canManage,
    required this.onRoleChanged,
    required this.onToggleActive,
  });

  final TeamMember member;
  final bool isSelf;
  final bool canManage;
  final ValueChanged<String> onRoleChanged;
  final VoidCallback onToggleActive;

  @override
  Widget build(BuildContext context) {
    // The server refuses changes to your own access and to owners (for managers). Hide them here.
    final editable = canManage && !isSelf && member.role != 'tenant_owner';
    final roles =
        member.role == 'tenant_owner' ? const ['tenant_owner'] : kTeamRoles;
    return Card(
      child: ListTile(
        title: Text(
            member.displayName.isEmpty ? member.email : member.displayName),
        subtitle: Text(
            '${member.email} · ${member.role}${member.isActive ? '' : ' · inactive'}'),
        trailing: editable
            ? Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  DropdownButton<String>(
                    value:
                        roles.contains(member.role) ? member.role : roles.first,
                    items: [
                      for (final role in roles)
                        DropdownMenuItem(value: role, child: Text(role))
                    ],
                    onChanged: (value) {
                      if (value != null && value != member.role) {
                          onRoleChanged(value);
                        }
                    },
                  ),
                  TextButton(
                    onPressed: onToggleActive,
                    child: Text(member.isActive ? 'Deactivate' : 'Reactivate'),
                  ),
                ],
              )
            : null,
      ),
    );
  }
}

class _InvitationList extends ConsumerWidget {
  const _InvitationList();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final invitations = ref.watch(teamInvitationsProvider);
    return invitations.when(
      loading: () => const CrmLoadingView(),
      error: (error, _) => CrmErrorView(
        message: crmErrorText(error),
        onRetry: () => ref.invalidate(teamInvitationsProvider),
      ),
      data: (list) {
        if (list.isEmpty) {
          return const Padding(
              padding: EdgeInsets.all(16),
              child: Text('No pending invitations.'));
        }
        return Column(
          children: [
            for (final invitation in list)
              ListTile(
                title: Text(invitation.email),
                subtitle: Text(invitation.role),
                trailing: TextButton(
                  onPressed: () async {
                    final repository = ref.read(teamRepositoryProvider);
                    final messenger = ScaffoldMessenger.of(context);
                    try {
                      await repository.revokeInvitation(invitation.id);
                      ref.invalidate(teamInvitationsProvider);
                    } catch (error) {
                      messenger.showSnackBar(
                        SnackBar(content: Text(crmErrorText(error))),
                      );
                    }
                  },
                  child: const Text('Revoke'),
                ),
              ),
          ],
        );
      },
    );
  }
}

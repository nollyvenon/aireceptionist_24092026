import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/companies/domain/company_models.dart';
import 'package:voicedesk_mobile/features/companies/presentation/providers/companies_providers.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/team/presentation/providers/team_providers.dart';

class CompaniesScreen extends ConsumerStatefulWidget {
  const CompaniesScreen({super.key});

  @override
  ConsumerState<CompaniesScreen> createState() => _CompaniesScreenState();
}

class _CompaniesScreenState extends ConsumerState<CompaniesScreen> {
  final _nameController = TextEditingController();
  String? _notice;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _nameController.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    final name = _nameController.text.trim();
    if (name.isEmpty) {
      setState(() => _error = 'Enter a company name.');
      return;
    }
    setState(() {
      _busy = true;
      _notice = null;
      _error = null;
    });
    try {
      await ref.read(companiesRepositoryProvider).create(name);
      if (!mounted) return;
      _nameController.clear();
      setState(() => _notice = 'Added $name.');
      ref.invalidate(companiesProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _delete(Company company) async {
    final confirmed = await confirmCrmDelete(context, itemName: company.name);
    if (!confirmed || !mounted) return;
    setState(() {
      _notice = null;
      _error = null;
    });
    try {
      await ref.read(companiesRepositoryProvider).delete(company.id);
      if (!mounted) return;
      setState(() => _notice = 'Deleted ${company.name}.');
      ref.invalidate(companiesProvider);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    final access = ref.watch(crmAccessProvider);
    final companies = ref.watch(companiesProvider);

    return Scaffold(
      appBar: AppBar(title: const Text('Companies')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (access.canWrite) ...[
            TextField(
              key: const Key('company-name'),
              controller: _nameController,
              decoration: const InputDecoration(labelText: 'Company name'),
            ),
            const SizedBox(height: 8),
            FilledButton(
              key: const Key('save-company'),
              onPressed: _busy ? null : _create,
              child: const Text('Save company'),
            ),
            if (_notice != null) CrmNotice(text: _notice!),
            if (_error != null) CrmNotice(text: _error!, isError: true),
            const Divider(height: 32),
          ],
          TextField(
            key: const Key('company-search'),
            decoration: const InputDecoration(
                labelText: 'Search companies', prefixIcon: Icon(Icons.search)),
            onChanged: (value) =>
                ref.read(companySearchProvider.notifier).state = value,
          ),
          const SizedBox(height: 12),
          companies.when(
            loading: () => const Padding(
                padding: EdgeInsets.all(24), child: CrmLoadingView()),
            error: (error, _) => CrmErrorView(
              message: crmErrorText(error),
              onRetry: () => ref.invalidate(companiesProvider),
            ),
            data: (page) {
              if (page.items.isEmpty) {
                return const CrmEmptyView(message: 'No companies yet');
              }
              return Column(
                children: [
                  for (final company in page.items)
                    ListTile(
                      key: Key('company-${company.id}'),
                      title: Text(company.name),
                      subtitle: Text(
                          '${company.industry ?? '-'} · ${company.website ?? '-'}'),
                      trailing: access.canDelete
                          ? IconButton(
                              key: Key('delete-company-${company.id}'),
                              tooltip: 'Delete ${company.name}',
                              icon: const Icon(Icons.delete_outline),
                              onPressed: () => _delete(company),
                            )
                          : null,
                    ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }
}

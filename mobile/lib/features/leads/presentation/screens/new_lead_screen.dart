import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';
import 'package:voicedesk_mobile/features/leads/data/leads_repository.dart';
import 'package:voicedesk_mobile/features/leads/presentation/providers/leads_providers.dart';

class NewLeadScreen extends ConsumerStatefulWidget {
  const NewLeadScreen({super.key});

  @override
  ConsumerState<NewLeadScreen> createState() => _NewLeadScreenState();
}

class _NewLeadScreenState extends ConsumerState<NewLeadScreen> {
  final _formKey = GlobalKey<FormState>();
  final _firstName = TextEditingController();
  final _email = TextEditingController();
  final _phone = TextEditingController();
  final _company = TextEditingController();
  final _source = TextEditingController();
  String? _error;
  bool _saving = false;

  @override
  void dispose() {
    for (final controller in [_firstName, _email, _phone, _company, _source]) {
      controller.dispose();
    }
    super.dispose();
  }

  String? _optional(TextEditingController controller) {
    final text = controller.text.trim();
    return text.isEmpty ? null : text;
  }

  Future<void> _save() async {
    if (!(_formKey.currentState?.validate() ?? false)) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(leadsRepositoryProvider).create(
            LeadDraft(
              firstName: _firstName.text.trim(),
              email: _optional(_email),
              phone: _optional(_phone),
              companyName: _optional(_company),
              source: _optional(_source),
            ),
          );
      ref.invalidate(leadsProvider);
      if (!mounted) return;
      context.pop();
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('New lead')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextFormField(
              key: const Key('lead-first-name'),
              controller: _firstName,
              decoration: const InputDecoration(labelText: 'First name'),
              validator: (value) => (value == null || value.trim().isEmpty)
                  ? 'Enter a first name.'
                  : null,
            ),
            TextFormField(
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              decoration: const InputDecoration(labelText: 'Email'),
            ),
            TextFormField(
              controller: _phone,
              keyboardType: TextInputType.phone,
              decoration: const InputDecoration(labelText: 'Phone'),
            ),
            TextFormField(
              controller: _company,
              decoration: const InputDecoration(labelText: 'Company'),
            ),
            TextFormField(
              controller: _source,
              decoration: const InputDecoration(
                  labelText: 'Source', hintText: 'referral, website_form, ...'),
            ),
            const SizedBox(height: 16),
            if (_error != null) CrmNotice(text: _error!, isError: true),
            FilledButton(
              key: const Key('save-lead'),
              onPressed: _saving ? null : _save,
              child: const Text('Save lead'),
            ),
          ],
        ),
      ),
    );
  }
}

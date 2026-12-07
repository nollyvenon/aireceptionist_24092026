import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/leads/data/lead.dart';
import 'package:voicedesk_mobile/features/leads/presentation/leads_providers.dart';

/// Creates a lead. The backend scores it from what it holds, so the form asks only for what identifies a person.
class LeadFormScreen extends ConsumerStatefulWidget {
  const LeadFormScreen({super.key});

  @override
  ConsumerState<LeadFormScreen> createState() => _LeadFormScreenState();
}

class _LeadFormScreenState extends ConsumerState<LeadFormScreen> {
  final _formKey = GlobalKey<FormState>();
  final _firstName = TextEditingController();
  final _lastName = TextEditingController();
  final _email = TextEditingController();
  final _phone = TextEditingController();
  final _company = TextEditingController();
  final _source = TextEditingController();
  bool _submitting = false;

  @override
  void dispose() {
    for (final controller in [_firstName, _lastName, _email, _phone, _company, _source]) {
      controller.dispose();
    }
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    setState(() => _submitting = true);
    try {
      final lead = await ref.read(leadsRepositoryProvider).createLead(
            LeadDraft(
              firstName: _firstName.text.trim(),
              lastName: _lastName.text.trim(),
              email: _email.text.trim(),
              phone: _phone.text.trim(),
              companyName: _company.text.trim(),
              source: _source.text.trim(),
            ),
          );
      ref.invalidate(leadsListProvider);
      if (mounted) {
        context.go('/leads/${lead.id}');
      }
    } on ApiFailure catch (failure) {
      if (mounted) {
        showFailure(context, failure.message);
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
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
              maxLength: 100,
              decoration: const InputDecoration(labelText: 'First name'),
              validator: (value) => (value == null || value.trim().isEmpty) ? 'Enter a first name' : null,
            ),
            TextFormField(
              key: const Key('lead-last-name'),
              controller: _lastName,
              maxLength: 100,
              decoration: const InputDecoration(labelText: 'Last name (optional)'),
            ),
            TextFormField(
              key: const Key('lead-email'),
              controller: _email,
              keyboardType: TextInputType.emailAddress,
              maxLength: 255,
              decoration: const InputDecoration(labelText: 'Email (optional)'),
              validator: (value) {
                final text = value?.trim() ?? '';
                return text.isEmpty || text.contains('@') ? null : 'Enter a valid email address';
              },
            ),
            TextFormField(
              key: const Key('lead-phone'),
              controller: _phone,
              keyboardType: TextInputType.phone,
              maxLength: 20,
              decoration: const InputDecoration(labelText: 'Phone (optional)'),
            ),
            TextFormField(
              key: const Key('lead-company'),
              controller: _company,
              maxLength: 255,
              decoration: const InputDecoration(labelText: 'Company (optional)'),
            ),
            TextFormField(
              key: const Key('lead-source'),
              controller: _source,
              maxLength: 100,
              decoration: const InputDecoration(labelText: 'Source (optional)', hintText: 'Website, referral, ...'),
            ),
            const SizedBox(height: 16),
            FilledButton(
              key: const Key('save-lead-button'),
              onPressed: _submitting ? null : _submit,
              child: const Text('Create lead'),
            ),
          ],
        ),
      ),
    );
  }
}

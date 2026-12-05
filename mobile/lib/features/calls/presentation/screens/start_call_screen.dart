import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/core/network/api_failure.dart';
import 'package:voicedesk_mobile/core/widgets/status_views.dart';
import 'package:voicedesk_mobile/features/calls/data/call.dart';
import 'package:voicedesk_mobile/features/calls/presentation/calls_providers.dart';
import 'package:voicedesk_mobile/features/contacts/data/contacts_repository.dart';

/// Places an outbound call: pick a contact, a workspace number and the reason for the call.
class StartCallScreen extends ConsumerStatefulWidget {
  const StartCallScreen({super.key});

  @override
  ConsumerState<StartCallScreen> createState() => _StartCallScreenState();
}

class _StartCallScreenState extends ConsumerState<StartCallScreen> {
  static const _searchDelay = Duration(milliseconds: 350);
  static const _minSearchLength = 2;

  final _formKey = GlobalKey<FormState>();
  final _searchController = TextEditingController();
  final _purposeController = TextEditingController();
  Timer? _searchTimer;
  List<ContactSummary> _results = const [];
  String? _searchMessage;
  ContactSummary? _contact;
  String? _phoneNumberId;
  bool _submitting = false;

  @override
  void dispose() {
    _searchTimer?.cancel();
    _searchController.dispose();
    _purposeController.dispose();
    super.dispose();
  }

  void _onSearchChanged(String text) {
    _searchTimer?.cancel();
    _searchTimer = Timer(_searchDelay, () => _search(text.trim()));
  }

  Future<void> _search(String text) async {
    if (text.length < _minSearchLength) {
      setState(() {
        _results = const [];
        _searchMessage = null;
      });
      return;
    }
    try {
      final found = await ref.read(contactsRepositoryProvider).search(text);
      if (!mounted) {
        return;
      }
      setState(() {
        _results = found;
        _searchMessage = found.isEmpty ? 'No contacts match "$text".' : null;
      });
    } on ApiFailure catch (failure) {
      if (!mounted) {
        return;
      }
      setState(() {
        _results = const [];
        _searchMessage = failure.message;
      });
    }
  }

  void _selectContact(ContactSummary contact) {
    setState(() {
      _contact = contact;
      _results = const [];
      _searchMessage = null;
      _searchController.clear();
    });
  }

  /// The number the call is placed from: the one the user picked, or the first active number.
  String? _numberToCallFrom() {
    final loaded = ref.read(phoneNumbersProvider).valueOrNull?.data ?? const <PhoneNumber>[];
    final active = loaded.where((number) => number.isActive).toList();
    return _phoneNumberId ?? (active.isEmpty ? null : active.first.id);
  }

  Future<void> _submit() async {
    final valid = _formKey.currentState?.validate() ?? false;
    final contact = _contact;
    final phoneNumberId = _numberToCallFrom();
    if (contact == null) {
      showFailure(context, 'Choose a contact to call.');
      return;
    }
    if (phoneNumberId == null) {
      showFailure(context, 'Set up a phone number before placing a call.');
      return;
    }
    if (!valid) {
      return;
    }
    setState(() => _submitting = true);
    try {
      final call = await ref.read(callsRepositoryProvider).startOutbound(
            contactId: contact.id,
            phoneNumberId: phoneNumberId,
            purpose: _purposeController.text.trim(),
          );
      ref.invalidate(callsListProvider);
      if (!mounted) {
        return;
      }
      context.go('/calls/${call.id}');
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
    final numbers = ref.watch(phoneNumbersProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('New call')),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            if (_contact == null)
              TextField(
                key: const Key('contact-search'),
                controller: _searchController,
                decoration: const InputDecoration(
                  labelText: 'Find a contact',
                  hintText: 'Name, email or phone',
                  prefixIcon: Icon(Icons.search),
                ),
                onChanged: _onSearchChanged,
              )
            else
              Card(
                child: ListTile(
                  key: const Key('selected-contact'),
                  leading: const Icon(Icons.person),
                  title: Text(_contact!.displayName),
                  subtitle: Text(_contact!.phone ?? _contact!.email ?? 'No phone or email'),
                  trailing: IconButton(
                    tooltip: 'Choose another contact',
                    icon: const Icon(Icons.close),
                    onPressed: () => setState(() => _contact = null),
                  ),
                ),
              ),
            if (_searchMessage != null) Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text(_searchMessage!)),
            for (final contact in _results)
              ListTile(
                key: Key('contact-result-${contact.id}'),
                leading: const Icon(Icons.person_outline),
                title: Text(contact.displayName),
                subtitle: Text(contact.phone ?? contact.email ?? 'No phone or email'),
                onTap: () => _selectContact(contact),
              ),
            const SizedBox(height: 16),
            numbers.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => Text(ApiFailure.from(error).message),
              data: (result) {
                final active = result.data.where((number) => number.isActive).toList();
                if (active.isEmpty) {
                  return const Text('No active phone number is set up for this workspace.');
                }
                return DropdownButtonFormField<String>(
                  key: const Key('phone-number-field'),
                  decoration: const InputDecoration(labelText: 'Call from'),
                  initialValue: _numberToCallFrom(),
                  items: [
                    for (final number in active)
                      DropdownMenuItem(value: number.id, child: Text(number.number)),
                  ],
                  onChanged: (value) => setState(() => _phoneNumberId = value),
                );
              },
            ),
            const SizedBox(height: 16),
            TextFormField(
              key: const Key('purpose-field'),
              controller: _purposeController,
              maxLength: 200,
              decoration: const InputDecoration(
                labelText: 'Purpose of the call',
                hintText: 'Read to the caller at the start of the call',
              ),
              validator: (value) {
                final length = value?.trim().length ?? 0;
                if (length < 3) {
                  return 'Describe the purpose in at least 3 characters';
                }
                return null;
              },
            ),
            const SizedBox(height: 8),
            if (_contact == null)
              const Padding(
                padding: EdgeInsets.only(bottom: 8),
                child: Text('Choose a contact to call.'),
              ),
            FilledButton.icon(
              key: const Key('place-call-button'),
              onPressed: _submitting ? null : _submit,
              icon: _submitting
                  ? const SizedBox.square(dimension: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.phone),
              label: const Text('Place call'),
            ),
          ],
        ),
      ),
    );
  }
}

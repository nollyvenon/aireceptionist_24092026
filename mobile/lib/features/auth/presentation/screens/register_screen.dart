import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:voicedesk_mobile/app/providers/auth_provider.dart';

/// Turns a company name into the workspace slug the backend stores: lower case letters and digits joined by
/// single hyphens. Returns an empty string when the name has no letter or digit to keep.
String tenantSlugFor(String companyName) {
  return companyName.toLowerCase().replaceAll(RegExp('[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-+|-+$'), '');
}

/// Applies the backend's registration rules (UserRegister in app/schemas/schemas.py) before a request is sent.
/// The server stays the authority: it re-checks everything and its message is shown when it refuses.
String? passwordProblem(String value) {
  if (value.isEmpty) {
    return 'Password is required';
  }
  if (value.length < 8) {
    return 'Password must be at least 8 characters';
  }
  if (utf8.encode(value).length > 72) {
    return 'Password must be at most 72 bytes';
  }
  if (value == value.toLowerCase()) {
    return 'Password must contain an uppercase letter';
  }
  if (!RegExp('[0-9]').hasMatch(value)) {
    return 'Password must contain a digit';
  }
  return null;
}

class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _companyController = TextEditingController();

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _companyController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final authState = ref.watch(authProvider);
    final submitting = authState is AuthLoading;
    final errorMessage = authState is AuthError ? authState.message : null;

    ref.listen(authProvider, (previous, next) {
      if (next is AuthAuthenticated) {
        context.go('/dashboard');
      }
    });
    return Scaffold(
      appBar: AppBar(
        title: const Text('Create Account'),
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => context.go('/login'),
        ),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Sign Up for VoiceDesk',
                style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.bold,
                    ),
              ),
              const SizedBox(height: 20),
              TextFormField(
                controller: _companyController,
                decoration: const InputDecoration(
                  labelText: 'Company Name',
                  prefixIcon: Icon(Icons.business),
                ),
                validator: (value) {
                  if (value == null || value.trim().isEmpty) {
                    return 'Company name is required';
                  }
                  if (tenantSlugFor(value).isEmpty) {
                    return 'Company name needs at least one letter or number';
                  }
                  return null;
                },
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _emailController,
                decoration: const InputDecoration(
                  labelText: 'Email',
                  prefixIcon: Icon(Icons.email),
                ),
                keyboardType: TextInputType.emailAddress,
                validator: (value) {
                  if (value == null || value.isEmpty) {
                    return 'Email is required';
                  }
                  if (!value.contains('@')) {
                    return 'Invalid email';
                  }
                  return null;
                },
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _passwordController,
                decoration: const InputDecoration(
                  labelText: 'Password',
                  prefixIcon: Icon(Icons.lock),
                ),
                obscureText: true,
                validator: (value) => passwordProblem(value ?? ''),
              ),
              const SizedBox(height: 24),
              if (errorMessage != null) ...[
                Text(
                  errorMessage,
                  key: const Key('register-error'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
                const SizedBox(height: 12),
              ],
              ElevatedButton(
                key: const Key('register-submit'),
                onPressed: submitting ? null : _handleRegister,
                child: submitting
                    ? const SizedBox(
                        height: 20,
                        width: 20,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Text('Create Account'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  /// Creates the workspace and its first account. On success the auth state becomes authenticated and the
  /// router sends the user to the dashboard; on refusal the server's message is shown under the button.
  void _handleRegister() {
    if (!_formKey.currentState!.validate()) {
      return;
    }
    final companyName = _companyController.text.trim();
    ref.read(authProvider.notifier).register(<String, dynamic>{
      'email': _emailController.text.trim(),
      'password': _passwordController.text,
      'tenant_name': companyName,
      'tenant_slug': tenantSlugFor(companyName),
    });
  }
}

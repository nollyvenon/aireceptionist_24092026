import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import 'package:voicedesk_mobile/features/automations/data/automations_repository.dart';

final DateFormat _timeFormat = DateFormat('d MMM yyyy, HH:mm');

/// Shows a time in the device's local zone, or a dash when the API sent none.
String formatAutomationTime(DateTime? value) => value == null ? '—' : _timeFormat.format(value);

/// The message to show for a failed load. Only the repository's own messages are shown.
String automationErrorMessage(Object error, String fallback) {
  return error is AutomationsException ? error.message : fallback;
}

/// A failed load with a retry action.
class AutomationErrorView extends StatelessWidget {
  const AutomationErrorView({
    required this.message,
    required this.onRetry,
    super.key,
  });

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              message,
              key: const Key('automation-error-message'),
              textAlign: TextAlign.center,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
            const SizedBox(height: 12),
            TextButton(
              key: const Key('automation-retry'),
              onPressed: onRetry,
              child: const Text('Try again'),
            ),
          ],
        ),
      ),
    );
  }
}

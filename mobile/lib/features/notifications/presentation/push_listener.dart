import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/app/config/router.dart';
import 'package:voicedesk_mobile/features/notifications/data/push_gateway.dart';
import 'package:voicedesk_mobile/features/notifications/presentation/notifications_providers.dart';

/// Wraps the whole app. Starts push handling, shows a banner for pushes that arrive while the app is open,
/// and opens the conversation when a push is tapped.
class PushListener extends ConsumerStatefulWidget {
  const PushListener({required this.child, super.key});

  final Widget child;

  @override
  ConsumerState<PushListener> createState() => _PushListenerState();
}

class _PushListenerState extends ConsumerState<PushListener> {
  final List<StreamSubscription<PushMessage>> _subscriptions = [];

  @override
  void initState() {
    super.initState();
    final gateway = ref.read(pushGatewayProvider);
    if (gateway == null) {
      return;
    }
    // Subscribe before starting the SDK, so a tap that launched the app is not missed.
    _subscriptions
      ..add(gateway.foregroundMessages.listen(_showForeground))
      ..add(gateway.openedMessages.listen(_open));
    unawaited(ref.read(pushRegistrationProvider.notifier).restore());
  }

  @override
  void dispose() {
    for (final subscription in _subscriptions) {
      unawaited(subscription.cancel());
    }
    super.dispose();
  }

  void _showForeground(PushMessage message) {
    ref.invalidate(recentNotificationsProvider);
    final messenger = ScaffoldMessenger.maybeOf(context);
    if (messenger == null) {
      return;
    }
    final text = message.body.isEmpty ? message.title : '${message.title}: ${message.body}';
    messenger.showSnackBar(
      SnackBar(
        content: Text(text),
        action: message.conversationId == null
            ? null
            : SnackBarAction(label: 'Open', onPressed: () => _open(message)),
      ),
    );
  }

  void _open(PushMessage message) {
    final conversationId = message.conversationId;
    if (conversationId == null) {
      return;
    }
    // Push the conversation on top of the current screen, so its app bar offers a way back.
    ref.read(routerProvider).push('/inbox/${Uri.encodeComponent(conversationId)}');
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

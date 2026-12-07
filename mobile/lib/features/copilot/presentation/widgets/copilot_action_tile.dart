import 'package:flutter/material.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';

enum _Phase { idle, working, failed, done }

/// One record in a copilot list: its title, an action, and the reply once it arrives.
/// A failed request shows the server's reason, or a plain message when it sent none.
class CopilotActionTile<T> extends StatefulWidget {
  const CopilotActionTile({
    super.key,
    required this.item,
    required this.actionLabel,
    required this.run,
    required this.render,
  });

  final CopilotItem item;
  final String actionLabel;
  final Future<T> Function() run;
  final Widget Function(BuildContext context, T result) render;

  @override
  State<CopilotActionTile<T>> createState() => _CopilotActionTileState<T>();
}

class _CopilotActionTileState<T> extends State<CopilotActionTile<T>> {
  _Phase _phase = _Phase.idle;
  T? _result;
  String _error = '';

  Future<void> _generate() async {
    setState(() {
      _phase = _Phase.working;
      _error = '';
    });
    try {
      final result = await widget.run();
      if (!mounted) return;
      setState(() {
        _result = result;
        _phase = _Phase.done;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error is CopilotException ? error.message : 'The copilot could not respond. Try again later.';
        _phase = _Phase.failed;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final working = _phase == _Phase.working;
    final result = _result;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(widget.item.title, style: theme.textTheme.titleMedium),
            const SizedBox(height: 4),
            Text(widget.item.subtitle, style: theme.textTheme.bodySmall),
            const SizedBox(height: 12),
            ElevatedButton(
              onPressed: working ? null : _generate,
              child: Text(working ? 'Working…' : widget.actionLabel),
            ),
            if (_phase == _Phase.failed)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  _error,
                  key: const ValueKey('copilot-error'),
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
            if (_phase == _Phase.done && result != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: widget.render(context, result),
              ),
          ],
        ),
      ),
    );
  }
}

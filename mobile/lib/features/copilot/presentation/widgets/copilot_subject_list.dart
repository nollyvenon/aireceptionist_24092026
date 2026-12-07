import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/copilot/domain/copilot_models.dart';
import 'package:voicedesk_mobile/features/copilot/presentation/widgets/copilot_action_tile.dart';

/// The records of one kind, each with the copilot action for that kind.
class CopilotSubjectList<T> extends StatelessWidget {
  const CopilotSubjectList({
    super.key,
    required this.items,
    required this.emptyText,
    required this.actionLabel,
    required this.run,
    required this.render,
  });

  final AsyncValue<List<CopilotItem>> items;
  final String emptyText;
  final String actionLabel;
  final Future<T> Function(String id) run;
  final Widget Function(BuildContext context, T result) render;

  @override
  Widget build(BuildContext context) {
    return items.when(
      loading: () => const Center(child: CircularProgressIndicator()),
      error: (error, stackTrace) => const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text(
            'Your records could not be loaded. Try again later.',
            textAlign: TextAlign.center,
          ),
        ),
      ),
      data: (list) {
        if (list.isEmpty) {
          return Center(child: Text(emptyText));
        }
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            for (final item in list)
              CopilotActionTile<T>(
                key: ValueKey(item.id),
                item: item,
                actionLabel: actionLabel,
                run: () => run(item.id),
                render: render,
              ),
          ],
        );
      },
    );
  }
}

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:voicedesk_mobile/features/campaigns/domain/campaign_models.dart';
import 'package:voicedesk_mobile/features/campaigns/presentation/providers/campaigns_providers.dart';
import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';
import 'package:voicedesk_mobile/features/inbox/presentation/widgets/crm_states.dart';

/// The server accepts at most 92 days in one calendar request (MAX_CALENDAR_DAYS).
const int kCalendarMaxDays = 92;

DateTime _startOfDay(DateTime value) =>
    DateTime(value.year, value.month, value.day);

class CampaignCalendarScreen extends ConsumerStatefulWidget {
  const CampaignCalendarScreen({super.key});

  @override
  ConsumerState<CampaignCalendarScreen> createState() =>
      _CampaignCalendarScreenState();
}

class _CampaignCalendarScreenState
    extends ConsumerState<CampaignCalendarScreen> {
  late DateTime _from;
  late DateTime _to;
  List<CampaignCalendarItem>? _items;
  String? _error;
  bool _loading = false;

  @override
  void initState() {
    super.initState();
    final today = _startOfDay(DateTime.now());
    _from = today;
    _to = today.add(const Duration(days: 13));
    _load();
  }

  Future<void> _pick({required bool isFrom}) async {
    final initial = isFrom ? _from : _to;
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(2000),
      lastDate: DateTime(2100),
    );
    if (picked == null || !mounted) return;
    setState(() {
      if (isFrom) {
        _from = _startOfDay(picked);
      } else {
        _to = _startOfDay(picked);
      }
    });
  }

  Future<void> _load() async {
    if (_to.isBefore(_from)) {
      setState(
          () => _error = 'The end date must be on or after the start date.');
      return;
    }
    if (_to.difference(_from).inDays > kCalendarMaxDays) {
      setState(
          () => _error = 'Choose a range of $kCalendarMaxDays days or fewer.');
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final items = await ref
          .read(campaignsRepositoryProvider)
          .calendar(start: _from, end: _to);
      if (!mounted) return;
      setState(() => _items = items);
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = crmErrorText(error));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  String _formatDay(DateTime day) =>
      '${day.year.toString().padLeft(4, '0')}-${day.month.toString().padLeft(2, '0')}-${day.day.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Campaign calendar')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  key: const Key('calendar-from'),
                  onPressed: () => _pick(isFrom: true),
                  child: Text('From ${_formatDay(_from)}'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton(
                  key: const Key('calendar-to'),
                  onPressed: () => _pick(isFrom: false),
                  child: Text('To ${_formatDay(_to)}'),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          FilledButton(
            key: const Key('show-calendar'),
            onPressed: _loading ? null : _load,
            child: const Text('Show calendar'),
          ),
          if (_error != null) CrmNotice(text: _error!, isError: true),
          const Divider(height: 24),
          if (_loading)
            const Padding(padding: EdgeInsets.all(24), child: CrmLoadingView()),
          if (!_loading && _items != null && _items!.isEmpty)
            const CrmEmptyView(message: 'Nothing is scheduled in this range.'),
          if (!_loading && _items != null)
            for (final item in _items!)
              ListTile(
                key: Key('calendar-item-${item.id}'),
                title: Text(item.name),
                subtitle: Text(
                  '${item.when?.toString().substring(0, 16) ?? 'No time'} · ${item.channel.toUpperCase()} · ${item.status}',
                ),
              ),
        ],
      ),
    );
  }
}

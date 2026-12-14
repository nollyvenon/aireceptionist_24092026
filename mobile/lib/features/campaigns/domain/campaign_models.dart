import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

const List<String> kCampaignChannels = ['sms', 'email', 'whatsapp'];

const Map<String, String> kCampaignChannelLabels = {
  'sms': 'Text message',
  'email': 'Email',
  'whatsapp': 'WhatsApp',
};

const Map<String, String> kCampaignGoalLabels = {
  'reply': 'Replies',
  'appointment': 'Bookings'
};

/// Lowercase nouns used in goal progress lines, as on the web campaigns page.
const Map<String, String> kCampaignGoalNouns = {
  'reply': 'replies',
  'appointment': 'bookings'
};

class CampaignGoal {
  const CampaignGoal(
      {required this.type,
      required this.target,
      required this.achieved,
      required this.met});

  factory CampaignGoal.fromJson(Map<String, dynamic> json) => CampaignGoal(
        type: json['type'] as String? ?? '',
        target: crmInt(json['target']),
        achieved: crmInt(json['achieved']),
        met: json['met'] as bool? ?? false,
      );

  final String type;
  final int target;
  final int achieved;
  final bool met;

  String get label =>
      '$achieved of $target ${kCampaignGoalNouns[type] ?? 'results'}${met ? ' (met)' : ''}';
}

class Campaign {
  const Campaign({
    required this.id,
    required this.name,
    required this.channel,
    required this.subject,
    required this.status,
    required this.segmentTag,
    required this.recipients,
    required this.trackedUrl,
    required this.goal,
  });

  factory Campaign.fromJson(Map<String, dynamic> json) {
    final segment = json['segment'];
    final recipients = json['recipients'];
    final goal = json['goal'];
    return Campaign(
      id: json['id'] as String,
      name: json['name'] as String? ?? '',
      channel: json['channel'] as String? ?? 'sms',
      subject: json['subject'] as String?,
      status: json['status'] as String? ?? 'draft',
      segmentTag: segment is Map ? crmText(segment['tag']) : null,
      recipients: recipients is Map
          ? {
              for (final entry in recipients.entries)
                entry.key.toString(): crmInt(entry.value)
            }
          : const {},
      trackedUrl: json['tracked_url'] as String?,
      goal: goal is Map<String, dynamic> ? CampaignGoal.fromJson(goal) : null,
    );
  }

  final String id;
  final String name;
  final String channel;
  final String? subject;
  final String status;
  final String? segmentTag;
  final Map<String, int> recipients;
  final String? trackedUrl;
  final CampaignGoal? goal;

  /// Statuses that allow Schedule (drafts only) and Pause/Resume/Cancel, as on the web page.
  bool get canSchedule => status == 'draft';
  bool get canPause => status == 'scheduled' || status == 'running';
  bool get canResume => status == 'paused';
  bool get canCancel =>
      const {'draft', 'scheduled', 'running', 'paused'}.contains(status);

  String get recipientsLabel =>
      'Sent ${recipients['sent'] ?? 0} · Skipped ${recipients['skipped'] ?? 0} · '
      'Failed ${recipients['failed'] ?? 0} · Pending ${recipients['pending'] ?? 0}';
}

class CampaignPage {
  const CampaignPage({required this.total, required this.items});

  factory CampaignPage.fromJson(Map<String, dynamic> json) => CampaignPage(
        total: crmInt(json['total']),
        items: crmItems(json['items']).map(Campaign.fromJson).toList(),
      );

  final int total;
  final List<Campaign> items;
}

class CampaignAudience {
  const CampaignAudience(
      {required this.matched, required this.eligible, required this.blocked});

  factory CampaignAudience.fromJson(Map<String, dynamic> json) {
    final blocked = json['blocked'];
    return CampaignAudience(
      matched: crmInt(json['matched']),
      eligible: crmInt(json['eligible']),
      blocked: blocked is Map
          ? {for (final e in blocked.entries) e.key.toString(): crmInt(e.value)}
          : const {},
    );
  }

  final int matched;
  final int eligible;
  final Map<String, int> blocked;
}

class CampaignCalendarItem {
  const CampaignCalendarItem({
    required this.id,
    required this.name,
    required this.channel,
    required this.status,
    required this.when,
  });

  factory CampaignCalendarItem.fromJson(Map<String, dynamic> json) =>
      CampaignCalendarItem(
        id: json['id'] as String,
        name: json['name'] as String? ?? '',
        channel: json['channel'] as String? ?? '',
        status: json['status'] as String? ?? '',
        when: crmDateTime(json['when']),
      );

  final String id;
  final String name;
  final String channel;
  final String status;
  final DateTime? when;
}

class AiCampaignDraft {
  const AiCampaignDraft(
      {required this.subject, required this.body, required this.note});

  factory AiCampaignDraft.fromJson(Map<String, dynamic> json) =>
      AiCampaignDraft(
        subject: json['subject'] as String? ?? '',
        body: json['body'] as String? ?? '',
        note: json['note'] as String? ?? '',
      );

  final String subject;
  final String body;
  final String note;
}

/// Tracking and conversion-goal fields. Empty fields are not sent, as on the web page.
class CampaignTrackingDraft {
  const CampaignTrackingDraft({
    this.targetUrl,
    this.utmSource,
    this.utmMedium,
    this.utmCampaign,
    this.utmContent,
    this.goalType,
    this.goalTarget,
  });

  final String? targetUrl;
  final String? utmSource;
  final String? utmMedium;
  final String? utmCampaign;
  final String? utmContent;
  final String? goalType;
  final int? goalTarget;

  Map<String, dynamic> toJson() => {
        if (targetUrl != null) 'target_url': targetUrl,
        if (utmSource != null) 'utm_source': utmSource,
        if (utmMedium != null) 'utm_medium': utmMedium,
        if (utmCampaign != null) 'utm_campaign': utmCampaign,
        if (utmContent != null) 'utm_content': utmContent,
        if (goalType != null) 'goal_type': goalType,
        if (goalType != null) 'goal_target': goalTarget,
      };
}

class CampaignDraft {
  const CampaignDraft({
    required this.name,
    required this.channel,
    required this.body,
    this.subject,
    this.segmentTag,
    this.tracking = const CampaignTrackingDraft(),
  });

  final String name;
  final String channel;
  final String body;
  final String? subject;
  final String? segmentTag;
  final CampaignTrackingDraft tracking;

  Map<String, dynamic> toJson() => {
        'name': name,
        'channel': channel,
        'body': body,
        'segment':
            segmentTag == null ? <String, dynamic>{} : {'tag': segmentTag},
        if (channel == 'email' && subject != null) 'subject': subject,
        ...tracking.toJson(),
      };
}

/// Copilot replies and the records they are asked about. Each reply is text for a person to read;
/// nothing is changed or sent from the app.

/// Raised when a copilot request is refused, fails, or returns something the app cannot read.
class CopilotException implements Exception {
  const CopilotException(this.message);

  final String message;

  @override
  String toString() => message;
}

class CopilotSuggestion {
  const CopilotSuggestion({required this.title, required this.rationale, required this.channel});

  final String title;
  final String rationale;
  final String channel;

  factory CopilotSuggestion.fromJson(Map<String, dynamic> json) => CopilotSuggestion(
        title: readString(json, 'title'),
        rationale: readString(json, 'rationale'),
        channel: readString(json, 'channel'),
      );
}

class NextActionsResult {
  const NextActionsResult({required this.suggestions, required this.note});

  final List<CopilotSuggestion> suggestions;
  final String note;

  factory NextActionsResult.fromJson(Map<String, dynamic> json) => NextActionsResult(
        suggestions: readList(json, 'suggestions')
            .map((item) => CopilotSuggestion.fromJson(readMap(item)))
            .toList(growable: false),
        note: readString(json, 'note'),
      );
}

class CallSummaryResult {
  const CallSummaryResult({required this.summary, required this.note});

  final String summary;
  final String note;

  factory CallSummaryResult.fromJson(Map<String, dynamic> json) => CallSummaryResult(
        summary: readString(json, 'summary'),
        note: readString(json, 'note'),
      );
}

class ReplyDraftResult {
  const ReplyDraftResult({required this.channel, required this.subject, required this.body, required this.note});

  final String channel;
  final String subject;
  final String body;
  final String note;

  factory ReplyDraftResult.fromJson(Map<String, dynamic> json) => ReplyDraftResult(
        channel: readString(json, 'channel'),
        subject: readString(json, 'subject'),
        body: readString(json, 'body'),
        note: readString(json, 'note'),
      );
}

/// A record the copilot can be asked about: a lead, a deal, a call or a conversation.
class CopilotItem {
  const CopilotItem({required this.id, required this.title, required this.subtitle});

  final String id;
  final String title;
  final String subtitle;
}

String readString(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is String) return value;
  throw CopilotException('The copilot reply is missing "$key". Try again.');
}

List<dynamic> readList(Map<String, dynamic> json, String key) {
  final value = json[key];
  if (value is List) return value;
  throw CopilotException('The copilot reply is missing "$key". Try again.');
}

Map<String, dynamic> readMap(dynamic value) {
  if (value is Map<String, dynamic>) return value;
  throw const CopilotException('The copilot reply has an unexpected shape. Try again.');
}

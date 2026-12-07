import 'package:voicedesk_mobile/core/data/json_values.dart';

/// Deal statuses, as the backend's DealStatusEnum defines them.
abstract final class DealStatus {
  static const open = 'open';
  static const won = 'won';
  static const lost = 'lost';
  static const filterOptions = [open, won, lost];
}

/// One stage of a pipeline and the probability it implies.
class PipelineStage {
  const PipelineStage({required this.key, required this.name, required this.probability});

  final String key;
  final String name;
  final int probability;

  factory PipelineStage.fromJson(Map<String, dynamic> json) {
    return PipelineStage(
      key: readString(json, 'key'),
      name: readString(json, 'name'),
      probability: readInt(json, 'probability'),
    );
  }
}

/// A sales pipeline with its ordered stages.
class Pipeline {
  const Pipeline({required this.id, required this.name, required this.stages});

  final String id;
  final String name;
  final List<PipelineStage> stages;

  /// The display name of a stage key, or the key itself when the stage was renamed or removed.
  String stageName(String key) {
    for (final stage in stages) {
      if (stage.key == key) {
        return stage.name;
      }
    }
    return key;
  }

  factory Pipeline.fromJson(Map<String, dynamic> json) {
    final rawStages = json['stages'];
    return Pipeline(
      id: readString(json, 'id'),
      name: readString(json, 'name'),
      stages: rawStages is List
          ? rawStages.map((item) => PipelineStage.fromJson(asJsonMap(item))).toList(growable: false)
          : const [],
    );
  }
}

/// A deal, as returned by `GET /v1/deals` and `GET /v1/deals/{id}`.
class Deal {
  const Deal({
    required this.id,
    required this.pipelineId,
    required this.title,
    required this.stageKey,
    required this.currency,
    required this.probability,
    required this.status,
    required this.stageHistory,
    this.amount,
    this.lostReason,
    this.contactId,
    this.companyId,
    this.expectedCloseDate,
    this.closedAt,
    this.createdAt,
  });

  final String id;
  final String pipelineId;
  final String title;
  final String stageKey;
  final String currency;
  final int probability;
  final String status;
  final List<Map<String, dynamic>> stageHistory;
  final double? amount;
  final String? lostReason;
  final String? contactId;
  final String? companyId;
  final DateTime? expectedCloseDate;
  final DateTime? closedAt;
  final DateTime? createdAt;

  bool get isOpen => status == DealStatus.open;

  factory Deal.fromJson(Map<String, dynamic> json) {
    final history = json['stage_history'];
    return Deal(
      id: readString(json, 'id'),
      pipelineId: readString(json, 'pipeline_id'),
      title: readString(json, 'title'),
      stageKey: readString(json, 'stage_key'),
      currency: readOptionalString(json, 'currency') ?? 'USD',
      probability: readInt(json, 'probability'),
      status: readString(json, 'status'),
      stageHistory: history is List
          ? history.map((item) => Map<String, dynamic>.from(asJsonMap(item))).toList(growable: false)
          : const [],
      amount: readOptionalDecimal(json, 'amount'),
      lostReason: readOptionalString(json, 'lost_reason'),
      contactId: readOptionalString(json, 'contact_id'),
      companyId: readOptionalString(json, 'company_id'),
      expectedCloseDate: _readDate(json, 'expected_close_date'),
      closedAt: readOptionalDateTime(json, 'closed_at'),
      createdAt: readOptionalDateTime(json, 'created_at'),
    );
  }
}

/// The pipeline forecast in one currency.
class Forecast {
  const Forecast({
    required this.currency,
    required this.openDeals,
    required this.openAmount,
    required this.weightedOpenAmount,
    required this.wonDeals,
    required this.wonAmount,
    required this.lostDeals,
    this.winRatePercent,
  });

  final String currency;
  final int openDeals;
  final double openAmount;
  final double weightedOpenAmount;
  final int wonDeals;
  final double wonAmount;
  final int lostDeals;
  final double? winRatePercent;

  factory Forecast.fromJson(Map<String, dynamic> json) {
    return Forecast(
      currency: readString(json, 'currency'),
      openDeals: readInt(json, 'open_deals'),
      openAmount: readOptionalDecimal(json, 'open_amount') ?? 0,
      weightedOpenAmount: readOptionalDecimal(json, 'weighted_open_amount') ?? 0,
      wonDeals: readInt(json, 'won_deals'),
      wonAmount: readOptionalDecimal(json, 'won_amount') ?? 0,
      lostDeals: readInt(json, 'lost_deals'),
      winRatePercent: readOptionalDecimal(json, 'win_rate_percent'),
    );
  }
}

/// Formats an amount with its ISO currency code, for example "USD 1200.00".
String formatMoney(double? amount, String currency) {
  return amount == null ? '-' : '$currency ${amount.toStringAsFixed(2)}';
}

DateTime? _readDate(Map<String, dynamic> json, String key) {
  final value = readOptionalString(json, key);
  if (value == null || value.isEmpty) {
    return null;
  }
  return DateTime.tryParse(value);
}

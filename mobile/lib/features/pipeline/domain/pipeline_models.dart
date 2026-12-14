import 'package:voicedesk_mobile/features/inbox/data/crm_http.dart';

class PipelineStage {
  const PipelineStage(
      {required this.key, required this.name, required this.probability});

  factory PipelineStage.fromJson(Map<String, dynamic> json) => PipelineStage(
        key: json['key'] as String,
        name: json['name'] as String? ?? json['key'] as String,
        probability: crmInt(json['probability']),
      );

  final String key;
  final String name;
  final int probability;
}

class Pipeline {
  const Pipeline({required this.id, required this.name, required this.stages});

  factory Pipeline.fromJson(Map<String, dynamic> json) => Pipeline(
        id: json['id'] as String,
        name: json['name'] as String? ?? '',
        stages: crmItems(json['stages']).map(PipelineStage.fromJson).toList(),
      );

  final String id;
  final String name;
  final List<PipelineStage> stages;
}

class Deal {
  const Deal({
    required this.id,
    required this.pipelineId,
    required this.title,
    required this.stageKey,
    required this.amount,
    required this.currency,
    required this.status,
    required this.probability,
  });

  factory Deal.fromJson(Map<String, dynamic> json) => Deal(
        id: json['id'] as String,
        pipelineId: json['pipeline_id'] as String? ?? '',
        title: json['title'] as String? ?? '',
        stageKey: json['stage_key'] as String? ?? '',
        // Amounts are decimal strings on the wire.
        amount: crmText(json['amount']),
        currency: json['currency'] as String? ?? 'USD',
        status: json['status'] as String? ?? 'open',
        probability: crmInt(json['probability']),
      );

  final String id;
  final String pipelineId;
  final String title;
  final String stageKey;
  final String? amount;
  final String currency;
  final String status;
  final int probability;

  String get amountLabel => amount == null ? 'No amount' : '$amount $currency';
}

class PipelineForecast {
  const PipelineForecast({
    required this.currency,
    required this.openDeals,
    required this.openAmount,
    required this.weightedOpenAmount,
    required this.wonAmount,
    required this.winRatePercent,
  });

  factory PipelineForecast.fromJson(Map<String, dynamic> json) =>
      PipelineForecast(
        currency: json['currency'] as String? ?? 'USD',
        openDeals: crmInt(json['open_deals']),
        openAmount: crmText(json['open_amount']) ?? '0',
        weightedOpenAmount: crmText(json['weighted_open_amount']) ?? '0',
        wonAmount: crmText(json['won_amount']) ?? '0',
        winRatePercent: crmText(json['win_rate_percent']),
      );

  final String currency;
  final int openDeals;
  final String openAmount;
  final String weightedOpenAmount;
  final String wonAmount;
  final String? winRatePercent;
}

class PipelineBoard {
  const PipelineBoard({required this.deals, required this.forecast});

  final List<Deal> deals;
  final PipelineForecast forecast;
}

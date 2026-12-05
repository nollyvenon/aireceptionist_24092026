import 'package:voicedesk_mobile/core/data/json_values.dart';

/// One page of a paginated list response: `{total, page, page_size, items}`.
class Page<T> {
  const Page({
    required this.total,
    required this.page,
    required this.pageSize,
    required this.items,
  });

  final int total;
  final int page;
  final int pageSize;
  final List<T> items;

  bool get hasMore => page * pageSize < total;

  factory Page.fromJson(Object? json, T Function(Map<String, dynamic> item) parseItem) {
    final map = asJsonMap(json);
    final rawItems = map['items'];
    if (rawItems is! List) {
      throw const FormatException('Page has no items list');
    }
    return Page<T>(
      total: readInt(map, 'total'),
      page: readInt(map, 'page', fallback: 1),
      pageSize: readInt(map, 'page_size', fallback: rawItems.length),
      items: rawItems.map((item) => parseItem(asJsonMap(item))).toList(growable: false),
    );
  }
}

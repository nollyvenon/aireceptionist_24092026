import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/format/formatters.dart';

void main() {
  group('formatters', () {
    test('a missing date shows as a dash in both date formats', () {
      expect(formatDateTime(null), '-');
      expect(formatLongDateTime(null), '-');
    });

    test('a date shows day, month and time in local time', () {
      final local = DateTime.utc(2026, 12, 4, 9, 5).toLocal();

      expect(formatDateTime(DateTime.utc(2026, 12, 4, 9, 5)), '4 Dec, ${_hhmm(local)}');
      expect(formatLongDateTime(DateTime.utc(2026, 12, 4, 9, 5)), '4 Dec 2026, ${_hhmm(local)}');
    });

    test('a call length shows minutes and seconds, adding hours past an hour', () {
      expect(formatDuration(0), '0:00');
      expect(formatDuration(65), '1:05');
      expect(formatDuration(3725), '1:02:05');
    });

    test('labelize turns a backend value into a sentence-case label', () {
      expect(labelize('on_hold'), 'On hold');
      expect(labelize('new'), 'New');
      expect(labelize('  '), '');
      expect(labelize(''), '');
    });
  });
}

String _hhmm(DateTime value) {
  return '${value.hour.toString().padLeft(2, '0')}:${value.minute.toString().padLeft(2, '0')}';
}

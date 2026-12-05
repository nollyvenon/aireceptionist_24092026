import 'package:intl/intl.dart';

/// Short local date and time, for example "4 Dec, 14:05". Null shows as a dash.
String formatDateTime(DateTime? value) {
  if (value == null) {
    return '-';
  }
  return DateFormat('d MMM, HH:mm').format(value.toLocal());
}

/// Full local date and time with the year, for detail screens.
String formatLongDateTime(DateTime? value) {
  if (value == null) {
    return '-';
  }
  return DateFormat('d MMM yyyy, HH:mm').format(value.toLocal());
}

/// Call length as m:ss, or h:mm:ss for calls over an hour.
String formatDuration(int seconds) {
  final duration = Duration(seconds: seconds);
  final hours = duration.inHours;
  final minutes = duration.inMinutes.remainder(60);
  final secs = duration.inSeconds.remainder(60);
  String twoDigits(int n) => n.toString().padLeft(2, '0');
  return hours > 0
      ? '$hours:${twoDigits(minutes)}:${twoDigits(secs)}'
      : '$minutes:${twoDigits(secs)}';
}

/// Turns a backend enum such as `on_hold` into a label such as "On hold".
String labelize(String value) {
  final spaced = value.replaceAll('_', ' ').trim();
  if (spaced.isEmpty) {
    return spaced;
  }
  return spaced[0].toUpperCase() + spaced.substring(1);
}

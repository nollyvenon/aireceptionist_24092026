import 'package:voicedesk_mobile/core/network/api_failure.dart';

/// Runs a request and turns any transport or server error into an [ApiFailure] the screens can show.
Future<T> guardedCall<T>(Future<T> Function() request) async {
  try {
    return await request();
  } catch (error) {
    throw ApiFailure.from(error);
  }
}

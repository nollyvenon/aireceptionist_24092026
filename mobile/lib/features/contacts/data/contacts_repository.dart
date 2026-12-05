import 'package:voicedesk_mobile/core/data/json_values.dart';
import 'package:voicedesk_mobile/core/data/page.dart';
import 'package:voicedesk_mobile/core/network/guarded_call.dart';
import 'package:voicedesk_mobile/core/services/api_client.dart';

/// A contact as needed to pick someone for an outbound call.
class ContactSummary {
  const ContactSummary({required this.id, required this.firstName, this.lastName, this.phone, this.email});

  final String id;
  final String firstName;
  final String? lastName;
  final String? phone;
  final String? email;

  String get displayName => [firstName, if (lastName != null && lastName!.isNotEmpty) lastName!].join(' ');

  factory ContactSummary.fromJson(Map<String, dynamic> json) {
    return ContactSummary(
      id: readString(json, 'id'),
      firstName: readString(json, 'first_name'),
      lastName: readOptionalString(json, 'last_name'),
      phone: readOptionalString(json, 'phone'),
      email: readOptionalString(json, 'email'),
    );
  }
}

/// Contact search. Used by the outbound call picker; results are not saved offline.
class ContactsRepository {
  ContactsRepository({required ApiClient api}) : _api = api;

  final ApiClient _api;

  Future<List<ContactSummary>> search(String text) {
    return guardedCall(() async {
      final response = await _api.get<Object?>(
        '/v1/contacts',
        queryParameters: {'search': text, 'page_size': 20},
      );
      final page = Page.fromJson(response.data, ContactSummary.fromJson);
      return page.items;
    });
  }
}

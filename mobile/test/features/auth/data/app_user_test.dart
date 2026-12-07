import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/core/permissions/app_role.dart';
import 'package:voicedesk_mobile/features/auth/data/app_user.dart';

void main() {
  group('AppUser.fromJson', () {
    test('reads the account the way GET /v1/auth/me returns it', () {
      final user = AppUser.fromJson({
        'id': 'u-1',
        'email': 'ada@example.com',
        'role': 'manager',
        'is_active': false,
        'first_name': 'Ada',
        'last_name': 'Lovelace',
      });

      expect(user.id, 'u-1');
      expect(user.email, 'ada@example.com');
      expect(user.role, AppRole.manager);
      expect(user.isActive, isFalse);
      expect(user.firstName, 'Ada');
      expect(user.lastName, 'Lovelace');
    });

    test('defaults to an active account with no name and an unknown role when those fields are absent', () {
      final user = AppUser.fromJson({'id': 'u-2', 'email': 'bob@example.com'});

      expect(user.role, AppRole.unknown);
      expect(user.isActive, isTrue);
      expect(user.firstName, isNull);
      expect(user.lastName, isNull);
    });
  });

  group('AppUser.displayName', () {
    const base = AppUser(id: 'u', email: 'ada@example.com', role: AppRole.manager, isActive: true);

    test('joins the first and last name', () {
      const user = AppUser(
        id: 'u',
        email: 'ada@example.com',
        role: AppRole.manager,
        isActive: true,
        firstName: 'Ada',
        lastName: 'Lovelace',
      );
      expect(user.displayName, 'Ada Lovelace');
    });

    test('uses whichever name is present', () {
      expect(_named(base, first: 'Ada').displayName, 'Ada');
      expect(_named(base, last: 'Lovelace').displayName, 'Lovelace');
    });

    test('falls back to the email when no name is set or the names are blank', () {
      expect(base.displayName, 'ada@example.com');
      expect(_named(base, first: '', last: '').displayName, 'ada@example.com');
    });
  });
}

AppUser _named(AppUser base, {String? first, String? last}) {
  return AppUser(
    id: base.id,
    email: base.email,
    role: base.role,
    isActive: base.isActive,
    firstName: first,
    lastName: last,
  );
}

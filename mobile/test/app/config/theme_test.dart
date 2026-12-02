import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:voicedesk_mobile/app/config/theme.dart';

void main() {
  group('AppTheme.lightTheme', () {
    test('uses Material 3, the light brightness and the brand primary colour', () {
      final theme = AppTheme.lightTheme;

      expect(theme.useMaterial3, isTrue);
      expect(theme.brightness, Brightness.light);
      expect(theme.primaryColor, AppTheme.primary);
      expect(theme.scaffoldBackgroundColor, AppTheme.lightBg);
    });

    test('styles cards, inputs and elevated buttons for the light surface', () {
      final theme = AppTheme.lightTheme;

      expect(theme.cardTheme.color, AppTheme.lightSurface);
      expect(theme.inputDecorationTheme.fillColor, const Color(0xFFF3F4F6));
      expect(theme.elevatedButtonTheme.style?.backgroundColor?.resolve(<WidgetState>{}), AppTheme.primary);
    });
  });

  group('AppTheme.darkTheme', () {
    test('uses Material 3, the dark brightness and the brand primary colour', () {
      final theme = AppTheme.darkTheme;

      expect(theme.useMaterial3, isTrue);
      expect(theme.brightness, Brightness.dark);
      expect(theme.primaryColor, AppTheme.primary);
      expect(theme.scaffoldBackgroundColor, AppTheme.darkBg);
    });

    test('styles cards, inputs and app bar for the dark surface', () {
      final theme = AppTheme.darkTheme;

      expect(theme.cardTheme.color, AppTheme.darkSurface);
      expect(theme.inputDecorationTheme.fillColor, AppTheme.darkSurface);
      expect(theme.appBarTheme.iconTheme?.color, Colors.white);
    });
  });
}

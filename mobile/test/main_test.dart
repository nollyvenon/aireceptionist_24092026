import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hive/hive.dart';
import 'package:voicedesk_mobile/core/cache/read_cache.dart';
import 'package:voicedesk_mobile/main.dart' as app;

const _pathChannel = MethodChannel('plugins.flutter.io/path_provider');
const _secureStorageChannel = MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

/// Advances fake time in steps. The sign-in screen animates, so waiting for the tree to go idle never returns.
Future<void> _settleFrames(WidgetTester tester) async {
  for (var step = 0; step < 10; step++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late Directory directory;

  setUp(() {
    directory = Directory.systemTemp.createTempSync('voicedesk_main_test');
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    // Hive.initFlutter() asks path_provider for the documents folder; point it at the temp folder.
    messenger.setMockMethodCallHandler(_pathChannel, (call) async {
      return directory.path;
    });
    // A fresh install has no stored session, so secure storage answers every read with nothing.
    messenger.setMockMethodCallHandler(_secureStorageChannel, (call) async => null);
  });

  tearDown(() async {
    final messenger = TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(_pathChannel, null);
    messenger.setMockMethodCallHandler(_secureStorageChannel, null);
    await Hive.close();
    directory.deleteSync(recursive: true);
  });

  testWidgets('main opens the read cache and shows the sign-in screen to a visitor', (tester) async {
    // main() does real file I/O (Hive), so it runs on the real event loop rather than the fake clock.
    await tester.runAsync(() => app.main());
    await _settleFrames(tester);

    expect(find.text('Sign In'), findsOneWidget);
    expect(Hive.isBoxOpen(HiveReadCache.boxName), isTrue);
  });

  testWidgets('the app is titled VoiceDesk AI and follows the system theme', (tester) async {
    await tester.runAsync(() => app.main());
    await _settleFrames(tester);

    final material = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(material.title, 'VoiceDesk AI');
    expect(material.themeMode, ThemeMode.system);
    expect(material.theme, isNotNull);
    expect(material.darkTheme, isNotNull);
  });
}

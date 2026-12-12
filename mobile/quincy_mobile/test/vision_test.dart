import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/vision_page.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  const channel = MethodChannel('sk.quincy.mobile/vision');
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  final chooseImage = find.byKey(const Key('vision-choose-image'));

  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  testWidgets(
    'shows a Slovak guess and preserves it when selection is cancelled',
    (tester) async {
      final pending = Completer<Map<String, Object?>>();
      var imports = 0;
      messenger.setMockMethodCallHandler(channel, (call) {
        expect(call.method, 'chooseImage');
        if (++imports == 1) return pending.future;
        return Future.value(null);
      });
      await tester.pumpWidget(const MaterialApp(home: VisionPage()));
      await tester.ensureVisible(chooseImage);
      await tester.tap(chooseImage);
      await tester.pump();
      expect(tester.widget<ButtonStyleButton>(chooseImage).onPressed, isNull);

      pending.complete({'label': 'jablko', 'uncertainty': 0.12});
      await tester.pumpAndSettle();
      expect(find.text('Možno je to jablko.'), findsOneWidget);

      await tester.ensureVisible(chooseImage);
      await tester.tap(chooseImage);
      await tester.pumpAndSettle();
      expect(imports, 2);
      expect(find.text('Možno je to jablko.'), findsOneWidget);
    },
  );

  testWidgets('a camera capture uses offline recognition', (tester) async {
    messenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'captureImage');
      return {'label': 'jablko', 'uncertainty': 0.12};
    });
    await tester.pumpWidget(const MaterialApp(home: VisionPage()));
    await tester.tap(find.text('Odfotiť kresbu'));
    await tester.pumpAndSettle();
    expect(find.text('Možno je to jablko.'), findsOneWidget);
  });

  testWidgets('lets Quincy abstain and encourages the child', (tester) async {
    messenger.setMockMethodCallHandler(channel, (_) async {
      return {'label': null, 'uncertainty': 0.74};
    });
    await tester.pumpWidget(const MaterialApp(home: VisionPage()));
    await tester.ensureVisible(chooseImage);
    await tester.tap(chooseImage);
    await tester.pumpAndSettle();
    expect(find.text('Zatiaľ si nie som istý.'), findsOneWidget);
    expect(find.text('Ďakujem za obrázok!'), findsOneWidget);
    expect(find.textContaining('Možno je to'), findsNothing);
  });

  testWidgets('an unreadable image has a friendly retry path', (tester) async {
    messenger.setMockMethodCallHandler(channel, (_) async {
      throw PlatformException(code: 'bad_image');
    });
    await tester.pumpWidget(const MaterialApp(home: VisionPage()));
    await tester.ensureVisible(chooseImage);
    await tester.tap(chooseImage);
    await tester.pumpAndSettle();
    expect(
      find.text('Obrázok sa nepodarilo otvoriť. Skús vybrať iný.'),
      findsOneWidget,
    );
    expect(tester.widget<ButtonStyleButton>(chooseImage).onPressed, isNotNull);
  });

  testWidgets('ignores a result after the page is closed', (tester) async {
    final pending = Completer<Map<String, Object?>>();
    messenger.setMockMethodCallHandler(channel, (_) => pending.future);
    await tester.pumpWidget(const MaterialApp(home: VisionPage()));
    await tester.ensureVisible(chooseImage);
    await tester.tap(chooseImage);
    await tester.pump();
    await tester.pumpWidget(const SizedBox.shrink());
    pending.complete({'label': 'jablko', 'uncertainty': 0.12});
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
}

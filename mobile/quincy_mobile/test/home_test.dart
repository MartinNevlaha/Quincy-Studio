import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/coloring_page.dart';
import 'package:mobile/main.dart';

void main() {
  testWidgets('a child can color without importing a package', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(const QuincyMobile());
    await tester.tap(find.text('Vyfarbuj'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Raketa'));
    await tester.pumpAndSettle();
    final page = tester.widget<ColoringPage>(find.byType(ColoringPage));
    expect(page.outline.paths, isNotEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('an adult can reach voice tools from the start screen', (
    tester,
  ) async {
    await tester.pumpWidget(const QuincyMobile());
    expect(find.byType(VoicePage), findsNothing);
    await tester.tap(find.text('Pre dospelých'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nahrať a prepísať hlas'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('voice-record')), findsOneWidget);
  });
}

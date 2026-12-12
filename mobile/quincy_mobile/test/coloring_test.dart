import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/coloring_page.dart';

void main() {
  test('outline fits mixed coordinates with equal scale and handles an empty drawing', () {
    final outline = DrawingOutline(const [
      [Offset(-2, 10), Offset(2, 12)],
    ]);
    expect(outline.paths.single.first.dx, closeTo(0.09, 1e-8));
    expect(outline.paths.single.last.dy, closeTo(0.705, 1e-8));
    expect(DrawingOutline([]).paths, isEmpty);
  });

  testWidgets('a child can select a color, add a line and undo it', (
    tester,
  ) async {
    final outline = DrawingOutline(const [
      [Offset.zero, Offset(1, 1)],
      [Offset(2, 2)],
    ]);
    await tester.pumpWidget(MaterialApp(home: ColoringPage(outline: outline)));
    final undo = find.byWidgetPredicate(
      (widget) => widget is IconButton && widget.tooltip == 'Späť posledný ťah',
    );
    expect(tester.widget<IconButton>(undo).onPressed, isNull);
    await tester.tap(find.text('Modrá'));
    await tester.pumpAndSettle();
    expect(
      tester
          .widget<ChoiceChip>(find.widgetWithText(ChoiceChip, 'Modrá'))
          .selected,
      isTrue,
    );
    final paper = find.byWidgetPredicate(
      (widget) => widget is GestureDetector && widget.onPanStart != null,
    );
    await tester.drag(paper, const Offset(-65, 50));
    await tester.pumpAndSettle();
    expect(tester.widget<IconButton>(undo).onPressed, isNotNull);
    await tester.tap(undo);
    await tester.pumpAndSettle();
    expect(tester.widget<IconButton>(undo).onPressed, isNull);
    await tester.tap(paper);
    await tester.pumpAndSettle();
    expect(tester.widget<IconButton>(undo).onPressed, isNotNull);
  });
}

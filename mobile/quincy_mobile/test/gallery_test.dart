import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/gallery_page.dart';
import 'package:mobile/package_library.dart';

class TestLibrary implements PackageLibrary {
  static const lesson = StudioPackage(
    id: '31a2daeb2c3d',
    title: 'Ovocie',
    language: 'sk',
    drawings: ['lc1fe00/L0D1.pmd'],
  );
  String? exported;
  String? drawing;

  @override
  Future<List<StudioPackage>> list() async => [];

  @override
  Future<StudioPackage?> importPackage() async => lesson;

  @override
  Future<bool> exportPackage(StudioPackage package) async {
    exported = package.id;
    return true;
  }

  @override
  Future<List<List<Offset>>> preview(String id, String path) async {
    drawing = path;
    return const [
      [Offset.zero, Offset(1, 1)],
    ];
  }
}

void main() {
  testWidgets(
    'a Studio import appears in the gallery, opens and can be exported',
    (tester) async {
      final library = TestLibrary();
      await tester.pumpWidget(MaterialApp(home: GalleryPage(library: library)));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Importovať .quincy'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Ovocie'));
      await tester.pumpAndSettle();
      expect(library.drawing, TestLibrary.lesson.drawings.single);
      expect(find.byKey(const Key('gallery-drawing')), findsOneWidget);
      await tester.tap(find.text('Exportovať .quincy'));
      await tester.pumpAndSettle();
      expect(library.exported, TestLibrary.lesson.id);
    },
  );
}

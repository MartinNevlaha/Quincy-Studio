import 'package:mobile/drawing_sequence.dart';

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:mobile/recordings.dart';
import 'package:mobile/stroke_player.dart';
import 'package:mobile/coloring_page.dart';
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
  TestLibrary([this.data = lesson]);
  final StudioPackage data;
  final plays = <Completer<void>>[];
  final paths = <String>[];
  int stops = 0;
  bool badSound = false;

  @override
  Future<void> playSound(String id, String path) {
    paths.add(path);
    if (badSound) throw PlatformException(code: 'bad_sound');
    plays.add(Completer<void>());
    return plays.last.future;
  }

  @override
  Future<void> stopSound() async {
    stops++;
  }

  String? exported;
  String? drawing;

  @override
  Future<List<StudioPackage>> list() async => [];

  @override
  Future<StudioPackage?> importPackage() async => data;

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
  const card = StudioPackage(
    id: '00aabbcc1122',
    title: 'Mikuláš',
    language: 'sk',
    drawings: ['q123456/L0D0.pmd', 'q123456/L0Q0C.pmd'],
    sounds: ['q123456/S00.snd', 'q123456/L0S0.snd', 'q123456/L0Q0A.snd'],
  );

  Future<void> openCard(WidgetTester tester, TestLibrary library) async {
    await tester.pumpWidget(MaterialApp(home: GalleryPage(library: library)));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Importovať .quincy'));
    await tester.pumpAndSettle();
    await tester.tap(find.text(library.data.title));
    await tester.pumpAndSettle();
  }

  test('matches the step or quiz within its own folder, regardless of extension case', () {
    const sounds = [
      'other/L0S1.snd',
      'one/S00.snd',
      'one/l0s1.SND',
      'one/L0Q0A.snd',
    ];
    expect(matchingSound(sounds, 'one/L0D1.PMD'), 'one/l0s1.SND');
    expect(matchingSound(sounds, 'one/L0Q0C.pmd'), 'one/L0Q0A.snd');
    expect(matchingSound([], 'one/L0D1.pmd'), isNull);
    expect(recordingLabel('one/L2Q3T.SND'), 'Pomôcka');
    expect(recordingLabel('one/L2Q3P.snd'), 'Hádanka');
  });

  test(
    'trajectory follows stroke order with a real pen lift and preserves dots',
    () {
      final outline = DrawingOutline(const [
        [Offset.zero, Offset(1, 0)],
        [Offset(1, 1)],
        [Offset(0, 1), Offset(0, 2)],
      ]);
      final timeline = StrokeTimeline(outline);
      expect(timeline.count, 3);
      expect(
        timeline.at(0).tip.dx,
        closeTo(outline.paths.first.first.dx, .0001),
      );
      expect(timeline.at(1).tip.dy, closeTo(outline.paths.last.last.dy, .0001));
      final steps = [for (int i = 0; i < 1000; i++) timeline.at(i / 1000)];
      expect(steps.any((s) => s.index == 1 && s.lifted), isTrue);
      expect(
        steps.any(
          (s) => s.index == 1 && !s.lifted && s.tip == outline.paths[1].first,
        ),
        isTrue,
      );
      expect(
        timeline.duration(2).inMilliseconds,
        closeTo(timeline.duration(1).inMilliseconds / 2, 1),
      );
    },
  );

  testWidgets(
    'stop, restart and leaving the gallery cancel sound, including late completions',
    (tester) async {
      final library = TestLibrary(card);
      await openCard(tester, library);
      final sound = find.byKey(const Key('sound-toggle'));
      await tester.tap(sound);
      await tester.pump();
      expect(library.paths.single, card.sounds[1]);
      expect(find.text('Zastaviť'), findsOneWidget);
      await tester.tap(sound);
      await tester.pump();
      expect(library.stops, 1);
      await tester.tap(sound);
      await tester.pump();
      library.plays.first.complete();
      await tester.pump();
      expect(find.text('Zastaviť'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(library.stops, 2);
      library.plays.last.complete();
      await tester.pump();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'pause, restart and new drawing reset the playhead and change sound',
    (tester) async {
      final library = TestLibrary(card);
      await openCard(tester, library);
      final play = find.byKey(const Key('stroke-toggle'));
      double progress() =>
          tester.widget<Slider>(find.byKey(const Key('stroke-progress'))).value;
      await tester.tap(play);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 850));
      expect(progress(), greaterThan(0));
      await tester.tap(play);
      await tester.pump();
      final paused = progress();
      await tester.pump(const Duration(milliseconds: 500));
      expect(progress(), paused);
      await tester.tap(find.byTooltip('Od začiatku'));
      await tester.pump();
      expect(progress(), lessThan(paused));
      await tester.pumpAndSettle();
      expect(find.text('Hotovo'), findsOneWidget);
      await tester.tap(find.byKey(const Key('sound-toggle')));
      await tester.pump();
      await tester.tap(find.byKey(const Key('drawing-select')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Odpoveď').last);
      await tester.pumpAndSettle();
      expect(progress(), 0);
      expect(library.stops, 1);
      expect(library.drawing, card.drawings.last);
      await tester.tap(find.byKey(const Key('sound-toggle')));
      await tester.pump();
      expect(library.paths.last, card.sounds.last);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await tester.pump();
      expect(library.stops, 2);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    },
  );

  testWidgets('audio-only imports survive failed audio with a useful message', (
    tester,
  ) async {
    final library = TestLibrary(
      const StudioPackage(
        id: '00aabbcc1123',
        title: 'Hlas',
        language: 'sk',
        drawings: [],
        sounds: ['a/S00.snd'],
      ),
    )..badSound = true;
    await openCard(tester, library);
    await tester.tap(find.byKey(const Key('sound-toggle')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Nahrávka je poškodená'), findsOneWidget);
    expect(find.text('Prehrať'), findsOneWidget);
  });
  test(
    'sorts numerically within lessons, preserving separate answers and folders',
    () {
      final parts = drawingSequences([
        'a/L0D9.PMD',
        'a/L0D10.pmd',
        'a/L1D0.pmd',
        'a/L0Q0C.pmd',
        'b/L0D1.pmd',
        'b/S2.PMD',
        'b/S1.PMD',
      ]);
      expect(parts.length, 5);
      expect(parts['a/L0D9.PMD'], ['a/L0D9.PMD', 'a/L0D10.pmd']);
      expect(parts['b/S1.PMD'], ['b/S1.PMD', 'b/S2.PMD']);
      expect(
        matchingSound(['b/S00.snd', 'b/S02.snd'], 'b/S2.PMD', exact: true),
        'b/S02.snd',
      );
      expect(matchingSound(['b/S00.snd'], 'b/S2.PMD', exact: true), isNull);
    },
  );
  testWidgets(
    'button-paced PMDs stop at each boundary, with matching recordings',
    (tester) async {
      final library = TestLibrary(
        const StudioPackage(
          id: '00aabbcc1123',
          title: 'Had',
          language: 'sk',
          drawings: ['a/L0D0.pmd', 'a/L0D1.pmd', 'a/L0D2.pmd', 'a/L0Q0C.pmd'],
          sounds: ['a/L0S2.snd', 'a/L0S1.snd', 'a/L0S0.snd', 'a/S00.snd'],
        ),
      );
      await openCard(tester, library);
      final play = find.byKey(const Key('stroke-toggle'));
      double progress() =>
          tester.widget<Slider>(find.byKey(const Key('stroke-progress'))).value;
      for (int i = 0; i < 3; i++) {
        final before = progress();
        await tester.tap(play);
        await tester.pumpAndSettle();
        expect(library.paths.last, 'a/L0S$i.snd');
        expect(progress(), greaterThan(before));
        if (i != 2) {
          expect(find.text('Ďalší krok'), findsOneWidget);
          expect(progress(), lessThan(1));
        }
      }
      expect(progress(), 1);
      expect(find.text('Hotovo'), findsOneWidget);
      expect(library.paths.length, 3);
      await tester.tap(find.byTooltip('Vypnúť hlas pri kreslení'));
      await tester.pump();
      await tester.tap(play);
      await tester.pumpAndSettle();
      expect(library.paths.length, 3);
      expect(progress(), lessThan(1));
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'Spelling keeps the picture, retries a wrong letter and follows every PMD',
    (tester) async {
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      const path = 'cat0000/';
      final turns = [
        for (final (i, key) in ['M', 'A', 'C', 'K', 'A'].indexed)
          LetterTurn(
            key,
            '${path}K$i.pmd',
            'right$i',
            'wrong$i',
            'hint$i',
            'start',
          ),
      ];
      final library = TestLibrary(
        StudioPackage(
          id: '512e6db8407e',
          title: 'mačka',
          language: 'sk',
          drawings: ['${path}S1.pmd', for (final t in turns) t.drawing],
          spelling: {path: turns},
        ),
      );
      await tester.pumpWidget(MaterialApp(home: GalleryPage(library: library)));
      await tester.pumpAndSettle();
      Future<void> tap(String caption) async {
        final button = find.text(caption);
        await tester.ensureVisible(button);
        await tester.tap(button);
        await tester.pumpAndSettle();
      }

      await tap('Importovať .quincy');
      await tap('mačka');
      await tap('Hláskovať názov obrázka');
      expect(library.paths.last, 'start');
      expect(find.text('Písmeno 1 z 5'), findsOneWidget);
      await tap('C');
      expect(find.text('Písmeno 1 z 5'), findsOneWidget);
      expect(library.paths.last, 'wrong0');
      await tap('Pomôcka');
      expect(find.text('Skús písmeno M.'), findsOneWidget);
      expect(library.paths.last, 'hint0');
      for (final (i, t) in turns.indexed) {
        await tap(t.letter);
        expect(library.paths.last, 'right$i');
      }
      expect(find.text('Výborne, slovo je celé!'), findsOneWidget);
      await tap('Ešte raz');
      expect(find.text('Písmeno 1 z 5'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(library.stops, greaterThan(0));
      expect(tester.takeException(), isNull);
    },
  );
}

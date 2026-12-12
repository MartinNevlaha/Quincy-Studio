import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:mobile/learning_page.dart';
import 'package:mobile/quincy_teacher.dart';
import 'package:mobile/speech_output.dart';

class TestProgressStore implements ProgressStore {
  TeacherProgress progress = const TeacherProgress();

  @override
  Future<TeacherProgress> load() async => progress;

  @override
  Future<TeacherProgress> setAge(int age) async =>
      progress = progress.withAge(age);

  @override
  Future<TeacherProgress> record(StudyTopic topic, bool correct) async =>
      progress = progress.record(topic, correct);
}

class RecordingSpeech implements SpeechOutput {
  final List<String> spoken = [];

  @override
  Future<void> speak(String text) async => spoken.add(text);

  @override
  Future<void> stop() async {}
}

void main() {
  test('age and a weak topic change difficulty and what to practice', () {
    const teacher = QuincyTeacher();
    final letters = const TeacherProgress(age: 7)
        .record(StudyTopic.letters, false)
        .record(StudyTopic.letters, false);
    expect(teacher.level(const TeacherProgress(age: 3), StudyTopic.numbers), 1);
    expect(teacher.level(letters, StudyTopic.numbers), 3);
    expect(teacher.level(letters, StudyTopic.letters), 2);
    expect(teacher.recommended(letters), StudyTopic.letters);
    final question = teacher.question(StudyTopic.letters, letters, Random(42));
    expect(question.choices.toSet().length, question.choices.length);
    expect(question.choices, contains(question.answer));
  });

  testWidgets('a correct answer persists and gives positive feedback', (
    tester,
  ) async {
    final store = TestProgressStore();
    await tester.pumpWidget(
      MaterialApp(
        home: LearningPage(store: store, random: Random(42)),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Čísla').first);
    await tester.pumpAndSettle();
    final question = const QuincyTeacher().question(
      StudyTopic.numbers,
      store.progress,
      Random(42),
    );
    await tester.tap(find.widgetWithText(OutlinedButton, question.answer));
    await tester.pumpAndSettle();
    expect(store.progress.stats(StudyTopic.numbers).correct, 1);
    expect(find.text('Výborne, podarilo sa!'), findsOneWidget);
  });

  testWidgets('reads the name of a letter and its example after a mistake', (
    tester,
  ) async {
    final store = TestProgressStore();
    final speech = RecordingSpeech();
    final question = const QuincyTeacher().question(
      StudyTopic.letters,
      store.progress,
      Random(2),
    );
    expect(question.answer, 'Š');

    await tester.pumpWidget(
      MaterialApp(
        home: LearningPage(store: store, speech: speech, random: Random(2)),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Písmená').first);
    await tester.pumpAndSettle();
    final wrong = question.choices.firstWhere((choice) => choice != 'Š');
    await tester.tap(find.widgetWithText(OutlinedButton, wrong));
    await tester.pumpAndSettle();

    final listen = find.text('Vypočuť');
    await tester.ensureVisible(listen);
    await tester.pumpAndSettle();
    await tester.tap(listen);
    await tester.pumpAndSettle();

    expect(speech.spoken, [
      'Skúsime to spolu. Počúvaj slovo šarkan. Prvé písmeno sa volá eš.',
    ]);
    expect(
      find.text('Skúsime to spolu. Slovo šarkan sa začína na písmeno Š.'),
      findsOneWidget,
    );
    expect(store.progress.stats(StudyTopic.letters).attempts, 1);
    expect(store.progress.stats(StudyTopic.letters).correct, 0);
  });
}

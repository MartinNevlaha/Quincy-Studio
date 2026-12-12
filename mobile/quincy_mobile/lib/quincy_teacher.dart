import 'dart:math';

import 'package:flutter/services.dart';

enum StudyTopic {
  numbers('Čísla'),
  letters('Písmená');

  const StudyTopic(this.title);

  final String title;
}

class TopicProgress {
  const TopicProgress({this.attempts = 0, this.correct = 0});

  final int attempts;
  final int correct;

  double get accuracy => attempts == 0 ? 0 : correct / attempts;
}

class TeacherProgress {
  const TeacherProgress({this.age = 5, this.topics = const {}});

  factory TeacherProgress.fromMessage(Map<Object?, Object?> data) {
    final topics = <StudyTopic, TopicProgress>{};
    final rawTopics = data['topics'] as Map<Object?, Object?>? ?? {};
    for (final topic in StudyTopic.values) {
      final raw = rawTopics[topic.name] as Map<Object?, Object?>? ?? {};
      topics[topic] = TopicProgress(
        attempts: raw['attempts'] as int? ?? 0,
        correct: raw['correct'] as int? ?? 0,
      );
    }
    return TeacherProgress(age: data['age'] as int? ?? 5, topics: topics);
  }

  final int age;
  final Map<StudyTopic, TopicProgress> topics;

  TopicProgress stats(StudyTopic topic) =>
      topics[topic] ?? const TopicProgress();

  TeacherProgress withAge(int age) => TeacherProgress(age: age, topics: topics);

  TeacherProgress record(StudyTopic topic, bool correct) {
    final previous = stats(topic);
    return TeacherProgress(
      age: age,
      topics: {
        ...topics,
        topic: TopicProgress(
          attempts: previous.attempts + 1,
          correct: previous.correct + (correct ? 1 : 0),
        ),
      },
    );
  }
}

abstract interface class ProgressStore {
  Future<TeacherProgress> load();
  Future<TeacherProgress> setAge(int age);
  Future<TeacherProgress> record(StudyTopic topic, bool correct);
}

class AndroidProgressStore implements ProgressStore {
  const AndroidProgressStore();

  static const _channel = MethodChannel('sk.quincy.mobile/progress');

  Future<TeacherProgress> _call(
    String method, [
    Map<String, Object>? arguments,
  ]) async {
    final data = await _channel.invokeMapMethod<Object?, Object?>(
      method,
      arguments,
    );
    return TeacherProgress.fromMessage(data ?? {});
  }

  @override
  Future<TeacherProgress> load() => _call('load');

  @override
  Future<TeacherProgress> setAge(int age) => _call('setAge', {'age': age});

  @override
  Future<TeacherProgress> record(StudyTopic topic, bool correct) =>
      _call('record', {'topic': topic.name, 'correct': correct});
}

class ExerciseQuestion {
  const ExerciseQuestion({
    required this.prompt,
    required this.answer,
    required this.choices,
    this.cue,
    this.letterName,
    this.dots = 0,
  });

  final String prompt;
  final String answer;
  final List<String> choices;
  final String? cue;
  final String? letterName;
  final int dots;

  String feedback(bool correct, {bool spoken = false}) {
    if (correct) return 'Výborne, podarilo sa!';
    const help = 'Skúsime to spolu.';
    final word = cue;
    final name = letterName;
    if (word != null && name != null) {
      return spoken
          ? '$help Počúvaj slovo $word. Prvé písmeno sa volá $name.'
          : '$help Slovo $word sa začína na písmeno $answer.';
    }
    return '$help Správna odpoveď je $answer.';
  }
}

class QuincyTeacher {
  const QuincyTeacher();

  static const _letters = {
    'A': (word: 'auto', name: 'a'),
    'D': (word: 'dom', name: 'dé'),
    'J': (word: 'jablko', name: 'jé'),
    'K': (word: 'kvet', name: 'ká'),
    'L': (word: 'lopta', name: 'el'),
    'M': (word: 'mačka', name: 'em'),
    'P': (word: 'pes', name: 'pé'),
    'R': (word: 'ryba', name: 'er'),
    'S': (word: 'slnko', name: 'es'),
    'Š': (word: 'šarkan', name: 'eš'),
    'V': (word: 'vlak', name: 'vé'),
    'Ž': (word: 'žaba', name: 'žé'),
  };

  int level(TeacherProgress progress, StudyTopic topic) {
    final base = progress.age <= 4 ? 1 : (progress.age <= 6 ? 2 : 3);
    final stats = progress.stats(topic);
    if (stats.attempts >= 2 && stats.accuracy < 0.6) return max(1, base - 1);
    if (stats.attempts >= 4 && stats.accuracy >= 0.85) return min(3, base + 1);
    return base;
  }

  StudyTopic recommended(TeacherProgress progress) {
    final weak =
        StudyTopic.values.where((topic) {
          final score = progress.stats(topic);
          return score.attempts >= 2 && score.accuracy < 0.7;
        }).toList()..sort(
          (first, second) => progress
              .stats(first)
              .accuracy
              .compareTo(progress.stats(second).accuracy),
        );
    if (weak.isNotEmpty) return weak.first;
    return progress.stats(StudyTopic.numbers).attempts <=
            progress.stats(StudyTopic.letters).attempts
        ? StudyTopic.numbers
        : StudyTopic.letters;
  }

  ExerciseQuestion question(
    StudyTopic topic,
    TeacherProgress progress,
    Random random,
  ) {
    final difficulty = level(progress, topic);
    final count = difficulty == 1 ? 3 : 4;
    if (topic == StudyTopic.letters) {
      final alphabet = _letters.keys
          .take(difficulty == 1 ? 7 : _letters.length)
          .toList();
      final answer = alphabet[random.nextInt(alphabet.length)];
      final letter = _letters[answer]!;
      return ExerciseQuestion(
        prompt: 'Ktorým písmenom sa začína toto slovo?',
        cue: letter.word,
        letterName: letter.name,
        answer: answer,
        choices: _choices(answer, alphabet, count, random),
      );
    }
    if (difficulty == 3) {
      final left = 1 + random.nextInt(9);
      final right = 1 + random.nextInt(9);
      final answer = '${left + right}';
      return ExerciseQuestion(
        prompt: 'Koľko je $left plus $right?',
        cue: '$left + $right',
        answer: answer,
        choices: _choices(
          answer,
          [
            for (int n = max(1, left + right - 3); n <= left + right + 3; n++)
              '$n',
          ],
          count,
          random,
        ),
      );
    }
    final maximum = difficulty == 1 ? 4 : 8;
    final dots = 1 + random.nextInt(maximum);
    final answer = '$dots';
    return ExerciseQuestion(
      prompt: 'Koľko bodiek vidíš?',
      dots: dots,
      answer: answer,
      choices: _choices(
        answer,
        [for (int n = 1; n <= maximum; n++) '$n'],
        count,
        random,
      ),
    );
  }

  List<String> _choices(
    String answer,
    List<String> pool,
    int count,
    Random random,
  ) {
    final other = pool.where((value) => value != answer).toList()
      ..shuffle(random);
    return [answer, ...other.take(count - 1)]..shuffle(random);
  }
}

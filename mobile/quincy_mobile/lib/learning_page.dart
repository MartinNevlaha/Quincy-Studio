import 'dart:async';
import 'dart:math';

import 'package:material_ui/material_ui.dart';

import 'quincy_teacher.dart';
import 'speech_output.dart';

class LearningPage extends StatefulWidget {
  const LearningPage({
    super.key,
    this.store = const AndroidProgressStore(),
    this.speech = const AndroidSpeechOutput(),
    this.random,
  });

  final ProgressStore store;
  final SpeechOutput speech;
  final Random? random;

  @override
  State<LearningPage> createState() => _LearningPageState();
}

class _LearningPageState extends State<LearningPage> {
  static const _teacher = QuincyTeacher();
  late final Random _random = widget.random ?? Random();
  TeacherProgress _progress = const TeacherProgress();
  StudyTopic? _topic;
  ExerciseQuestion? _question;
  bool? _answerWasCorrect;
  String? _error;
  bool _busy = true;
  bool _reading = false;

  @override
  void initState() {
    super.initState();
    _save(widget.store.load);
  }

  Future<void> _save(Future<TeacherProgress> Function() update) async {
    try {
      final progress = await update();
      if (mounted) setState(() => _progress = progress);
    } catch (error) {
      if (mounted) setState(() => _error = 'Pokrok sa nepodarilo uložiť.');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _start(StudyTopic topic) {
    if (_reading) unawaited(_stopSpeech());
    setState(() {
      _topic = topic;
      _question = _teacher.question(topic, _progress, _random);
      _answerWasCorrect = null;
      _error = null;
    });
  }

  Future<void> _answer(String choice) async {
    final question = _question!;
    final correct = choice == question.answer;
    setState(() {
      _busy = true;
      _answerWasCorrect = correct;
      _error = null;
    });
    await _save(() => widget.store.record(_topic!, correct));
  }

  Future<void> _read(String text) async {
    if (_reading) {
      await _stopSpeech();
      return;
    }
    setState(() => _reading = true);
    try {
      await widget.speech.speak(text);
    } catch (error) {
      if (mounted) setState(() => _error = 'Túto vetu sa nepodarilo prečítať.');
    } finally {
      if (mounted) setState(() => _reading = false);
    }
  }

  Future<void> _stopSpeech() async {
    try {
      await widget.speech.stop();
    } catch (_) {
      // A detached audio channel cannot continue the playback.
    }
  }

  @override
  void dispose() {
    if (_reading) unawaited(_stopSpeech());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final question = _question;
    final correct = _answerWasCorrect;
    final feedback = correct == null ? null : question?.feedback(correct);
    final topic = _topic;
    final theme = Theme.of(context);
    final recommended = _teacher.recommended(_progress);
    return Scaffold(
      appBar: AppBar(title: const Text('Zahraj sa')),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: ListView(
              padding: const EdgeInsets.all(24),
              children: [
                Text('Vyber si hru', style: theme.textTheme.titleLarge),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final option in StudyTopic.values)
                      ChoiceChip(
                        label: Text(
                          option.title,
                          style: theme.textTheme.titleMedium,
                        ),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 8,
                        ),
                        selected: topic == option,
                        avatar: recommended == option
                            ? const Icon(Icons.star_rounded, size: 20)
                            : Icon(
                                option == StudyTopic.letters
                                    ? Icons.abc
                                    : Icons.numbers,
                              ),
                        onSelected: _busy ? null : (_) => _start(option),
                      ),
                  ],
                ),
                const SizedBox(height: 18),
                if (question != null) ...[
                  Text(question.prompt, style: theme.textTheme.headlineSmall),
                  if (question.cue case final cue?)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      child: Text(cue, style: theme.textTheme.displaySmall),
                    ),
                  if (question.dots > 0)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                      child: Wrap(
                        spacing: 9,
                        runSpacing: 9,
                        children: [
                          for (int i = 0; i < question.dots; i++)
                            Icon(
                              Icons.circle,
                              size: 24,
                              color: theme.colorScheme.primary,
                            ),
                        ],
                      ),
                    ),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final choice in question.choices)
                        OutlinedButton(
                          onPressed: _busy || feedback != null
                              ? null
                              : () => _answer(choice),
                          child: Text(
                            choice,
                            style: theme.textTheme.titleLarge,
                          ),
                        ),
                    ],
                  ),
                  if (feedback != null) ...[
                    const SizedBox(height: 16),
                    Semantics(
                      liveRegion: true,
                      child: Container(
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: correct == true
                              ? const Color(0xFFCAF1DE)
                              : const Color(0xFFFFE6A3),
                          borderRadius: BorderRadius.circular(18),
                        ),
                        child: Text(
                          feedback,
                          style: theme.textTheme.titleMedium,
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    FilledButton(
                      onPressed: _busy ? null : () => _start(topic!),
                      child: const Text('Ďalšia otázka'),
                    ),
                  ],
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton.icon(
                      onPressed: () => _read(
                        correct == null
                            ? '${question.prompt} ${question.cue ?? ''}'
                            : question.feedback(correct, spoken: true),
                      ),
                      icon: Icon(
                        _reading ? Icons.stop : Icons.volume_up_outlined,
                      ),
                      label: Text(_reading ? 'Zastaviť čítanie' : 'Vypočuť'),
                    ),
                  ),
                ],
                if (_error case final error?)
                  Text(error, style: TextStyle(color: theme.colorScheme.error)),
                const SizedBox(height: 24),
                ExpansionTile(
                  title: const Text('Vek a pokrok'),
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Expanded(child: Text('Vek dieťaťa')),
                        DropdownButton<int>(
                          value: _progress.age,
                          onChanged: _busy
                              ? null
                              : (age) {
                                  if (age == null) return;
                                  setState(() {
                                    _busy = true;
                                    _question = null;
                                    _topic = null;
                                    _answerWasCorrect = null;
                                  });
                                  unawaited(
                                    _save(() => widget.store.setAge(age)),
                                  );
                                },
                          items: [
                            for (int age = 3; age <= 8; age++)
                              DropdownMenuItem(
                                value: age,
                                child: Text('$age rokov'),
                              ),
                          ],
                        ),
                      ],
                    ),
                    for (final option in StudyTopic.values) ...[
                      const SizedBox(height: 8),
                      Text(
                        '${option.title} · ${_progress.stats(option).correct} správne z ${_progress.stats(option).attempts}',
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'package_library.dart';

String _folder(String path) => path.substring(0, path.lastIndexOf('/') + 1);
String _stem(String path) =>
    path.split('/').last.split('.').first.toUpperCase();

String drawingLabel(String path, int number) {
  final id = _stem(path);
  if (RegExp(r'^L\d+Q\d+C$').hasMatch(id)) return 'Odpoveď';
  if (RegExp(r'^L\d+D\d+$').hasMatch(id)) return 'Kresba';
  return 'Kresba $number';
}

const _quizNames = {
  'P': 'Hádanka',
  'A': 'Správna odpoveď',
  'B': 'Ďalší pokus',
  'T': 'Pomôcka',
};

String recordingLabel(String path) {
  final id = _stem(path);
  if (id == 'S00') return 'Úvod';
  final step = RegExp(r'^L\d+S(\d+)$').firstMatch(id);
  if (step != null) {
    final index = int.tryParse(step[1]!) ?? 0;
    return index == 0 ? 'Kreslenie' : 'Krok ${index + 1}';
  }
  final quiz = RegExp(r'^L\d+Q\d+([PABT])$').firstMatch(id);
  return quiz == null ? path.split('/').last : _quizNames[quiz[1]]!;
}

// Keep lessons together, with the intro before the steps and the question
// before its answers. Retain the package path for playback.
String _sequence(String path) {
  final folder = _folder(path);
  final name = _stem(path);
  if (name == 'S00') return '${folder}0';
  final match = RegExp(r'^L(\d+)([SQ])(\d+)([PABT]?)$').firstMatch(name);
  if (match == null) return '${folder}2$name';
  final lesson = match[1]!.padLeft(6, '0');
  final step = match[3]!.padLeft(6, '0');
  final kind = match[2] == 'S' ? 0 : 1;
  final reply = 'PABT'.indexOf(match[4]!);
  return '${folder}1$lesson$kind$step$reply';
}

String? matchingSound(
  List<String> sounds,
  String? drawing, {
  bool exact = false,
}) {
  if (sounds.isEmpty) return null;
  if (drawing == null) return sounds.first;
  final folder = _folder(drawing);
  final desired = _stem(drawing)
      .replaceFirstMapped(
        RegExp(r'^S(\d+)$'),
        (match) => "S${match[1]!.padLeft(2, '0')}",
      )
      .replaceFirstMapped(RegExp(r'D(\d+)$'), (match) => 'S${match[1]}')
      .replaceFirst(RegExp(r'C$'), 'A');
  final nearby = sounds.where((name) => _folder(name) == folder);
  final match = nearby.where((name) => _stem(name) == desired).firstOrNull;
  return exact ? match : match ?? nearby.firstOrNull ?? sounds.first;
}

class Recordings extends StatefulWidget {
  const Recordings({
    super.key,
    required this.package,
    required this.library,
    required this.drawing,
    required this.steps,
  });
  final StudioPackage package;
  final PackageLibrary library;
  final String? drawing;
  final List<String> steps;

  @override
  State<Recordings> createState() => RecordingsState();
}

class RecordingsState extends State<Recordings> {
  late final List<String> _sounds;
  late final Map<String, String> _labels;
  String? _selected;
  int _request = 0;
  bool _playing = false;
  bool _narrate = true;

  void follow(String drawing) {
    if (widget.steps.length < 2) return;
    final path = matchingSound(_sounds, drawing, exact: true);
    stop();
    if (path == null) return;
    setState(() {
      _selected = path;
      _error = null;
    });
    if (_narrate) unawaited(_play());
  }

  String? _error;

  @override
  void initState() {
    super.initState();
    final order = {
      for (final path in widget.package.sounds) path: _sequence(path),
    };
    _sounds = [...widget.package.sounds]
      ..sort((a, b) => order[a]!.compareTo(order[b]!));
    final names = <String, int>{};
    for (final sound in _sounds) {
      names.update(recordingLabel(sound), (n) => n + 1, ifAbsent: () => 1);
    }
    _labels = {
      for (final sound in _sounds)
        sound: names[recordingLabel(sound)] == 1
            ? recordingLabel(sound)
            : '${recordingLabel(sound)} · $sound',
    };
    _selected = matchingSound(_sounds, widget.drawing);
  }

  @override
  void didUpdateWidget(Recordings oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.drawing != oldWidget.drawing) {
      _error = null;
      _selected = matchingSound(_sounds, widget.drawing);
    }
  }

  Future<void> _stopNative() async {
    try {
      await widget.library.stopSound();
    } on PlatformException {
      // The Activity also releases the track when it leaves the foreground.
    }
  }

  void stop() {
    if (!_playing) return;
    _request++;
    setState(() => _playing = false);
    unawaited(_stopNative());
  }

  @override
  void dispose() {
    _request++;
    if (_playing) unawaited(_stopNative());
    super.dispose();
  }

  Future<void> _play() async {
    final request = ++_request;
    setState(() {
      _error = null;
      _playing = true;
    });
    try {
      await widget.library.playSound(widget.package.id, _selected!);
    } catch (error) {
      if (!mounted || request != _request) return;
      _error = switch (error is PlatformException ? error.code : null) {
        'bad_sound' => 'Nahrávka je poškodená alebo v balíku chýba.',
        'sound_too_long' =>
          'Túto nahrávku dlhšiu ako dve minúty otvorte v Studiu.',
        _ => 'Zvuk sa nepodarilo prehrať. Skúste to znova.',
      };
    } finally {
      if (mounted && request == _request) setState(() => _playing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_sounds.isEmpty) return const Text('Tento balík neobsahuje nahrávky.');
    final folder = _folder(widget.drawing ?? '');
    final stepLabels = <String, String>{};
    if (widget.steps.length > 1) {
      for (final (index, drawing) in widget.steps.indexed) {
        final file = matchingSound(_sounds, drawing, exact: true);
        if (file != null) {
          stepLabels[file] = 'Krok ${index + 1} z ${widget.steps.length}';
        }
      }
    }
    final turns = widget.package.spelling[folder];
    if (turns != null && turns.isNotEmpty) {
      stepLabels[turns.first.prompt] = 'Začiatok hláskovania';
      for (final (i, turn) in turns.indexed) {
        final label = '${i + 1}. písmeno · ${turn.letter}';
        stepLabels[turn.correct] = '$label · Správne';
        stepLabels[turn.wrong] = '$label · Ďalší pokus';
        stepLabels[turn.tip] = '$label · Pomôcka';
      }
    }
    final sorted = [
      for (final path in _sounds)
        if (_folder(path) == folder) path,
      for (final path in _sounds)
        if (_folder(path) != folder) path,
    ];
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Nahrávky · ${_sounds.length}',
                    style: Theme.of(context).textTheme.labelLarge,
                  ),
                ),
                if (widget.steps.length > 1)
                  IconButton(
                    tooltip: _narrate
                        ? 'Vypnúť hlas pri kreslení'
                        : 'Zapnúť hlas pri kreslení',
                    icon: Icon(
                      _narrate
                          ? Icons.volume_up_outlined
                          : Icons.volume_off_outlined,
                    ),
                    onPressed: () {
                      stop();
                      setState(() => _narrate = !_narrate);
                    },
                  ),
              ],
            ),
            Row(
              children: [
                Expanded(
                  child: DropdownButton<String>(
                    key: const Key('sound-select'),
                    value: _selected,
                    isExpanded: true,
                    menuMaxHeight: 360,
                    items: [
                      for (final path in sorted)
                        DropdownMenuItem(
                          value: path,
                          child: Text(
                            stepLabels[path] ?? _labels[path]!,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                    ],
                    onChanged: (value) {
                      if (value == null || value == _selected) return;
                      stop();
                      setState(() {
                        _selected = value;
                        _error = null;
                      });
                    },
                  ),
                ),
                const SizedBox(width: 10),
                FilledButton.tonalIcon(
                  key: const Key('sound-toggle'),
                  onPressed: _playing ? stop : _play,
                  icon: Icon(_playing ? Icons.stop : Icons.volume_up),
                  label: Text(_playing ? 'Zastaviť' : 'Prehrať'),
                ),
              ],
            ),
            if (_error case final text?)
              Semantics(liveRegion: true, child: Text(text)),
          ],
        ),
      ),
    );
  }
}

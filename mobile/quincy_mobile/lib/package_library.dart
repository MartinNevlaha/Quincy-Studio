import 'package:flutter/services.dart';

class LetterTurn {
  const LetterTurn(
    this.letter,
    this.drawing,
    this.correct,
    this.wrong,
    this.tip,
    this.prompt,
  );

  factory LetterTurn.fromMessage(Map<Object?, Object?> data) => LetterTurn(
    data['letter'] as String,
    data['drawing'] as String,
    data['correct'] as String,
    data['wrong'] as String,
    data['tip'] as String,
    data['prompt'] as String,
  );

  final String letter, drawing, correct, wrong, tip, prompt;
}

class StudioPackage {
  const StudioPackage({
    required this.id,
    required this.title,
    required this.language,
    required this.drawings,
    this.sounds = const [],
    this.spelling = const {},
  });

  factory StudioPackage.fromMessage(Map<Object?, Object?> data) =>
      StudioPackage(
        id: data['id'] as String,
        title: data['title'] as String,
        language: data['language'] as String,
        drawings: List<String>.from(data['drawings'] as List),
        sounds: List<String>.from(data['sounds'] as List? ?? const []),
        spelling: {
          for (final entry in (data['spelling'] as Map? ?? const {}).entries)
            entry.key as String: [
              for (final turn in entry.value as List)
                LetterTurn.fromMessage(turn as Map<Object?, Object?>),
            ],
        },
      );

  final String id;
  final String title;
  final String language;
  final List<String> drawings;
  final List<String> sounds;
  final Map<String, List<LetterTurn>> spelling;
}

abstract interface class PackageLibrary {
  Future<List<StudioPackage>> list();
  Future<StudioPackage?> importPackage();
  Future<bool> exportPackage(StudioPackage package);
  Future<List<List<Offset>>> preview(String id, String path);
  Future<void> playSound(String id, String path);
  Future<void> stopSound();
}

class AndroidPackageLibrary implements PackageLibrary {
  const AndroidPackageLibrary();

  static const _channel = MethodChannel('sk.quincy.mobile/library');

  @override
  Future<void> playSound(String id, String path) =>
      _channel.invokeMethod<void>('playSound', {'id': id, 'name': path});

  @override
  Future<void> stopSound() => _channel.invokeMethod<void>('stopSound');

  @override
  Future<List<StudioPackage>> list() async {
    final records = await _channel.invokeListMethod<Map<Object?, Object?>>(
      'list',
    );
    return (records ?? []).map(StudioPackage.fromMessage).toList();
  }

  @override
  Future<StudioPackage?> importPackage() async {
    final data = await _channel.invokeMapMethod<Object?, Object?>('import');
    return data == null ? null : StudioPackage.fromMessage(data);
  }

  @override
  Future<bool> exportPackage(StudioPackage package) async {
    final saved = await _channel.invokeMethod<bool>('export', {
      'id': package.id,
      'title': package.title,
    });
    return saved ?? false;
  }

  @override
  Future<List<List<Offset>>> preview(String id, String path) async {
    final coordinates = await _channel.invokeListMethod<List<dynamic>>(
      'preview',
      {'id': id, 'name': path},
    );
    return (coordinates ?? []).map((stroke) {
      return stroke.map((point) {
        final pair = point as List;
        return Offset((pair[0] as num).toDouble(), (pair[1] as num).toDouble());
      }).toList();
    }).toList();
  }
}

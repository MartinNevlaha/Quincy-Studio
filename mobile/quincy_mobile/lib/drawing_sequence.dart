import 'package:flutter/services.dart';

import 'coloring_page.dart';
import 'package_library.dart';

/// Group only numbered parts of one card/lesson. Quiz drawings stay separate.
Map<String, List<String>> drawingSequences(List<String> files) {
  final groups = <String, List<String>>{};
  final order = <String, int>{};
  final pattern = RegExp(
    r'^((?:.*/)?(?:L\d+D|S))(\d{1,4})\.PMD$',
    caseSensitive: false,
  );
  for (final path in files) {
    final m = pattern.firstMatch(path);
    final family = m == null ? path : m[1]!;
    order[path] = m == null ? 0 : int.parse(m[2]!);
    (groups[family] ??= []).add(path);
  }
  final result = <String, List<String>>{};
  for (final group in groups.values) {
    group.sort((a, b) => order[a]!.compareTo(order[b]!));
    if (group.length > 32 ||
        group.indexed.any(
          (pair) => order[pair.$2] != order[group.first]! + pair.$1,
        )) {
      for (final path in group) {
        result[path] = [path];
      }
    } else {
      result[group.first] = group;
    }
  }
  return result;
}

class DrawingSequence {
  DrawingSequence(this.outline, this.stepEnds);
  final DrawingOutline outline;
  final List<int> stepEnds;

  static Future<DrawingSequence> load(
    PackageLibrary library,
    String id,
    List<String> files,
  ) async {
    final paths = <List<Offset>>[];
    final boundaries = <int>[];
    var count = 0;
    for (final file in files) {
      final strokes = await library.preview(id, file);
      for (final stroke in strokes) {
        count += stroke.length;
        if (count > 120000) throw const FormatException('Too many points');
        if (stroke.isNotEmpty) paths.add(stroke);
      }
      if (paths.length == (boundaries.lastOrNull ?? 0)) {
        throw const FormatException('Empty step');
      }
      boundaries.add(paths.length);
    }
    // Fit once across the whole drawing, keeping partial outlines in place.
    return DrawingSequence(DrawingOutline(paths), boundaries);
  }
}

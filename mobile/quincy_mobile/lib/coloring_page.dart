import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

class DrawingOutline {
  DrawingOutline(List<List<Offset>> strokes) {
    final points = strokes.expand((stroke) => stroke);
    if (points.isEmpty) {
      paths = const [];
      return;
    }
    double left = double.infinity;
    double right = -double.infinity;
    double top = double.infinity;
    double bottom = -double.infinity;
    for (final point in points) {
      left = math.min(left, point.dx);
      right = math.max(right, point.dx);
      top = math.min(top, point.dy);
      bottom = math.max(bottom, point.dy);
    }
    final range = math.max(0.01, math.max(right - left, bottom - top));
    final center = Offset((left + right) / 2, (top + bottom) / 2);
    const middle = Offset(0.5, 0.5);
    paths = strokes.map((stroke) {
      return stroke
          .map((point) => middle + (point - center) * (0.82 / range))
          .toList();
    }).toList();
  }

  late final List<List<Offset>> paths;
}

class DrawingPreview extends StatelessWidget {
  const DrawingPreview({super.key, required this.outline});

  final DrawingOutline outline;

  @override
  Widget build(BuildContext context) => AspectRatio(
    aspectRatio: 1,
    child: Semantics(
      image: true,
      label: 'Náhľad kresby',
      child: CustomPaint(painter: _OutlinePainter(outline, const [])),
    ),
  );
}

class _ColoredStroke {
  const _ColoredStroke(this.color, this.points);

  final Color color;
  final List<Offset> points;
}

class _OutlinePainter extends CustomPainter {
  const _OutlinePainter(this.outline, this.colors);

  final DrawingOutline outline;
  final List<_ColoredStroke> colors;

  @override
  void paint(Canvas canvas, Size size) {
    final paper = Offset.zero & size;
    canvas.drawRect(paper, Paint()..color = const Color(0xFFFFFEFA));
    canvas.save();
    canvas.clipRect(paper);
    for (final stroke in colors) {
      _line(
        canvas,
        size,
        stroke.points,
        stroke.color.withValues(alpha: 0.65),
        14,
      );
    }
    for (final stroke in outline.paths) {
      _line(canvas, size, stroke, const Color(0xFF202923), 2);
    }
    canvas.restore();
  }

  void _line(
    Canvas canvas,
    Size size,
    List<Offset> points,
    Color color,
    double width,
  ) {
    if (points.isEmpty) return;
    final paint = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..strokeWidth = width;
    final start = points.first;
    final path = Path()..moveTo(start.dx * size.width, start.dy * size.height);
    for (final point in points.skip(1)) {
      path.lineTo(point.dx * size.width, point.dy * size.height);
    }
    if (points.length == 1) {
      canvas.drawCircle(
        Offset(start.dx * size.width, start.dy * size.height),
        width / 2,
        Paint()..color = color,
      );
    } else {
      canvas.drawPath(path, paint);
    }
  }

  @override
  bool shouldRepaint(_OutlinePainter oldDelegate) =>
      outline != oldDelegate.outline || colors != oldDelegate.colors;
}

class ColoringPage extends StatefulWidget {
  const ColoringPage({super.key, required this.outline});

  final DrawingOutline outline;

  @override
  State<ColoringPage> createState() => _ColoringPageState();
}

class _ColoringPageState extends State<ColoringPage> {
  static const palette = {
    'Červená': Color(0xFFE44855),
    'Oranžová': Color(0xFFEF8D33),
    'Žltá': Color(0xFFF5CB30),
    'Zelená': Color(0xFF50AD62),
    'Modrá': Color(0xFF488FD3),
    'Fialová': Color(0xFF9264C9),
  };
  Color _color = palette.values.first;
  List<_ColoredStroke> _strokes = [];

  void _draw(Offset local, Size size, {required bool start}) {
    final point = Offset(local.dx / size.width, local.dy / size.height);
    setState(() {
      if (start || _strokes.isEmpty) {
        _strokes = [
          ..._strokes,
          _ColoredStroke(_color, [point]),
        ];
      } else {
        final stroke = _strokes.last;
        _strokes = [
          ..._strokes.take(_strokes.length - 1),
          _ColoredStroke(stroke.color, [...stroke.points, point]),
        ];
      }
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Omaľovánka'),
      actions: [
        IconButton(
          tooltip: 'Späť posledný ťah',
          onPressed: _strokes.isEmpty
              ? null
              : () => setState(
                  () => _strokes = _strokes.sublist(0, _strokes.length - 1),
                ),
          icon: const Icon(Icons.undo),
        ),
      ],
    ),
    body: SafeArea(
      minimum: const EdgeInsets.all(16),
      child: Column(
        children: [
          Wrap(
            alignment: WrapAlignment.center,
            spacing: 8,
            children: [
              for (final color in palette.entries)
                ChoiceChip(
                  label: Text(color.key),
                  selected: _color == color.value,
                  avatar: CircleAvatar(backgroundColor: color.value),
                  onSelected: (_) => setState(() => _color = color.value),
                ),
            ],
          ),
          const SizedBox(height: 12),
          Expanded(
            child: Center(
              child: AspectRatio(
                aspectRatio: 1,
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    final size = constraints.biggest;
                    return GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onTapUp: (event) =>
                          _draw(event.localPosition, size, start: true),
                      onPanStart: (event) =>
                          _draw(event.localPosition, size, start: true),
                      onPanUpdate: (event) =>
                          _draw(event.localPosition, size, start: false),
                      child: CustomPaint(
                        painter: _OutlinePainter(widget.outline, _strokes),
                      ),
                    );
                  },
                ),
              ),
            ),
          ),
        ],
      ),
    ),
  );
}

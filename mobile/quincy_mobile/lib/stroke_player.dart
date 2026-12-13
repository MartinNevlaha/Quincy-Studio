import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';

import 'coloring_page.dart';

// Use the same normalized paper as the coloring page. Durations are illustrative,
// since a PMD stores positions and pen lifts, not timestamps.
const double _paper = 1000;

class _Stroke {
  _Stroke(List<Offset> points, Offset? previous, this.start)
    : first = points.first * _paper,
      last = points.last * _paper,
      from = previous ?? points.first * _paper {
    path = Path()..moveTo(first.dx, first.dy);
    for (final p in points.skip(1)) {
      path.lineTo(p.dx * _paper, p.dy * _paper);
    }
    metric = path.computeMetrics().firstOrNull;
    penDown = start + (previous == null ? 0 : 55 + (from - first).distance / 2);
    end = penDown + math.max(30.0, metric?.length ?? 0);
  }

  final Offset from, first, last;
  final double start;
  late final Path path;
  late final ui.PathMetric? metric;
  late final double penDown, end;
}

class StrokeTimeline {
  StrokeTimeline(DrawingOutline outline) {
    for (final path in outline.paths) {
      if (path.isEmpty) continue;
      final previous = _lines.lastOrNull;
      _lines.add(_Stroke(path, previous?.last, previous?.end ?? 0));
    }
  }

  final _lines = <_Stroke>[];
  int get count => _lines.length;
  double endOf(int strokeCount) => _lines[strokeCount - 1].end / _length;
  double get _length => _lines.lastOrNull?.end ?? 0;
  Duration duration(double speed) => Duration(
    milliseconds: ((_length * 2.6).clamp(3000, 60000) / speed).round(),
  );

  ({int index, bool lifted, double fraction, Offset tip}) at(double value) {
    final t = value.clamp(0, 1) * _length;
    var low = 0, high = count - 1;
    while (low < high) {
      final mid = (low + high) ~/ 2;
      if (_lines[mid].end < t) {
        low = mid + 1;
      } else {
        high = mid;
      }
    }
    final line = _lines[low];
    final lifted = t < line.penDown;
    final fraction = lifted
        ? 0.0
        : ((t - line.penDown) / (line.end - line.penDown)).clamp(0.0, 1.0);
    final metric = line.metric;
    final tip = lifted
        ? Offset.lerp(
            line.from,
            line.first,
            (t - line.start) / (line.penDown - line.start),
          )!
        : metric?.getTangentForOffset(fraction * metric.length)?.position ??
              line.first;
    return (index: low, lifted: lifted, fraction: fraction, tip: tip / _paper);
  }
}

class StrokePlayer extends StatefulWidget {
  const StrokePlayer({
    super.key,
    required this.outline,
    this.stepEnds = const [],
    this.onStep,
    this.onPause,
  });
  final List<int> stepEnds;
  final ValueChanged<int>? onStep;
  final VoidCallback? onPause;
  final DrawingOutline outline;

  @override
  State<StrokePlayer> createState() => StrokePlayerState();
}

class StrokePlayerState extends State<StrokePlayer>
    with SingleTickerProviderStateMixin {
  late final AnimationController _clock = AnimationController(vsync: this);
  late StrokeTimeline _timeline = StrokeTimeline(widget.outline);
  double _speed = 1;
  bool _started = false;
  bool _resume = false;
  bool get _guided => widget.stepEnds.length > 1;
  int _step = 0;
  double get _target => _guided ? _timeline.endOf(widget.stepEnds[_step]) : 1;
  bool get _waiting =>
      _started && !_clock.isAnimating && _clock.value >= _target;
  bool get _last => !_guided || _step == widget.stepEnds.length - 1;

  @override
  void didUpdateWidget(StrokePlayer oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.outline != oldWidget.outline) {
      _clock.reset();
      _step = 0;
      _started = _resume = false;
      _timeline = StrokeTimeline(widget.outline);
    }
  }

  @override
  void dispose() {
    _clock.dispose();
    super.dispose();
  }

  void pause() {
    _resume = false;
    if (_clock.isAnimating) {
      setState(() => _clock.stop());
      if (_guided) widget.onPause?.call();
    }
  }

  void _start({bool restart = false}) {
    final newStep = restart || !_started || _waiting;
    if (restart || (_waiting && _last)) {
      _step = 0;
      _clock.reset();
    } else if (_waiting) {
      _step++;
    }
    if (newStep && _guided) widget.onStep?.call(_step);
    setState(() {
      _started = true;
      final duration = _timeline.duration(_speed) * (_target - _clock.value);
      _clock.animateTo(
        _target,
        duration: duration < const Duration(milliseconds: 350)
            ? const Duration(milliseconds: 350)
            : duration,
      );
    });
  }

  void _seek(double value) {
    setState(() {
      _started = true;
      if (_guided) {
        _step = 0;
        while (!_last && value > _target) {
          _step++;
        }
      }
      _clock.value = value;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (_timeline.count == 0) return const Text('Kresba nemá žiadne ťahy.');
    final screen = MediaQuery.sizeOf(context);
    final side = math.min(
      screen.width - 36,
      (screen.height * .39).clamp(205.0, 430.0),
    );
    return Column(
      children: [
        Center(
          child: SizedBox.square(
            dimension: side,
            child: ClipRRect(
              borderRadius: BorderRadius.circular(18),
              child: Semantics(
                label: 'Náhľad kresby',
                image: true,
                child: CustomPaint(
                  key: const Key('gallery-drawing'),
                  painter: PenPainter(_timeline, _clock, _started),
                ),
              ),
            ),
          ),
        ),
        AnimatedBuilder(
          animation: _clock,
          builder: (context, _) {
            final playing = _clock.isAnimating;
            final frame = _timeline.at(_clock.value);
            final title = !_started
                ? 'Simulovať ťahy'
                : playing
                ? 'Pozastaviť'
                : _waiting
                ? (_last ? 'Zopakovať' : 'Ďalší krok')
                : 'Pokračovať';
            final position = _waiting && _last
                ? 'Hotovo'
                : _guided
                ? 'Krok ${_step + 1} z ${widget.stepEnds.length}'
                : !_started
                ? 'Počet ťahov  ${_timeline.count}'
                : frame.lifted
                ? 'Presun pera'
                : 'Ťah ${frame.index + 1} z ${_timeline.count}';
            return Column(
              children: [
                Row(
                  children: [
                    SizedBox(
                      width: 116,
                      child: Text(
                        position,
                        style: Theme.of(context).textTheme.labelLarge,
                      ),
                    ),
                    Expanded(
                      child: Slider(
                        key: const Key('stroke-progress'),
                        value: _clock.value,
                        semanticFormatterCallback: (v) =>
                            '${(100 * v).round()} %',
                        onChangeStart: (_) {
                          _resume = _clock.isAnimating;
                          _clock.stop();
                          if (_guided) widget.onPause?.call();
                        },
                        onChanged: _seek,
                        onChangeEnd: (v) {
                          if (_resume && v < _target) _start();
                          _resume = false;
                        },
                      ),
                    ),
                  ],
                ),
                Wrap(
                  alignment: WrapAlignment.center,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  spacing: 10,
                  children: [
                    FilledButton.icon(
                      key: const Key('stroke-toggle'),
                      style: FilledButton.styleFrom(
                        minimumSize: const Size(166, 44),
                      ),
                      onPressed: playing ? pause : _start,
                      icon: Icon(playing ? Icons.pause : Icons.play_arrow),
                      label: Text(title),
                    ),
                    IconButton(
                      tooltip: 'Od začiatku',
                      onPressed: () => _start(restart: true),
                      icon: const Icon(Icons.replay),
                    ),
                    Semantics(
                      label: 'Rýchlosť kreslenia',
                      child: DropdownButton<double>(
                        value: _speed,
                        items: const [
                          DropdownMenuItem(value: 0.5, child: Text('0,5×')),
                          DropdownMenuItem(value: 1, child: Text('1×')),
                          DropdownMenuItem(value: 2, child: Text('2×')),
                        ],
                        onChanged: (speed) {
                          if (speed == null) return;
                          setState(() => _speed = speed);
                          if (_clock.isAnimating) _start();
                        },
                      ),
                    ),
                  ],
                ),
              ],
            );
          },
        ),
      ],
    );
  }
}

class PenPainter extends CustomPainter {
  PenPainter(
    this.timeline,
    this.clock,
    this.started, {
    this.showGuide = true,
    this.showPen = true,
  }) : super(repaint: clock);
  final bool showGuide, showPen;
  final StrokeTimeline timeline;
  final Animation<double> clock;
  final bool started;

  @override
  void paint(Canvas canvas, Size size) {
    final scale = size.shortestSide / _paper;
    canvas.drawColor(const Color(0xFFFFFEFA), BlendMode.srcOver);
    canvas.save();
    canvas.translate(
      (size.width - size.shortestSide) / 2,
      (size.height - size.shortestSide) / 2,
    );
    canvas.scale(scale);
    final frame = timeline.at(clock.value);
    final ink = Paint()
      ..strokeJoin = StrokeJoin.round
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.2 / scale;
    final drawing = started && clock.value < 1;
    for (int i = 0; i < timeline.count; i++) {
      final line = timeline._lines[i];
      final pending = drawing && i >= frame.index;
      if (!showGuide && pending && (i > frame.index || frame.lifted)) break;
      ink.color = pending ? const Color(0xFFDCD9E5) : const Color(0xFF174E43);
      final metric = line.metric;
      if (metric == null) {
        if (drawing && i == frame.index && !frame.lifted) {
          ink.color = const Color(0xFF174E43);
        }
        canvas.drawCircle(line.first, 1.5 / scale, Paint()..color = ink.color);
      } else {
        if (!pending || showGuide) canvas.drawPath(line.path, ink);
        if (pending && i == frame.index && !frame.lifted) {
          ink.color = const Color(0xFF174E43);
          canvas.drawPath(
            metric.extractPath(0, metric.length * frame.fraction),
            ink,
          );
        }
      }
    }
    if (drawing && showPen) {
      final tip = frame.tip * _paper;
      final color = frame.lifted
          ? const Color(0xFFB6601D)
          : const Color(0xFF7051B3);
      canvas.drawCircle(tip, 9 / scale, Paint()..color = color.withAlpha(55));
      canvas.drawCircle(tip, 4 / scale, Paint()..color = color);
      if (frame.lifted) {
        canvas.drawCircle(
          tip,
          2 / scale,
          Paint()..color = const Color(0xFFFFFFFF),
        );
      }
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(PenPainter oldDelegate) =>
      showGuide != oldDelegate.showGuide ||
      showPen != oldDelegate.showPen ||
      timeline != oldDelegate.timeline ||
      started != oldDelegate.started ||
      clock != oldDelegate.clock;
}

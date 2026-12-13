import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'drawing_sequence.dart';
import 'package_library.dart';
import 'stroke_player.dart';

/// The same C/a/b/c/e decisions as a physical card. The glyphs come from
/// the card, so a plain C on the keyboard can draw a Slovak Č.
class SpellingPage extends StatefulWidget {
  const SpellingPage({
    super.key,
    required this.library,
    required this.id,
    required this.picture,
    required this.turns,
  });

  final PackageLibrary library;
  final String id;
  final List<String> picture;
  final List<LetterTurn> turns;

  @override
  State<SpellingPage> createState() => _SpellingPageState();
}

class _SpellingPageState extends State<SpellingPage>
    with SingleTickerProviderStateMixin, WidgetsBindingObserver {
  late final _pen = AnimationController(vsync: this);
  late final _load = _prepare();
  late StrokeTimeline _timeline;
  late List<double> _ends;
  late final _choices = (widget.turns.map((t) => t.letter).toSet().toList()
    ..sort());
  int _position = 0;
  int _request = 0;
  bool _sound = true;
  bool _ready = false;
  String? _message;
  String? _audioError;
  bool get _complete => _position == widget.turns.length;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  Future<void> _prepare() async {
    final sequence = await DrawingSequence.load(widget.library, widget.id, [
      ...widget.picture,
      for (final t in widget.turns) t.drawing,
    ]);
    if (!mounted) return;
    _timeline = StrokeTimeline(sequence.outline);
    _ends = sequence.stepEnds
        .skip(widget.picture.length - 1)
        .map(_timeline.endOf)
        .toList();
    _pen.value = _ends.first;
    _ready = true;
    if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) {
      unawaited(_play(widget.turns.first.prompt));
    }
  }

  Future<void> _play(String path) async {
    if (!_sound) return;
    final id = ++_request;
    try {
      await widget.library.playSound(widget.id, path);
    } catch (_) {
      if (mounted && id == _request) {
        setState(() => _audioError = 'Zvuk sa nepodarilo prehrať.');
      }
    }
  }

  Future<void> _stop() async {
    _request++;
    try {
      await widget.library.stopSound();
    } catch (_) {
      // The activity releases the track when the app is backgrounded.
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) unawaited(_stop());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _pen.dispose();
    unawaited(_stop());
    super.dispose();
  }

  void _hint() {
    final turn = widget.turns[_position];
    setState(() => _message = 'Skús písmeno ${turn.letter}.');
    unawaited(_play(turn.tip));
  }

  void _pick(String choice) {
    if (_complete || _pen.isAnimating) return;
    final turn = widget.turns[_position];
    if (turn.letter != choice) {
      setState(() => _message = 'Skús iné písmeno.');
      unawaited(_play(turn.wrong));
      return;
    }
    unawaited(_play(turn.correct));
    setState(() {
      _position++;
      _message = null;
      _pen
          .animateTo(
            _ends[_position],
            duration: const Duration(milliseconds: 850),
          )
          .then((_) {
            if (mounted) setState(() {});
          });
    });
  }

  void _restart() {
    setState(() {
      _position = 0;
      _pen.value = _ends.first;
      _message = _audioError = null;
    });
    unawaited(_play(widget.turns.first.prompt));
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Hláskovanie'),
      actions: [
        IconButton(
          tooltip: _sound ? 'Vypnúť hlas' : 'Zapnúť hlas',
          icon: Icon(
            _sound ? Icons.volume_up_outlined : Icons.volume_off_outlined,
          ),
          onPressed: () {
            setState(() => _sound = !_sound);
            if (!_sound) {
              unawaited(_stop());
            } else if (_ready) {
              unawaited(
                _play(
                  _position == 0
                      ? widget.turns.first.prompt
                      : widget.turns[_position - 1].correct,
                ),
              );
            }
          },
        ),
      ],
    ),
    body: SafeArea(
      child: FutureBuilder<void>(
        future: _load,
        builder: (context, snapshot) {
          if (snapshot.hasError) {
            return const Center(child: Text('Písmená sa nepodarilo načítať.'));
          }
          if (!_ready) return const Center(child: CircularProgressIndicator());
          final busy = _pen.isAnimating;
          final done = _complete && !busy;
          final n = math.min(widget.turns.length, _position + (busy ? 0 : 1));
          return Align(
            alignment: Alignment.topCenter,
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 520),
              child: ListView(
                padding: const EdgeInsets.all(14),
                children: [
                  SizedBox(
                    height: math.min(
                      MediaQuery.sizeOf(context).height * .45,
                      380,
                    ),
                    child: Semantics(
                      label: 'Kresba a napísané písmená',
                      child: CustomPaint(
                        painter: PenPainter(
                          _timeline,
                          _pen,
                          true,
                          showGuide: false,
                          showPen: busy,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  Semantics(
                    liveRegion: true,
                    child: Text(
                      done
                          ? 'Výborne, slovo je celé!'
                          : 'Písmeno $n z ${widget.turns.length}',
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                  ),
                  const SizedBox(height: 8),
                  if (done)
                    Center(
                      child: FilledButton.icon(
                        onPressed: _restart,
                        icon: const Icon(Icons.replay),
                        label: const Text('Ešte raz'),
                      ),
                    )
                  else ...[
                    Text(
                      _message ??
                          (busy
                              ? 'Quincy píše…'
                              : 'Vyber kartičku bez diakritiky.'),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 10),
                    Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 10,
                      runSpacing: 8,
                      children: [
                        for (final letter in _choices)
                          FilledButton.tonal(
                            onPressed: busy ? null : () => _pick(letter),
                            style: FilledButton.styleFrom(
                              minimumSize: const Size(58, 54),
                            ),
                            child: Text(
                              letter,
                              style: const TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                      ],
                    ),
                    TextButton.icon(
                      onPressed: busy ? null : _hint,
                      icon: const Icon(Icons.lightbulb_outline),
                      label: const Text('Pomôcka'),
                    ),
                  ],
                  if (_audioError != null)
                    Text(_audioError!, textAlign: TextAlign.center),
                ],
              ),
            ),
          );
        },
      ),
    ),
  );
}

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'coloring_page.dart';
import 'drawing_sequence.dart';
import 'package_library.dart';
import 'recordings.dart';
import 'stroke_player.dart';
import 'spelling_page.dart';

String _packageProblem(Object error) => switch (error is PlatformException
    ? error.code
    : null) {
  'invalid_package' => 'Balík .quincy je poškodený alebo neúplný.',
  'unsupported_package' =>
    'Táto verzia balíka .quincy ešte nie je podporovaná.',
  'package_too_large' => 'Balík .quincy je príliš veľký.',
  'package_conflict' => 'V galérii už je iný balík s rovnakým identifikátorom.',
  _ => 'S balíkom sa nepodarilo pracovať. Skúste to znova.',
};

Map<String, List<String>> pictureGroups(StudioPackage package) {
  final letters = {
    for (final turns in package.spelling.values)
      for (final turn in turns) turn.drawing,
  };
  final pictures = package.drawings
      .where((path) => !letters.contains(path))
      .toList();
  return drawingSequences(pictures.isEmpty ? package.drawings : pictures);
}

class GalleryPage extends StatefulWidget {
  const GalleryPage({super.key, this.library = const AndroidPackageLibrary()});

  final PackageLibrary library;

  @override
  State<GalleryPage> createState() => _GalleryPageState();
}

class _GalleryPageState extends State<GalleryPage> {
  List<StudioPackage> _packages = [];
  bool _busy = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final loaded = await widget.library.list();
      if (mounted) setState(() => _packages = loaded);
    } catch (error) {
      if (mounted) setState(() => _error = _packageProblem(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _import() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final package = await widget.library.importPackage();
      if (!mounted || package == null) return;
      setState(() {
        _packages =
            [
              ..._packages.where((existing) => existing.id != package.id),
              package,
            ]..sort(
              (first, second) => first.title.toLowerCase().compareTo(
                second.title.toLowerCase(),
              ),
            );
      });
    } catch (error) {
      if (mounted) setState(() => _error = _packageProblem(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Galéria')),
    body: SafeArea(
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 620),
          child: ListView(
            padding: const EdgeInsets.all(24),
            children: [
              FilledButton.icon(
                onPressed: _busy ? null : _import,
                icon: const Icon(Icons.file_open_outlined),
                label: const Text('Importovať .quincy'),
              ),
              if (_busy) const LinearProgressIndicator(),
              if (_error case final text?)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: Semantics(liveRegion: true, child: Text(text)),
                ),
              if (_packages.isEmpty && !_busy)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 20),
                  child: Text(
                    'Vaše kresby sa ukážu tu. Pridajte súbor z Quincy Studio.',
                  ),
                ),
              for (final package in _packages)
                Card(
                  child: ListTile(
                    leading: const Icon(Icons.collections_bookmark_outlined),
                    title: Text(package.title),
                    subtitle: Text(
                      'Kresby ${pictureGroups(package).length}   ·   Nahrávky ${package.sounds.length}',
                    ),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => _PackagePage(
                          package: package,
                          library: widget.library,
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    ),
  );
}

class _PackagePage extends StatefulWidget {
  const _PackagePage({required this.package, required this.library});

  final StudioPackage package;
  final PackageLibrary library;

  @override
  State<_PackagePage> createState() => _PackagePageState();
}

class _PackagePageState extends State<_PackagePage>
    with WidgetsBindingObserver {
  final _recordings = GlobalKey<RecordingsState>();
  final _player = GlobalKey<StrokePlayerState>();

  void _pause() {
    _recordings.currentState?.stop();
    _player.currentState?.pause();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) _pause();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  String? _selected;
  late final _groups = pictureGroups(widget.package);

  List<LetterTurn>? get _turns {
    final path = _selected;
    if (path == null) return null;
    final folder = path.substring(0, path.lastIndexOf('/') + 1);
    final turns = widget.package.spelling[folder];
    if (turns == null || turns.isEmpty || turns.any((t) => t.drawing == path)) {
      return null;
    }
    return turns;
  }

  void _spell() {
    _pause();
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => SpellingPage(
          library: widget.library,
          id: widget.package.id,
          picture: _groups[_selected]!,
          turns: _turns!,
        ),
      ),
    );
  }

  Future<DrawingSequence>? _outline;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (_groups.isNotEmpty) {
      _select(_groups.keys.first);
    }
  }

  void _select(String name) {
    _pause();
    _selected = name;
    _outline = DrawingSequence.load(
      widget.library,
      widget.package.id,
      _groups[name]!,
    );
  }

  Future<void> _export() async {
    _pause();
    setState(() => _saving = true);
    try {
      final saved = await widget.library.exportPackage(widget.package);
      if (mounted && saved) _message('Balík bol uložený.');
    } catch (error) {
      if (mounted) _message(_packageProblem(error));
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _message(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));

  @override
  Widget build(BuildContext context) {
    final drawings = _groups.keys.toList();
    final names = [
      for (var i = 0; i < drawings.length; i++)
        drawingLabel(drawings[i], i + 1),
    ];
    final seen = <String>{};
    final duplicates = {
      for (final name in names)
        if (!seen.add(name)) name,
    };
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.package.title, overflow: TextOverflow.ellipsis),
        actions: [
          if (MediaQuery.sizeOf(context).width > 460)
            TextButton.icon(
              onPressed: _saving ? null : _export,
              icon: const Icon(Icons.save_alt_outlined),
              label: const Text('Exportovať .quincy'),
            )
          else
            IconButton(
              tooltip: 'Exportovať .quincy',
              onPressed: _saving ? null : _export,
              icon: const Icon(Icons.save_alt_outlined),
            ),
        ],
      ),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 520),
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(18, 0, 18, 20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_selected != null) ...[
                    DropdownButton<String>(
                      key: const Key('drawing-select'),
                      value: _selected,
                      isExpanded: true,
                      onChanged: (name) {
                        if (name != null && name != _selected) {
                          setState(() => _select(name));
                        }
                      },
                      items: [
                        for (int i = 0; i < drawings.length; i++)
                          DropdownMenuItem(
                            value: drawings[i],
                            child: Text(
                              duplicates.contains(names[i])
                                  ? '${names[i]} · ${drawings[i]}'
                                  : names[i],
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                      ],
                    ),
                    if (_turns != null)
                      OutlinedButton.icon(
                        onPressed: _spell,
                        icon: const Icon(Icons.abc),
                        label: const Text('Hláskovať názov obrázka'),
                      ),
                    const SizedBox(height: 8),
                    FutureBuilder<DrawingSequence>(
                      future: _outline,
                      builder: (context, snapshot) {
                        if (snapshot.connectionState != ConnectionState.done) {
                          return const LinearProgressIndicator();
                        }
                        final outline = snapshot.data;
                        if (outline == null) {
                          return const Text('Kresbu sa nepodarilo zobraziť.');
                        }
                        return StrokePlayer(
                          key: _player,
                          outline: outline.outline,
                          stepEnds: outline.stepEnds,
                          onStep: (index) => _recordings.currentState?.follow(
                            _groups[_selected]![index],
                          ),
                          onPause: () => _recordings.currentState?.stop(),
                        );
                      },
                    ),
                  ] else
                    const Text('Balík neobsahuje kresbu s náhľadom.'),
                  const SizedBox(height: 12),
                  Recordings(
                    key: _recordings,
                    package: widget.package,
                    library: widget.library,
                    drawing: _selected,
                    steps: _groups[_selected] ?? const [],
                  ),
                  if (_selected != null)
                    FutureBuilder<DrawingSequence>(
                      future: _outline,
                      builder: (context, snapshot) {
                        final outline = snapshot.data;
                        if (snapshot.connectionState != ConnectionState.done ||
                            outline == null) {
                          return const SizedBox.shrink();
                        }
                        return Padding(
                          padding: const EdgeInsets.only(top: 12),
                          child: OutlinedButton.icon(
                            onPressed: () {
                              _pause();
                              Navigator.of(context).push(
                                MaterialPageRoute<void>(
                                  builder: (_) =>
                                      ColoringPage(outline: outline.outline),
                                ),
                              );
                            },
                            icon: const Icon(Icons.palette_outlined),
                            label: const Text('Vyfarbiť kresbu'),
                          ),
                        );
                      },
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

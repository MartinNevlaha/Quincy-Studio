import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'coloring_page.dart';
import 'package_library.dart';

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
                    subtitle: Text('Kresby · ${package.drawings.length}'),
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

class _PackagePageState extends State<_PackagePage> {
  String? _selected;
  Future<DrawingOutline>? _outline;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    if (widget.package.drawings.isNotEmpty) {
      _select(widget.package.drawings.first);
    }
  }

  void _select(String name) {
    _selected = name;
    _outline = widget.library
        .preview(widget.package.id, name)
        .then(DrawingOutline.new);
  }

  Future<void> _export() async {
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
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(widget.package.title)),
    body: SafeArea(
      child: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 500),
          child: ListView(
            padding: const EdgeInsets.all(20),
            children: [
              OutlinedButton.icon(
                onPressed: _saving ? null : _export,
                icon: const Icon(Icons.save_alt_outlined),
                label: const Text('Exportovať .quincy'),
              ),
              const SizedBox(height: 16),
              if (_selected != null) ...[
                DropdownButton<String>(
                  value: _selected,
                  isExpanded: true,
                  onChanged: (name) {
                    if (name != null) setState(() => _select(name));
                  },
                  items: [
                    for (final name in widget.package.drawings)
                      DropdownMenuItem(
                        value: name,
                        child: Text(name, overflow: TextOverflow.ellipsis),
                      ),
                  ],
                ),
                FutureBuilder<DrawingOutline>(
                  future: _outline,
                  builder: (context, snapshot) {
                    if (snapshot.connectionState != ConnectionState.done) {
                      return const LinearProgressIndicator();
                    }
                    final outline = snapshot.data;
                    if (outline == null) {
                      return const Text('Kresbu sa nepodarilo zobraziť.');
                    }
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        DrawingPreview(
                          key: const Key('gallery-drawing'),
                          outline: outline,
                        ),
                        const SizedBox(height: 16),
                        FilledButton.icon(
                          onPressed: () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => ColoringPage(outline: outline),
                            ),
                          ),
                          icon: const Icon(Icons.palette_outlined),
                          label: const Text('Vyfarbiť kresbu'),
                        ),
                      ],
                    );
                  },
                ),
              ] else
                const Text('Balík neobsahuje kresbu s náhľadom.'),
            ],
          ),
        ),
      ),
    ),
  );
}

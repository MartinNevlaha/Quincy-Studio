import 'package:material_ui/material_ui.dart';

import 'coloring_page.dart';
import 'gallery_page.dart';
import 'learning_page.dart';
import 'speech_output.dart';
import 'vision_page.dart';

void _open(BuildContext context, WidgetBuilder builder) {
  Navigator.of(context).push(MaterialPageRoute<void>(builder: builder));
}

class QuincyHome extends StatelessWidget {
  const QuincyHome({super.key, required this.speech, required this.voicePage});

  final SpeechOutput speech;
  final WidgetBuilder voicePage;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text(
        'Quincy',
        style: TextStyle(fontWeight: FontWeight.w900),
      ),
      actions: [
        Padding(
          padding: const EdgeInsetsDirectional.only(end: 12),
          child: TextButton.icon(
            onPressed: () =>
                _open(context, (_) => _GrownUpsPage(voicePage: voicePage)),
            icon: const Icon(Icons.settings_outlined, size: 19),
            label: const Text('Pre dospelých'),
          ),
        ),
      ],
    ),
    body: _PageContent(
      children: [
        const _Welcome(),
        const SizedBox(height: 16),
        _Activity(
          title: 'Vyfarbuj',
          description: 'Vyber obrázok a vezmi farbičky.',
          icon: Icons.palette_rounded,
          color: const Color(0xFFFFE6A3),
          onTap: () => _open(context, (_) => const _ColoringLibrary()),
        ),
        _Activity(
          title: 'Zahraj sa',
          description: 'Hádaj písmenká a počítaj.',
          icon: Icons.extension_rounded,
          color: const Color(0xFFCAF1DE),
          onTap: () => _open(context, (_) => LearningPage(speech: speech)),
        ),
        _Activity(
          title: 'Ukáž kresbu',
          description: 'Quincy skúsi uhádnuť, čo si nakreslil.',
          icon: Icons.photo_camera_rounded,
          color: const Color(0xFFE9DEFD),
          onTap: () => _open(context, (_) => const VisionPage()),
        ),
      ],
    ),
  );
}

class _Welcome extends StatelessWidget {
  const _Welcome();

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: const Color(0xFF30265B),
      borderRadius: BorderRadius.circular(28),
    ),
    child: Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 12, 12),
      child: Row(
        children: [
          const Expanded(
            flex: 5,
            child: Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Poďme\ntvoriť!',
                    style: TextStyle(
                      color: Color(0xFFFFDA82),
                      fontSize: 33,
                      height: 1.07,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                  SizedBox(height: 10),
                  Text(
                    'Vyber si, čo chceš robiť.',
                    style: TextStyle(color: Colors.white, fontSize: 16),
                  ),
                ],
              ),
            ),
          ),
          Expanded(
            flex: 4,
            child: Image.asset(
              'assets/quincy_mascot.png',
              height: 164,
              fit: BoxFit.contain,
              excludeFromSemantics: true,
            ),
          ),
        ],
      ),
    ),
  );
}

class _PageContent extends StatelessWidget {
  const _PageContent({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SafeArea(
    child: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 620),
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 20),
          children: children,
        ),
      ),
    ),
  );
}

class _Activity extends StatelessWidget {
  const _Activity({
    required this.title,
    required this.description,
    required this.icon,
    required this.color,
    required this.onTap,
    this.preview,
  });

  final String title;
  final String description;
  final IconData icon;
  final Color color;
  final VoidCallback onTap;
  final DrawingOutline? preview;

  @override
  Widget build(BuildContext context) {
    const ink = Color(0xFF272145);
    final drawing = preview;
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: color,
        borderRadius: BorderRadius.circular(23),
        clipBehavior: Clip.antiAlias,
        child: Semantics(
          button: true,
          child: InkWell(
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Row(
                children: [
                  DecoratedBox(
                    decoration: BoxDecoration(
                      color: Colors.white.withValues(alpha: 0.67),
                      borderRadius: BorderRadius.circular(16),
                    ),
                    child: SizedBox.square(
                      dimension: 54,
                      child: drawing == null
                          ? Icon(icon, size: 30, color: ink)
                          : ClipRRect(
                              borderRadius: BorderRadius.circular(16),
                              child: ExcludeSemantics(
                                child: DrawingPreview(outline: drawing),
                              ),
                            ),
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          title,
                          style: const TextStyle(
                            color: ink,
                            fontSize: 22,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        Text(
                          description,
                          style: const TextStyle(color: ink, fontSize: 15),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 6),
                  const Icon(Icons.chevron_right, color: ink),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GrownUpsPage extends StatelessWidget {
  const _GrownUpsPage({required this.voicePage});

  final WidgetBuilder voicePage;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Pre dospelých')),
    body: _PageContent(
      children: [
        _Activity(
          title: 'Otvoriť galériu',
          description:
              'Prehrajte zvuky a sledujte ťahy robota z Quincy Studia.',
          icon: Icons.collections_bookmark_outlined,
          color: const Color(0xFFCAF1DE),
          onTap: () => _open(context, (_) => const GalleryPage()),
        ),
        _Activity(
          title: 'Nahrať a prepísať hlas',
          description: 'Premeňte krátku nahrávku na slovenský text.',
          icon: Icons.mic_none,
          color: const Color(0xFFE9DEFD),
          onTap: () => _open(context, voicePage),
        ),
      ],
    ),
  );
}

class _ColoringLibrary extends StatelessWidget {
  const _ColoringLibrary();

  static final _rocket = DrawingOutline(const [
    [
      Offset(50, 0),
      Offset(64, 15),
      Offset(74, 34),
      Offset(75, 58),
      Offset(66, 75),
      Offset(34, 75),
      Offset(25, 58),
      Offset(26, 34),
      Offset(36, 15),
      Offset(50, 0),
    ],
    [Offset(30, 55), Offset(10, 78), Offset(34, 74)],
    [Offset(70, 55), Offset(90, 78), Offset(66, 74)],
    [
      Offset(50, 31),
      Offset(59, 35),
      Offset(62, 43),
      Offset(59, 51),
      Offset(50, 55),
      Offset(41, 51),
      Offset(38, 43),
      Offset(41, 35),
      Offset(50, 31),
    ],
    [
      Offset(42, 75),
      Offset(39, 88),
      Offset(50, 100),
      Offset(61, 88),
      Offset(58, 75),
    ],
  ]);

  static final _fish = DrawingOutline(const [
    [
      Offset(9, 48),
      Offset(20, 38),
      Offset(32, 32),
      Offset(47, 29),
      Offset(61, 32),
      Offset(75, 40),
      Offset(93, 28),
      Offset(90, 49),
      Offset(93, 70),
      Offset(75, 58),
      Offset(60, 67),
      Offset(47, 70),
      Offset(32, 67),
      Offset(18, 60),
      Offset(9, 48),
    ],
    [Offset(34, 43)],
    [Offset(13, 54), Offset(21, 54), Offset(27, 51)],
    [Offset(49, 48), Offset(64, 43), Offset(60, 56), Offset(49, 48)],
    [Offset(41, 29), Offset(48, 14), Offset(62, 30)],
  ]);

  static final _kite = DrawingOutline(const [
    [
      Offset(49, 0),
      Offset(84, 34),
      Offset(49, 68),
      Offset(14, 34),
      Offset(49, 0),
    ],
    [
      Offset(49, 0),
      Offset(49, 68),
      Offset(58, 79),
      Offset(47, 90),
      Offset(57, 101),
    ],
    [Offset(14, 34), Offset(84, 34)],
    [
      Offset(58, 79),
      Offset(69, 76),
      Offset(67, 87),
      Offset(58, 79),
      Offset(48, 77),
      Offset(49, 85),
      Offset(58, 79),
    ],
  ]);

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Omaľovánky')),
    body: _PageContent(
      children: [
        for (final (name, subtitle, outline, color) in [
          (
            'Raketa',
            'Vyletíme medzi hviezdy.',
            _rocket,
            const Color(0xFFE9DEFD),
          ),
          ('Ryba', 'Zaplávaš si pod vodou?', _fish, const Color(0xFFCAF1DE)),
          (
            'Šarkan',
            'Vyfarbi mu krídla a chvost.',
            _kite,
            const Color(0xFFFFE6A3),
          ),
        ])
          _Activity(
            title: name,
            description: subtitle,
            icon: Icons.palette_outlined,
            preview: outline,
            color: color,
            onTap: () => _open(context, (_) => ColoringPage(outline: outline)),
          ),
        TextButton.icon(
          onPressed: () => _open(context, (_) => const GalleryPage()),
          icon: const Icon(Icons.collections_bookmark_outlined),
          label: const Text('Moje kresby z galérie'),
        ),
      ],
    ),
  );
}

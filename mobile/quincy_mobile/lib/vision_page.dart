import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

class VisionPage extends StatefulWidget {
  const VisionPage({super.key});

  @override
  State<VisionPage> createState() => _VisionPageState();
}

class _VisionPageState extends State<VisionPage> {
  static const _channel = MethodChannel('sk.quincy.mobile/vision');

  bool _busy = false;
  String? _result;
  String? _error;

  Future<void> _recognize(String method) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await _channel.invokeMapMethod<String, Object?>(method);
      if (mounted && result != null) {
        final label = result['label'] as String?;
        setState(() {
          _result = label == null
              ? 'Zatiaľ si nie som istý.'
              : 'Možno je to $label.';
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _result = null;
          _error = switch (error is PlatformException ? error.code : null) {
            'bad_image' => 'Obrázok sa nepodarilo otvoriť. Skús vybrať iný.',
            'camera_unavailable' =>
              'Fotoaparát nie je dostupný. Vyber obrázok zo súboru.',
            _ => 'Rozpoznávanie sa nepodarilo spustiť. Skús to znova.',
          };
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Ukáž kresbu')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 480),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      'Čo si nakreslil?',
                      style: theme.textTheme.headlineSmall,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      'Odfoť kresbu na svetlom papieri alebo vyber obrázok. Quincy skúsi uhádnuť, čo na ňom je.',
                      style: theme.textTheme.bodyLarge,
                    ),
                    const SizedBox(height: 24),
                    FilledButton.icon(
                      onPressed: _busy
                          ? null
                          : () => _recognize('captureImage'),
                      icon: const Icon(Icons.photo_camera_outlined),
                      label: const Text('Odfotiť kresbu'),
                    ),
                    OutlinedButton.icon(
                      key: const Key('vision-choose-image'),
                      onPressed: _busy ? null : () => _recognize('chooseImage'),
                      icon: const Icon(Icons.photo_outlined),
                      label: const Text('Vybrať obrázok'),
                    ),
                    const SizedBox(height: 16),
                    if (_busy)
                      const LinearProgressIndicator(
                        semanticsLabel: 'Hľadám, čo je na obrázku',
                      )
                    else if (_error case final error?)
                      Semantics(liveRegion: true, child: Text(error))
                    else if (_result case final result?)
                      Semantics(
                        liveRegion: true,
                        child: Card(
                          child: Padding(
                            padding: const EdgeInsets.all(20),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(result, style: theme.textTheme.titleLarge),
                                const SizedBox(height: 8),
                                const Text('Ďakujem za obrázok!'),
                              ],
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

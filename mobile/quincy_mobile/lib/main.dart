import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'home_page.dart';
import 'speech_output.dart';
import 'voice_input.dart';

void main() => runApp(const QuincyMobile());

class QuincyMobile extends StatelessWidget {
  const QuincyMobile({
    super.key,
    this.voice = const AndroidVoiceInput(),
    this.speech = const AndroidSpeechOutput(),
  });

  final VoiceInput voice;
  final SpeechOutput speech;

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Quincy',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(
        seedColor: const Color(0xFF6851BD),
        surface: const Color(0xFFFFFBF4),
      ),
      appBarTheme: const AppBarTheme(centerTitle: false),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(minimumSize: const Size(48, 52)),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(minimumSize: const Size(48, 48)),
      ),
    ),
    home: QuincyHome(
      speech: speech,
      voicePage: (_) => VoicePage(voice: voice, speech: speech),
    ),
  );
}

enum _VoiceState { idle, starting, recording, processing, reading }

class VoicePage extends StatefulWidget {
  const VoicePage({super.key, required this.voice, required this.speech});

  final VoiceInput voice;
  final SpeechOutput speech;

  @override
  State<VoicePage> createState() => _VoicePageState();
}

class _VoicePageState extends State<VoicePage> with WidgetsBindingObserver {
  static const _limit = Duration(seconds: 15);
  final _elapsed = Stopwatch();
  _VoiceState _state = _VoiceState.idle;
  VoiceTranscript? _transcript;
  String? _error;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    if (_state == _VoiceState.recording) {
      unawaited(widget.voice.cancelRecording().catchError((Object _) {}));
    }
    if (_state == _VoiceState.reading) {
      unawaited(widget.speech.stop().catchError((Object _) {}));
    }
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused && _state == _VoiceState.recording) {
      unawaited(_cancel());
    }
  }

  Future<void> _record() async {
    setState(() {
      _error = null;
      _state = _VoiceState.starting;
    });
    try {
      await widget.voice.startRecording();
      if (!mounted) {
        await widget.voice.cancelRecording();
        return;
      }
      _elapsed
        ..reset()
        ..start();
      setState(() => _state = _VoiceState.recording);
      _timer = Timer.periodic(const Duration(milliseconds: 200), (_) {
        if (_elapsed.elapsed >= _limit) {
          unawaited(_stop());
        } else {
          setState(() {});
        }
      });
    } catch (error) {
      _showError(error);
    }
  }

  void _stopTimer() {
    _timer?.cancel();
    _elapsed.stop();
  }

  Future<void> _stop() {
    _stopTimer();
    return _transcribe(widget.voice.stopAndTranscribe);
  }

  Future<void> _cancel() async {
    _stopTimer();
    setState(() => _state = _VoiceState.starting);
    try {
      await widget.voice.cancelRecording();
      if (mounted) setState(() => _state = _VoiceState.idle);
    } catch (error) {
      _showError(error);
    }
  }

  Future<void> _transcribe(Future<VoiceTranscript?> Function() convert) async {
    setState(() {
      _error = null;
      _state = _VoiceState.processing;
    });
    try {
      final transcript = await convert();
      if (!mounted) return;
      setState(() {
        if (transcript != null) _transcript = transcript;
        _state = _VoiceState.idle;
      });
    } catch (error) {
      _showError(error);
    }
  }

  Future<void> _read(String text) async {
    setState(() {
      _error = null;
      _state = _VoiceState.reading;
    });
    try {
      await widget.speech.speak(text);
      if (mounted) setState(() => _state = _VoiceState.idle);
    } catch (error) {
      _showPlaybackError(error);
    }
  }

  Future<void> _stopReading() async {
    try {
      await widget.speech.stop();
    } catch (error) {
      _showPlaybackError(error);
    }
  }

  void _showPlaybackError(Object error) {
    if (!mounted) return;
    setState(() {
      _state = _VoiceState.idle;
      _error = error is PlatformException && error.code == 'text_too_long'
          ? 'Tento prepis je na prehratie príliš dlhý.'
          : 'Prepis sa nepodarilo prečítať nahlas.';
    });
  }

  void _showError(Object error) {
    if (!mounted) return;
    final code = error is PlatformException ? error.code : null;
    setState(() {
      _state = _VoiceState.idle;
      _error = switch (code) {
        'mic_permission' =>
          'Povoľte mikrofón v nastaveniach Androidu a skúste znova.',
        'mic_unavailable' =>
          'Mikrofón je nedostupný. Skúste nahrať hlas znova.',
        'bad_wav' =>
          'Túto nahrávku neviem prečítať. Skúste nahrať hlas priamo tu.',
        'bad_duration' => 'Nahrávka musí mať od 0,25 do 15 sekúnd.',
        'no_speech' => 'V nahrávke nebolo počuť reč.',
        _ => 'Prepis sa nepodaril. Skúste to znova.',
      };
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final recording = _state == _VoiceState.recording;
    final processing = _state == _VoiceState.processing;
    final reading = _state == _VoiceState.reading;
    final idle = _state == _VoiceState.idle;
    final transcript = _transcript;
    return Scaffold(
      appBar: AppBar(title: const Text('Hlas a prepis')),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: ListView(
              padding: const EdgeInsets.all(24),
              children: [
                DecoratedBox(
                  decoration: BoxDecoration(
                    color: colors.primaryContainer,
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Text('Nahrávka', style: theme.textTheme.titleLarge),
                        const SizedBox(height: 8),
                        Text(
                          recording
                              ? 'Nahrávam · ${_elapsed.elapsed.inSeconds} / 15 s'
                              : 'Nahrajte krátku vetu po slovensky. Quincy ju prepíše na text.',
                        ),
                        const SizedBox(height: 20),
                        FilledButton.icon(
                          key: const Key('voice-record'),
                          onPressed: recording
                              ? _stop
                              : (idle ? _record : null),
                          icon: Icon(recording ? Icons.stop : Icons.mic),
                          label: Text(
                            recording ? 'Zastaviť a prepísať' : 'Nahrať hlas',
                          ),
                        ),
                        if (recording)
                          TextButton(
                            key: const Key('voice-cancel'),
                            onPressed: _cancel,
                            child: const Text('Zrušiť nahrávku'),
                          ),
                        if (!recording)
                          OutlinedButton.icon(
                            key: const Key('voice-import'),
                            onPressed: idle
                                ? () => _transcribe(widget.voice.importWav)
                                : null,
                            icon: const Icon(Icons.audio_file_outlined),
                            label: const Text('Otvoriť zvukový súbor (WAV)'),
                          ),
                      ],
                    ),
                  ),
                ),
                if (processing) ...[
                  const SizedBox(height: 20),
                  const LinearProgressIndicator(),
                  const SizedBox(height: 10),
                  const Text('Prepisujem nahrávku na zariadení.'),
                ],
                if (_error case final error?) ...[
                  const SizedBox(height: 20),
                  Semantics(
                    liveRegion: true,
                    child: Text(error, style: TextStyle(color: colors.error)),
                  ),
                ],
                if (transcript != null) ...[
                  const SizedBox(height: 24),
                  Text('Prepis', style: theme.textTheme.titleLarge),
                  const SizedBox(height: 8),
                  SelectableText(transcript.text),
                  Wrap(
                    spacing: 8,
                    children: [
                      TextButton.icon(
                        onPressed: reading
                            ? _stopReading
                            : (idle ? () => _read(transcript.text) : null),
                        icon: Icon(reading ? Icons.stop : Icons.volume_up),
                        label: Text(
                          reading ? 'Zastaviť čítanie' : 'Prečítať prepis',
                        ),
                      ),
                      TextButton.icon(
                        onPressed: () async {
                          await Clipboard.setData(
                            ClipboardData(text: transcript.text),
                          );
                          if (!context.mounted) return;
                          ScaffoldMessenger.of(context).showSnackBar(
                            const SnackBar(
                              content: Text('Prepis skopírovaný.'),
                            ),
                          );
                        },
                        icon: const Icon(Icons.copy),
                        label: const Text('Kopírovať prepis'),
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

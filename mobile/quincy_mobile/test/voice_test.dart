import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart' show FilledButton, MaterialApp;
import 'package:mobile/main.dart';
import 'package:mobile/speech_output.dart';
import 'package:mobile/voice_input.dart';

class TestVoiceInput implements VoiceInput {
  final Completer<VoiceTranscript> transcription = Completer<VoiceTranscript>();
  String? failure;
  int stops = 0;
  int cancels = 0;

  @override
  Future<void> startRecording() async {
    final error = failure;
    if (error != null) throw PlatformException(code: error);
  }

  @override
  Future<VoiceTranscript> stopAndTranscribe() {
    stops++;
    return transcription.future;
  }

  @override
  Future<void> cancelRecording() async => cancels++;

  @override
  Future<VoiceTranscript?> importWav() async => null;
}

class TestSpeechOutput implements SpeechOutput {
  final Completer<void> playback = Completer<void>();
  String? spoken;
  int stops = 0;

  @override
  Future<void> speak(String text) {
    spoken = text;
    return playback.future;
  }

  @override
  Future<void> stop() async {
    stops++;
    playback.complete();
  }
}

void main() {
  testWidgets('reads the active transcript aloud and stops on request', (
    tester,
  ) async {
    final input = TestVoiceInput();
    final output = TestSpeechOutput();
    await tester.pumpWidget(
      MaterialApp(
        home: VoicePage(voice: input, speech: output),
      ),
    );
    expect(find.text('Prečítať prepis'), findsNothing);
    await tester.tap(find.byKey(const Key('voice-record')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('voice-record')));
    input.transcription.complete(const VoiceTranscript('Dobrý deň, Quincy.'));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Prečítať prepis'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Prečítať prepis'));
    await tester.pump();
    expect(output.spoken, 'Dobrý deň, Quincy.');
    expect(
      tester
          .widget<FilledButton>(find.byKey(const Key('voice-record')))
          .onPressed,
      isNull,
    );
    await tester.ensureVisible(find.text('Zastaviť čítanie'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Zastaviť čítanie'));
    await tester.pumpAndSettle();
    expect(output.stops, 1);
    expect(find.text('Prečítať prepis'), findsOneWidget);
    expect(find.text('Dobrý deň, Quincy.'), findsOneWidget);
  });

  testWidgets('record, stop and show the Slovak transcript', (tester) async {
    final input = TestVoiceInput();
    await tester.pumpWidget(
      MaterialApp(
        home: VoicePage(voice: input, speech: TestSpeechOutput()),
      ),
    );
    await tester.tap(find.byKey(const Key('voice-record')));
    await tester.pump();
    expect(find.text('Zastaviť a prepísať'), findsOneWidget);

    await tester.tap(find.byKey(const Key('voice-record')));
    await tester.pump();
    expect(input.stops, 1);
    expect(find.text('Prepisujem nahrávku na zariadení.'), findsOneWidget);
    input.transcription.complete(const VoiceTranscript('Dobrý deň, Quincy.'));
    await tester.pumpAndSettle();
    expect(find.text('Dobrý deň, Quincy.'), findsOneWidget);
  });

  testWidgets('cancel recording and return to idle', (tester) async {
    final input = TestVoiceInput();
    await tester.pumpWidget(
      MaterialApp(
        home: VoicePage(voice: input, speech: TestSpeechOutput()),
      ),
    );
    await tester.tap(find.byKey(const Key('voice-record')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('voice-cancel')));
    await tester.pumpAndSettle();
    expect(input.cancels, 1);
    expect(input.stops, 0);
    expect(find.text('Nahrať hlas'), findsOneWidget);
  });

  testWidgets('permission denial is visible and permits another attempt', (
    tester,
  ) async {
    final input = TestVoiceInput()..failure = 'mic_permission';
    await tester.pumpWidget(
      MaterialApp(
        home: VoicePage(voice: input, speech: TestSpeechOutput()),
      ),
    );
    await tester.tap(find.byKey(const Key('voice-record')));
    await tester.pumpAndSettle();
    expect(
      find.text('Povoľte mikrofón v nastaveniach Androidu a skúste znova.'),
      findsOneWidget,
    );
    expect(find.text('Nahrať hlas'), findsOneWidget);
  });
}

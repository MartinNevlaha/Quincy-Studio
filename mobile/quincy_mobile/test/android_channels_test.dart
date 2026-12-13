import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/package_library.dart';
import 'package:mobile/quincy_teacher.dart';
import 'package:mobile/speech_output.dart';
import 'package:mobile/voice_input.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
  const libraryChannel = MethodChannel('sk.quincy.mobile/library');
  const progressChannel = MethodChannel('sk.quincy.mobile/progress');
  const voiceChannel = MethodChannel('sk.quincy.mobile/voice');

  tearDown(() {
    for (final channel in [libraryChannel, progressChannel, voiceChannel]) {
      messenger.setMockMethodCallHandler(channel, null);
    }
  });

  test(
    'the library decodes a package and preview from Android messages',
    () async {
      const library = AndroidPackageLibrary();
      const message = {
        'id': '31a2daeb2c3d',
        'title': 'Ovocie',
        'language': 'sk',
        'drawings': ['lc1fe00/L0D1.pmd'],
        'sounds': ['lc1fe00/L0S1.snd'],
      };
      var imports = 0;
      var exports = 0;
      final playback = <String>[];
      messenger.setMockMethodCallHandler(libraryChannel, (call) async {
        switch (call.method) {
          case 'playSound':
            expect(call.arguments, {
              'id': message['id'],
              'name': 'lc1fe00/L0S1.snd',
            });
            playback.add(call.method);
            return null;
          case 'stopSound':
            playback.add(call.method);
            return null;
          case 'list':
            return [message];
          case 'import':
            return ++imports == 1 ? message : null;
          case 'export':
            expect(call.arguments, {
              'id': message['id'],
              'title': message['title'],
            });
            return ++exports == 1 ? true : null;
          case 'preview':
            expect((call.arguments as Map)['id'], message['id']);
            return [
              [
                [1, 2.5],
                [2, 1.5],
              ],
            ];
        }
        fail('Unexpected method ${call.method}');
      });
      final listed = (await library.list()).single;
      await library.playSound(listed.id, listed.sounds.single);
      await library.stopSound();
      expect(playback, ['playSound', 'stopSound']);
      expect(listed.language, 'sk');
      expect((await library.importPackage())?.title, 'Ovocie');
      expect(await library.importPackage(), isNull);
      expect(await library.exportPackage(listed), isTrue);
      expect(await library.exportPackage(listed), isFalse);
      expect(await library.preview(listed.id, listed.drawings.single), [
        [const Offset(1, 2.5), const Offset(2, 1.5)],
      ]);
    },
  );

  test('Android progress replies preserve age and aggregate scores', () async {
    const store = AndroidProgressStore();
    final calls = <MethodCall>[];
    messenger.setMockMethodCallHandler(progressChannel, (call) async {
      calls.add(call);
      return {
        'age': 7,
        'topics': {
          'numbers': {'attempts': 5, 'correct': 4},
        },
      };
    });
    expect((await store.load()).age, 7);
    expect((await store.setAge(7)).stats(StudyTopic.numbers).accuracy, 0.8);
    expect(
      (await store.record(
        StudyTopic.numbers,
        false,
      )).stats(StudyTopic.letters).attempts,
      0,
    );
    expect(calls.map((call) => call.method), ['load', 'setAge', 'record']);
    expect(calls[1].arguments, {'age': 7});
    expect(calls[2].arguments, {'topic': 'numbers', 'correct': false});
    expect(TeacherProgress.fromMessage({}).age, 5);
  });

  test('speech input and output call the offline Android channel', () async {
    const voice = AndroidVoiceInput();
    const speech = AndroidSpeechOutput();
    final methods = <String>[];
    var imports = 0;
    var stops = 0;
    messenger.setMockMethodCallHandler(voiceChannel, (call) async {
      methods.add(call.method);
      if (call.method == 'stopAndTranscribe') {
        return ++stops == 1 ? 'Dobrý deň.' : null;
      }
      if (call.method == 'importWav') {
        return ++imports == 1 ? 'Slovenský hlas.' : null;
      }
      if (call.method == 'speak') {
        expect(call.arguments, {'text': 'Dobrý deň.'});
      }
      return null;
    });
    await voice.startRecording();
    final transcript = await voice.stopAndTranscribe();
    await speech.speak(transcript.text);
    await speech.stop();
    await voice.cancelRecording();
    expect((await voice.importWav())?.text, 'Slovenský hlas.');
    expect(await voice.importWav(), isNull);
    await expectLater(
      voice.stopAndTranscribe(),
      throwsA(isA<PlatformException>()),
    );
    expect(methods, [
      'startRecording',
      'stopAndTranscribe',
      'speak',
      'stopSpeaking',
      'cancelRecording',
      'importWav',
      'importWav',
      'stopAndTranscribe',
    ]);
  });
}

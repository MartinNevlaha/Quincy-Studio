import 'package:flutter/services.dart';

abstract interface class SpeechOutput {
  Future<void> speak(String text);
  Future<void> stop();
}

class AndroidSpeechOutput implements SpeechOutput {
  const AndroidSpeechOutput();

  static const _channel = MethodChannel('sk.quincy.mobile/voice');

  @override
  Future<void> speak(String text) =>
      _channel.invokeMethod<void>('speak', {'text': text});

  @override
  Future<void> stop() => _channel.invokeMethod<void>('stopSpeaking');
}

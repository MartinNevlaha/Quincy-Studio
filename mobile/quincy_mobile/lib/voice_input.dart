import 'package:flutter/services.dart';

class VoiceTranscript {
  const VoiceTranscript(this.text);

  final String text;
}

abstract interface class VoiceInput {
  Future<void> startRecording();
  Future<VoiceTranscript> stopAndTranscribe();
  Future<void> cancelRecording();
  Future<VoiceTranscript?> importWav();
}

class AndroidVoiceInput implements VoiceInput {
  const AndroidVoiceInput();

  static const _channel = MethodChannel('sk.quincy.mobile/voice');

  @override
  Future<void> startRecording() => _channel.invokeMethod('startRecording');

  @override
  Future<VoiceTranscript> stopAndTranscribe() async {
    final text = await _channel.invokeMethod<String>('stopAndTranscribe');
    if (text == null) throw PlatformException(code: 'no_speech');
    return VoiceTranscript(text);
  }

  @override
  Future<void> cancelRecording() => _channel.invokeMethod('cancelRecording');

  @override
  Future<VoiceTranscript?> importWav() async {
    final text = await _channel.invokeMethod<String>('importWav');
    return text == null ? null : VoiceTranscript(text);
  }
}

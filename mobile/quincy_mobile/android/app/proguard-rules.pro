# Sherpa's JNI resolves these Kotlin fields and constructors by name.
-keep class com.k2fsa.sherpa.onnx.OfflineTts** { *; }
-keep class com.k2fsa.sherpa.onnx.GeneratedAudio { *; }
# Keep the JNI bindings used by the bundled CPU model. LiteRT's optional asset
# delivery classes can be removed because this app opens its model from the APK.
-keepclasseswithmembers,includedescriptorclasses class com.google.ai.edge.litert.** { native <methods>; }
-keep class com.google.ai.edge.litert.LiteRtException { *; }
-keep class com.google.ai.edge.litert.TensorBufferRequirements { *; }
-keep class com.google.ai.edge.litert.TensorType** { *; }

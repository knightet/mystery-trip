# Release builds only.

# The Kakao SDK says nothing about shrinking, and its native code finds its Java classes by name.
-keep class com.kakao.vectormap.** { *; }

# The Kakao SDK writes the app key and every answer to the log. Nobody reads the log of a release.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
    public static int i(...);
}

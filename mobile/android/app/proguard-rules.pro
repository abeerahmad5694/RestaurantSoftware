# Keep the JavaScript bridge methods reachable from JavaScript.
-keepclassmembers class com.alphapos.app.MainActivity$Bridge {
    public *;
}

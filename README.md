# LiveFeed Scanner

**For a conveyor with a CCTV or IP camera, use the [PC version](desktop/README.md).** The rest of this page is about the Android app.

An Android app that watches items through the phone camera and beeps when an item is **not** one you uploaded.

| In the scan box | Screen | Sound |
|---|---|---|
| Nothing | Grey, "Waiting for an item" | None |
| An uploaded item | Green, item name | None |
| Any other item | Red, "NOT MATCHED" | Beep and vibration, repeated every 3 seconds |

Everything runs on the phone. The app has no internet permission, so your images stay on the device.

## Install

1. Download the APK from [Releases](https://github.com/mahimapaseda/LiveFeedScanner/releases/tag/v1.0.0) on an Android 8.0 or newer phone.
2. Open it and allow installs from your browser or file manager when Android asks.

## Use

1. **Items → Upload images.** Fit the item tightly in the square, name it and save. Add 3 or 4 photos of each item from different sides. **Add this item** on the Scan screen does the same with the camera.
2. **Scan → Set empty view.** Point the camera at the empty place first. Do this again when you change the place or the lighting.
3. **Start scanning.** Hold one item at a time so it fills most of the box.

If it beeps for a correct item, lower **Match needed** in Settings or add more photos. If it stays silent for a wrong item, raise it. The Scan screen shows the live score.

The beep uses the phone's alarm volume.

## Limits

- Items that look almost the same, such as two flavours in similar packets, can be confused.
- It compares one item at a time.
- It scans only while the app is open on screen.
- It uses the phone's own camera. For CCTV and IP cameras, use the [PC version](desktop/README.md).

## Build

You need JDK 17 and Android SDK 36.

```
./gradlew testDebugUnitTest assembleDebug
```

`assembleRelease` signs the APK when `~/.android-keys/livefeedscanner/keystore.properties` exists (or the file named by `LFS_SIGNING_PROPERTIES`). It needs `storeFile`, `storePassword`, `keyAlias` and `keyPassword`.

## How matching works

Each image becomes a MobileNetV3 embedding (MediaPipe Image Embedder) plus a colour histogram. The score is 70% embedding similarity and 30% colour overlap. The live box is checked whole and in five overlapping parts, and the best score counts. The default of 55% was chosen on COIL-100 product images. A result must hold for 3 frames before the state changes.

The bundled model, `mobilenet_v3_large.tflite`, is published by Google for [MediaPipe Image Embedder](https://ai.google.dev/edge/mediapipe/solutions/vision/image_embedder).

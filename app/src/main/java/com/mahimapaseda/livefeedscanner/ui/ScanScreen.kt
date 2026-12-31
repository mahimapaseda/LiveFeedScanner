package com.mahimapaseda.livefeedscanner.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.AspectRatio
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mahimapaseda.livefeedscanner.AppViewModel
import com.mahimapaseda.livefeedscanner.ScanState
import com.mahimapaseda.livefeedscanner.camera.FrameAnalyzer
import com.mahimapaseda.livefeedscanner.camera.ImageOps
import com.mahimapaseda.livefeedscanner.match.Verdict
import java.util.concurrent.Executors
import kotlin.math.roundToInt

private val Green = Color(0xFF1B7F4B)
private val Red = Color(0xFFC62828)
private val Grey = Color(0xFF37424B)

@Composable
fun ScanScreen(viewModel: AppViewModel, openItems: () -> Unit) {
    val context = LocalContext.current
    fun allowed() = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
        PackageManager.PERMISSION_GRANTED

    var granted by remember { mutableStateOf(allowed()) }
    val request = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted = it }
    LaunchedEffect(Unit) { if (!granted) request.launch(Manifest.permission.CAMERA) }
    // The user may come back from the system settings with the permission turned on.
    LifecycleResumeEffect(Unit) {
        granted = allowed()
        onPauseOrDispose { viewModel.cameraStopped() }
    }

    if (granted) {
        Scanner(viewModel, openItems)
    } else {
        Column(
            Modifier.fillMaxSize().padding(24.dp),
            Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
            Alignment.CenterHorizontally,
        ) {
            Text("Camera access is needed to scan items.", textAlign = TextAlign.Center)
            Button(onClick = { request.launch(Manifest.permission.CAMERA) }) { Text("Allow camera") }
            TextButton(onClick = {
                context.startActivity(
                    Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)),
                )
            }) { Text("Open phone settings") }
        }
    }
}

@Composable
private fun Scanner(viewModel: AppViewModel, openItems: () -> Unit) {
    val library by viewModel.library.collectAsStateWithLifecycle()
    val scan by viewModel.scan.collectAsStateWithLifecycle()
    val ready by viewModel.ready.collectAsStateWithLifecycle()
    var cameraError by remember { mutableStateOf<String?>(null) }

    val view = LocalView.current
    DisposableEffect(scan.running) {
        view.keepScreenOn = scan.running
        onDispose { view.keepScreenOn = false }
    }

    val color = if (!scan.running) Grey else when (scan.state) {
        Verdict.MATCH -> Green
        Verdict.MISMATCH -> Red
        else -> Grey
    }
    Column(Modifier.fillMaxSize()) {
        // The preview has the same 3:4 shape as the analysed frame, so the box drawn here is
        // exactly the area that gets compared.
        Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) {
            Box(Modifier.aspectRatio(3f / 4f), Alignment.Center) {
                CameraPreview(viewModel, onError = { cameraError = it })
                Box(
                    Modifier.fillMaxWidth(ImageOps.BOX_FRACTION).aspectRatio(1f)
                        .border(4.dp, if (color == Grey) Color.White else color, RoundedCornerShape(12.dp)),
                )
            }
        }
        StatusPanel(scan, color, cameraError ?: when {
            !ready -> "Loading…"
            library.items.isEmpty() -> "Step 1: add the items that are allowed"
            library.empty == null -> "Step 2: point at the empty place and tap Set empty view"
            else -> null
        })
        Column(Modifier.padding(12.dp), Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(viewModel::setEmptyView, Modifier.weight(1f), enabled = ready && !scan.running) {
                    Text(if (library.empty == null) "Set empty view" else "Reset empty view")
                }
                OutlinedButton(viewModel::captureItem, Modifier.weight(1f), enabled = ready && !scan.running) {
                    Text("Add this item")
                }
            }
            when {
                scan.running -> Button(viewModel::stopScan, Modifier.fillMaxWidth()) { Text("Stop") }
                ready && library.items.isEmpty() ->
                    Button(openItems, Modifier.fillMaxWidth()) { Text("Upload images") }
                else -> Button(
                    { viewModel.startScan() }, Modifier.fillMaxWidth(),
                    enabled = ready && library.empty != null && cameraError == null,
                ) { Text("Start scanning") }
            }
        }
    }
}

@Composable
private fun StatusPanel(scan: ScanState, color: Color, notReady: String?) {
    val result = scan.result
    val title = when {
        notReady != null -> notReady
        !scan.running -> "Ready"
        scan.state == Verdict.MATCH -> "✓ ${result?.itemName ?: "Matched"}"
        scan.state == Verdict.MISMATCH -> "✕ NOT MATCHED"
        else -> "Waiting for an item"
    }
    Column(
        // Fixed minimum height, so the camera preview does not move when the text changes.
        Modifier.fillMaxWidth().background(color).heightIn(min = 88.dp).padding(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            title,
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            color = Color.White,
            style = if (scan.running) MaterialTheme.typography.headlineSmall else MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        if (scan.running && result?.itemName != null) {
            Text(
                "Closest: ${result.itemName}, ${(result.score * 100).roundToInt()}%",
                color = Color.White, style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

@Composable
private fun CameraPreview(viewModel: AppViewModel, onError: (String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val previewView = remember {
        PreviewView(context).apply {
            scaleType = PreviewView.ScaleType.FIT_CENTER
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        }
    }
    DisposableEffect(owner) {
        val executor = Executors.newSingleThreadExecutor()
        val future = ProcessCameraProvider.getInstance(context)
        var disposed = false
        val shape = ResolutionSelector.Builder()
            .setAspectRatioStrategy(AspectRatioStrategy(AspectRatio.RATIO_4_3, AspectRatioStrategy.FALLBACK_RULE_AUTO))
            .build()
        val preview = Preview.Builder().setResolutionSelector(shape).build()
        val analysis = ImageAnalysis.Builder()
            .setResolutionSelector(shape)
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .build()
        future.addListener({
            if (!disposed) try {
                val provider = future.get()
                val camera = if (provider.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA)) {
                    CameraSelector.DEFAULT_BACK_CAMERA
                } else {
                    CameraSelector.DEFAULT_FRONT_CAMERA
                }
                preview.surfaceProvider = previewView.surfaceProvider
                analysis.setAnalyzer(executor, FrameAnalyzer(onBox = viewModel::onBox))
                provider.bindToLifecycle(owner, camera, preview, analysis)
            } catch (e: Exception) {
                android.util.Log.e("ScanScreen", "Camera failed", e)
                onError("The camera could not be opened")
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            disposed = true
            analysis.clearAnalyzer()
            if (future.isDone) runCatching { future.get().unbind(preview, analysis) }
            executor.shutdown()
            viewModel.cameraStopped()
        }
    }
    AndroidView({ previewView }, Modifier.fillMaxSize())
}

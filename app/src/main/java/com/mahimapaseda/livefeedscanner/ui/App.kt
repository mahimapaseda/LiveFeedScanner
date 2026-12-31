package com.mahimapaseda.livefeedscanner.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.mahimapaseda.livefeedscanner.AppViewModel

private val Colors = darkColorScheme(
    primary = Color(0xFF8FD8FF),
    onPrimary = Color(0xFF00344A),
    secondaryContainer = Color(0xFF24404F),
    onSecondaryContainer = Color(0xFFD3EEFF),
    background = Color(0xFF101418),
    surface = Color(0xFF101418),
    surfaceContainer = Color(0xFF1A2026),
    surfaceVariant = Color(0xFF242C33),
)

enum class Tab(val title: String, val icon: ImageVector) {
    Scan("Scan", Icons.Default.Search),
    Items("Items", Icons.AutoMirrored.Filled.List),
    Settings("Settings", Icons.Default.Settings),
}

@Composable
fun App(viewModel: AppViewModel = viewModel()) = MaterialTheme(colorScheme = Colors) {
    var tab by rememberSaveable { mutableStateOf(Tab.Scan) }
    val pending by viewModel.pending.collectAsStateWithLifecycle()
    val message by viewModel.message.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }

    LaunchedEffect(message) {
        message?.let {
            snackbar.showSnackbar(it)
            viewModel.messageShown()
        }
    }
    BackHandler(tab != Tab.Scan) { tab = Tab.Scan }

    Scaffold(
        bottomBar = {
            if (pending.isEmpty()) NavigationBar {
                Tab.entries.forEach {
                    NavigationBarItem(
                        selected = tab == it,
                        onClick = { tab = it },
                        icon = { Icon(it.icon, contentDescription = null) },
                        label = { Text(it.title) },
                    )
                }
            }
        },
    ) { padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            val photo = pending.firstOrNull()
            when {
                photo != null -> CropScreen(viewModel, photo, pending.size)
                tab == Tab.Scan -> ScanScreen(viewModel, openItems = { tab = Tab.Items })
                tab == Tab.Items -> ItemsScreen(viewModel)
                else -> SettingsScreen(viewModel)
            }
            // At the top, because at the bottom it would cover the Start button.
            SnackbarHost(snackbar, Modifier.align(Alignment.TopCenter))
        }
    }
}

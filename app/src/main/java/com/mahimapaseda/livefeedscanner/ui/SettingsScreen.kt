package com.mahimapaseda.livefeedscanner.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mahimapaseda.livefeedscanner.AppViewModel
import com.mahimapaseda.livefeedscanner.match.Matcher
import kotlin.math.roundToInt

@Composable
fun SettingsScreen(viewModel: AppViewModel) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        Arrangement.spacedBy(12.dp),
    ) {
        Text("Settings", style = MaterialTheme.typography.headlineSmall)
        Text(
            "Match needed: ${(settings.threshold * 100).roundToInt()}%",
            style = MaterialTheme.typography.titleMedium,
        )
        Slider(
            settings.threshold, { viewModel.changeSettings(settings.copy(threshold = it)) },
            Modifier.semantics { contentDescription = "Match needed" },
            valueRange = 0.4f..0.95f,
        )
        Text(
            "Beeps for a correct item? Move it left. Stays silent for a wrong item? Move it right. " +
                "The Scan screen shows the live score.",
            style = MaterialTheme.typography.bodyMedium,
        )
        TextButton({ viewModel.changeSettings(settings.copy(threshold = Matcher.DEFAULT_THRESHOLD)) }) {
            Text("Use the default")
        }
        Toggle("Beep", settings.sound) { viewModel.changeSettings(settings.copy(sound = it)) }
        Toggle("Vibrate", settings.vibrate) { viewModel.changeSettings(settings.copy(vibrate = it)) }
        OutlinedButton(viewModel::testAlert, Modifier.fillMaxWidth()) { Text("Test alert") }
        Text("The beep uses the phone's alarm volume.", style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun Toggle(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().toggleable(checked, role = Role.Switch, onValueChange = onChange).padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
        Switch(checked, onCheckedChange = null)
    }
}

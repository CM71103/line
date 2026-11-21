package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.data.arr
import ai.equal.companion.data.asStr
import ai.equal.companion.data.bool
import ai.equal.companion.data.str
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun SettingsScreen(vm: AppViewModel, onBack: () -> Unit) {
    val s by vm.ui.collectAsState()
    var server by remember { mutableStateOf(vm.prefs.server) }
    var token by remember { mutableStateOf(vm.prefs.token) }
    var speak by remember { mutableStateOf(vm.prefs.speakReplies) }
    Column(Modifier.fillMaxSize().background(C.Bg).padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back", tint = C.Ink) }
            Text("Settings", style = MaterialTheme.typography.titleMedium)
        }
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(server, { server = it }, label = { Text("Agent server URL") }, singleLine = true,
            modifier = Modifier.fillMaxWidth(), colors = fieldColors(),
            supportingText = { Text("Laptop: http://<laptop-ip>:8080 · Cloud: your AWS URL") })
        OutlinedTextField(token, { token = it }, label = { Text("Device token") }, singleLine = true,
            modifier = Modifier.fillMaxWidth(), colors = fieldColors())
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 8.dp)) {
            Text("Speak replies aloud", modifier = Modifier.weight(1f))
            Switch(speak, { speak = it })
        }
        Button(onClick = { vm.saveSettings(server, token, speak); onBack() }, modifier = Modifier.fillMaxWidth()) {
            Text("Save & reconnect")
        }
        Spacer(Modifier.height(20.dp))
        val ctx = androidx.compose.ui.platform.LocalContext.current
        val handsOn = ai.equal.companion.device.PhoneHands.isOn
        Text("Phone hands", style = MaterialTheme.typography.titleMedium)
        Text(if (handsOn) "On — Unequal can open apps and read the screen when you ask. Sends, payments and deletes always ask you first."
             else "Off — turn on “Unequal phone hands” in Accessibility so Unequal can use your apps for you.",
            color = C.Muted, style = MaterialTheme.typography.bodySmall)
        androidx.compose.material3.OutlinedButton(onClick = {
            ctx.startActivity(android.content.Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }, modifier = Modifier.padding(top = 6.dp)) { Text(if (handsOn) "Manage in Accessibility" else "Turn on phone hands") }
        Spacer(Modifier.height(14.dp))
        Text("Background knowledge", style = MaterialTheme.typography.titleMedium)
        Text("Every ~15 minutes, even with the app closed: new SMS, calls, calendar and contacts. Notifications stream live once allowed. OTPs are never stored.",
            color = C.Muted, style = MaterialTheme.typography.bodySmall)
        androidx.compose.material3.OutlinedButton(onClick = {
            ctx.startActivity(android.content.Intent(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
        }, modifier = Modifier.padding(top = 6.dp)) { Text("Allow notification access") }
        Spacer(Modifier.height(20.dp))
        val c = s.config
        Text("Connection: ${s.conn}", style = MaterialTheme.typography.bodyMedium)
        if (c != null) {
            Text("Models: " + c.arr("llm_providers").joinToString { it.asStr() }.ifBlank { "none configured" },
                color = C.Muted, style = MaterialTheme.typography.bodySmall)
            Text("Computer: ${c.str("browser_mode")} · Indic voice: ${if (c.bool("voice_stt") == true) "Sarvam" else "device only"}",
                color = C.Muted, style = MaterialTheme.typography.bodySmall)
        }
    }
}

package ai.equal.companion

import ai.equal.companion.ui.C
import ai.equal.companion.ui.HomeScreen
import ai.equal.companion.ui.MemoryScreen
import ai.equal.companion.ui.PendingInput
import ai.equal.companion.ui.SettingsScreen
import ai.equal.companion.ui.TaskScreen
import ai.equal.companion.ui.UnequalTheme
import ai.equal.companion.ui.fieldColors
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Base64
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import java.io.ByteArrayOutputStream

data class SharedItem(val text: String, val imageB64: String?, val mime: String?)

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()
    private var shared by mutableStateOf<SharedItem?>(null)

    private val micPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) vm.startListening() else vm.toast("Microphone permission is needed to talk to Unequal")
    }
    private val contextPermissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        vm.syncContext()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleShare(intent)
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            registerForActivityResult(ActivityResultContracts.RequestPermission()) {}.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        setContent {
            UnequalTheme {
                val nav = rememberNavController()
                val s by vm.ui.collectAsState()
                LaunchedEffect(s.toast) {
                    s.toast?.let { Toast.makeText(this@MainActivity, it, Toast.LENGTH_LONG).show(); vm.toast(null) }
                }
                Box(Modifier.fillMaxSize().background(C.Bg).safeDrawingPadding()) {
                    NavHost(nav, startDestination = "home") {
                        composable("home") {
                            HomeScreen(vm, onOpenTask = { nav.navigate("task/$it") }, onMemory = { nav.navigate("memory") },
                                onSettings = { nav.navigate("settings") }, onMic = ::toggleMic)
                        }
                        composable("task/{id}") { back ->
                            TaskScreen(vm, back.arguments?.getString("id")!!, onBack = { nav.popBackStack() },
                                onOpenTask = { nav.navigate("task/$it") })
                        }
                        composable("memory") { MemoryScreen(vm, onBack = { nav.popBackStack() }, ::askContextPermissions) }
                        composable("settings") { SettingsScreen(vm, onBack = { nav.popBackStack() }) }
                    }
                    PendingInput(vm, s.pending)
                    shared?.let { item ->
                        ShareDialog(item, onDismiss = { shared = null }) { runTask, instruction ->
                            vm.share(item.text, item.imageB64, item.mime, runTask, instruction) { id -> nav.navigate("task/$id") }
                            shared = null
                        }
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShare(intent)
    }

    private fun toggleMic() {
        if (vm.ui.value.voice == VoiceState.LISTENING) {
            vm.stopListening(); return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            vm.startListening()
        } else micPermission.launch(Manifest.permission.RECORD_AUDIO)
    }

    private fun askContextPermissions() {
        val need = listOf(Manifest.permission.READ_CONTACTS, Manifest.permission.READ_SMS, Manifest.permission.READ_CALL_LOG,
            Manifest.permission.READ_CALENDAR)
            .filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (need.isNotEmpty()) contextPermissions.launch(need.toTypedArray())
    }

    private fun handleShare(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty()
        @Suppress("DEPRECATION")
        val uri: Uri? = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        else intent.getParcelableExtra(Intent.EXTRA_STREAM)
        val img = if (uri != null && intent.type?.startsWith("image/") == true) encodeImage(uri) else null
        if (text.isBlank() && img == null) return
        shared = SharedItem(text, img, if (img != null) "image/jpeg" else null)
    }

    /** Downscale to <= 1600px JPEG so bills/receipts upload fast but stay legible. */
    private fun encodeImage(uri: Uri): String? = runCatching {
        val bmp = contentResolver.openInputStream(uri).use { BitmapFactory.decodeStream(it) } ?: return null
        val scale = minOf(1f, 1600f / maxOf(bmp.width, bmp.height))
        val sized = if (scale < 1f) Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt(), (bmp.height * scale).toInt(), true) else bmp
        val out = ByteArrayOutputStream()
        sized.compress(Bitmap.CompressFormat.JPEG, 82, out)
        Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }.getOrNull()
}

@androidx.compose.runtime.Composable
private fun ShareDialog(item: SharedItem, onDismiss: () -> Unit, onSubmit: (Boolean, String?) -> Unit) {
    var instruction by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = C.Surface,
        title = { Text("Shared with Unequal") },
        text = {
            Column {
                Text(if (item.imageB64 != null) "Image" + (if (item.text.isNotBlank()) " + text" else "") else item.text,
                    maxLines = 4, overflow = TextOverflow.Ellipsis, color = C.Muted, style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(10.dp))
                OutlinedTextField(instruction, { instruction = it }, placeholder = { Text("What should I do with it? (optional)") },
                    modifier = Modifier.fillMaxWidth(), colors = fieldColors())
            }
        },
        confirmButton = {
            Row {
                TextButton(onClick = { onSubmit(false, null) }) { Text("Just remember") }
                Spacer(Modifier.width(4.dp))
                Button(onClick = { onSubmit(true, instruction.ifBlank { null }) }) { Text("Act on it") }
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

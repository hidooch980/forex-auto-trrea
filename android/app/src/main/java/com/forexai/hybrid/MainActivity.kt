package com.molido.mgxmobile

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import javax.net.ssl.SSLHandshakeException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// EA dashboard palette: emerald on charcoal.
val MgxBg = Color(0xFF121417)
val MgxCard = Color(0xFF1A1D21)
val MgxAccent = Color(0xFF10B981)
val MgxMuted = Color(0xFF9AA4AF)
val MgxWarn = Color(0xFFF59E0B)
val MgxBad = Color(0xFFEF4444)

val Vazirmatn = FontFamily(Font(R.font.vazirmatn_regular, FontWeight.Normal), Font(R.font.vazirmatn_bold, FontWeight.Bold))

/** Keeps numbers, hosts and IDs left-to-right inside RTL text (Unicode LRI ... PDI). */
fun ltr(value: String): String = "\u2066" + value + "\u2069"

private sealed interface Screen {
    data object Home : Screen
    data object Scan : Screen
    data class Confirm(val info: PairingInfo) : Screen
    data object Status : Screen
}

class MainActivity : ComponentActivity() {
    private var pendingLink by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        pendingLink = intent?.dataString
        setContent { MgxMobileApp(pendingLink) { pendingLink = null } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        pendingLink = intent.dataString
    }
}

private fun mgxTypography(): Typography {
    val base = Typography()
    fun TextStyle.v() = copy(fontFamily = Vazirmatn)
    return Typography(
        displayLarge = base.displayLarge.v(), headlineMedium = base.headlineMedium.v(), headlineSmall = base.headlineSmall.v(),
        titleLarge = base.titleLarge.v(), titleMedium = base.titleMedium.v(), titleSmall = base.titleSmall.v(),
        bodyLarge = base.bodyLarge.v(), bodyMedium = base.bodyMedium.v(), bodySmall = base.bodySmall.v(),
        labelLarge = base.labelLarge.v(), labelMedium = base.labelMedium.v(), labelSmall = base.labelSmall.v(),
    )
}

@Composable
private fun MgxMobileApp(deepLink: String?, consumeLink: () -> Unit) {
    val activity = LocalContext.current as ComponentActivity
    val store = remember { SecureStore(activity) }
    var lang by remember { mutableStateOf(store.language) }
    var pairing by remember { mutableStateOf(store.load()) }
    var screen by remember { mutableStateOf<Screen>(if (pairing != null) Screen.Status else Screen.Home) }
    var message by remember { mutableStateOf<String?>(null) }
    var updateStatus by remember { mutableStateOf("") }
    val t = { key: String -> L10n.t(key, lang) }

    LaunchedEffect(Unit) {
        // Signed self-update stays as before; it is inactive until the update public key is published.
        if (BuildConfig.MGX_UPDATE_PUBLIC_KEY_PEM.isNotBlank()) {
            UpdateManager.checkAndInstall(activity) { msg -> activity.runOnUiThread { updateStatus = msg } }
        }
    }
    LaunchedEffect(deepLink) {
        val link = deepLink ?: return@LaunchedEffect
        consumeLink()
        message = null
        runCatching { PairingUri.parse(link, System.currentTimeMillis() / 1000) }
            .onSuccess { screen = Screen.Confirm(it) }
            .onFailure { message = t("error") + ": " + (it.message ?: "") }
    }

    MaterialTheme(colorScheme = darkColorScheme(primary = MgxAccent, background = MgxBg, surface = MgxCard,
        onPrimary = Color.Black, onBackground = Color.White, onSurface = Color.White), typography = mgxTypography()) {
        CompositionLocalProvider(LocalLayoutDirection provides if (lang == "en") LayoutDirection.Ltr else LayoutDirection.Rtl) {
            Surface(Modifier.fillMaxSize(), color = MgxBg) {
                Column(Modifier.fillMaxSize()) {
                    Header(t, onToggle = { lang = if (lang == "en") "fa" else "en"; store.language = lang })
                    message?.let { Text(it, color = MgxWarn, fontSize = 13.sp, modifier = Modifier.padding(horizontal = 18.dp, vertical = 4.dp)) }
                    Box(Modifier.weight(1f)) {
                        when (val s = screen) {
                            Screen.Home -> HomeScreen(t, updateStatus,
                                onScan = { message = null; screen = Screen.Scan },
                                onLink = { link ->
                                    runCatching { PairingUri.parse(link, System.currentTimeMillis() / 1000) }
                                        .onSuccess { message = null; screen = Screen.Confirm(it) }
                                        .onFailure { message = t("error") + ": " + (it.message ?: "") }
                                })
                            Screen.Scan -> ScanScreen(t, onCancel = { screen = Screen.Home }) { raw ->
                                runCatching { PairingUri.parse(raw, System.currentTimeMillis() / 1000) }
                                    .onSuccess { screen = Screen.Confirm(it) }
                                    .onFailure { message = t("error") + ": " + (it.message ?: ""); screen = Screen.Home }
                            }
                            is Screen.Confirm -> ConfirmScreen(t, s.info, store,
                                onCancel = { screen = Screen.Home },
                                onPaired = { p -> pairing = p; message = null; screen = Screen.Status },
                                onError = { m -> message = m; screen = Screen.Home })
                            Screen.Status -> pairing?.let { p ->
                                StatusScreen(t, p, onUnpaired = { reason ->
                                    store.clear(); pairing = null; message = reason; screen = Screen.Home
                                })
                            } ?: run { screen = Screen.Home }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Header(t: (String) -> String, onToggle: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("MGX", color = MgxAccent, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            Text(t("app_title"), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 21.sp)
            Text(t("read_only"), color = MgxMuted, fontSize = 11.sp)
        }
        OutlinedButton(onClick = onToggle) { Text(t("lang_toggle"), color = MgxAccent) }
    }
}

@Composable
fun MgxCardBox(title: String, content: @Composable () -> Unit) {
    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = MgxCard)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, color = MgxAccent, fontWeight = FontWeight.Bold, fontSize = 14.sp)
            content()
        }
    }
}

@Composable
private fun HomeScreen(t: (String) -> String, updateStatus: String, onScan: () -> Unit, onLink: (String) -> Unit) {
    var link by remember { mutableStateOf("") }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            MgxCardBox(t("not_paired")) {
                Text(t("pair_hint"), color = MgxMuted, fontSize = 13.sp)
                Button(onClick = onScan, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = MgxAccent)) {
                    Text(t("scan"), color = Color.Black, fontWeight = FontWeight.Bold)
                }
                OutlinedTextField(value = link, onValueChange = { link = it.take(1024) }, singleLine = true,
                    label = { Text(t("paste"), fontSize = 12.sp) }, modifier = Modifier.fillMaxWidth())
                OutlinedButton(onClick = { onLink(link) }, enabled = link.isNotBlank()) { Text(t("use_link")) }
            }
        }
        item {
            MgxCardBox("MGX Core") {
                Text("در انتظار MGX Core تا زمان جفت‌سازی با Control Center.", color = MgxMuted, fontSize = 12.sp)
                Text("این نسخه موبایل سفارش معاملاتی ارسال نمی‌کند.", color = MgxMuted, fontSize = 12.sp)
                Text("v${BuildConfig.VERSION_NAME} · contract ${BuildConfig.MGX_CONTRACT_VERSION}", color = MgxMuted, fontSize = 11.sp)
                if (updateStatus.isNotBlank()) Text(updateStatus, color = MgxMuted, fontSize = 11.sp)
            }
        }
    }
}

@Composable
private fun ScanScreen(t: (String) -> String, onCancel: () -> Unit, onResult: (String) -> Unit) {
    val context = LocalContext.current
    var granted by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted = it }
    LaunchedEffect(Unit) { if (!granted) launcher.launch(Manifest.permission.CAMERA) }
    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (granted) {
            Box(Modifier.fillMaxWidth().aspectRatio(1f).background(Color.Black, RoundedCornerShape(16.dp))) {
                QrScanner(Modifier.fillMaxSize(), onResult)
            }
        } else {
            Text(t("camera_needed"), color = MgxMuted)
            Button(onClick = { launcher.launch(Manifest.permission.CAMERA) }) { Text(t("grant")) }
        }
        OutlinedButton(onClick = onCancel) { Text(t("cancel")) }
    }
}

private fun friendlyError(t: (String) -> String, e: Throwable): String = when {
    e is MgxApiException && e.status == 401 -> t("token_revoked")
    e is SSLHandshakeException || (e.cause?.message ?: e.message ?: "").contains("pin_mismatch") -> t("pin_mismatch")
    e is MgxApiException -> t("error") + ": " + e.reason
    else -> t("unreachable")
}

@Composable
private fun ConfirmScreen(t: (String) -> String, info: PairingInfo, store: SecureStore, onCancel: () -> Unit,
                          onPaired: (Pairing) -> Unit, onError: (String) -> Unit) {
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        MgxCardBox(t("confirm_title")) {
            Text("${info.host}:${info.port}", color = Color.White, fontWeight = FontWeight.Bold)
            Text(info.controlCenterId, color = MgxMuted, fontSize = 12.sp)
            Text("TLS " + info.fingerprint.take(16) + "…", color = MgxMuted, fontSize = 12.sp)
            Text(t("confirm_body"), color = MgxMuted, fontSize = 13.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(enabled = !busy, colors = ButtonDefaults.buttonColors(containerColor = MgxAccent), onClick = {
                    busy = true
                    scope.launch {
                        val result = withContext(Dispatchers.IO) {
                            runCatching {
                                val api = MgxApi(info.host, info.port, info.fingerprint)
                                val res = api.redeem(info.code, Build.MODEL ?: "Android", store.devicePublicKeyB64())
                                Pairing(info.host, info.port, info.fingerprint, info.controlCenterId,
                                    res.getString("device_id"), res.getLong("expires_at"), res.getString("access_token"))
                                    .also { store.save(it) }
                            }
                        }
                        busy = false
                        result.onSuccess(onPaired).onFailure { onError(friendlyError(t, it)) }
                    }
                }) { Text(if (busy) t("pairing") else t("pair_now"), color = Color.Black) }
                OutlinedButton(onClick = onCancel, enabled = !busy) { Text(t("cancel")) }
            }
        }
    }
}

@Composable
private fun StatusScreen(t: (String) -> String, pairing: Pairing, onUnpaired: (String?) -> Unit) {
    var view by remember { mutableStateOf<StatusView?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var updatedAt by remember { mutableStateOf("—") }
    var askUnpair by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val api = remember(pairing) { MgxApi(pairing.host, pairing.port, pairing.fingerprint) }
    LaunchedEffect(pairing) {
        while (true) {
            val r = withContext(Dispatchers.IO) { runCatching { StatusParser.parse(api.status(pairing.token)) } }
            r.onSuccess {
                view = it; error = null
                updatedAt = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.US).format(java.util.Date())
            }.onFailure {
                if (it is MgxApiException && it.status == 401) { onUnpaired(t("token_revoked")); return@LaunchedEffect }
                error = friendlyError(t, it)
            }
            delay(5000)
        }
    }
    if (askUnpair) {
        AlertDialog(onDismissRequest = { askUnpair = false }, containerColor = MgxCard,
            title = { Text(t("unpair")) }, text = { Text(t("unpair_confirm")) },
            confirmButton = { TextButton(onClick = {
                askUnpair = false
                scope.launch {
                    // Server-side revoke is best effort; the local token and keys are wiped regardless.
                    withContext(Dispatchers.IO) { runCatching { api.unpair(pairing.token) } }
                    onUnpaired(null)
                }
            }) { Text(t("unpair"), color = MgxBad) } },
            dismissButton = { TextButton(onClick = { askUnpair = false }) { Text(t("cancel")) } })
    }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { StatusHeaderCard(t, pairing, view, updatedAt, error) }
        val v = view
        if (v != null) {
            item { RowsCard(t("overview"), v.overview, t) }
            item { RowsCard(t("locks"), v.locks, t) }
            item { RowsCard(t("risk"), v.risk, t) }
            item {
                MgxCardBox(t("positions")) {
                    if (v.positions.isEmpty()) Text(t("no_positions"), color = MgxMuted, fontSize = 13.sp)
                    v.positions.forEach { Text(it, color = Color.White, fontSize = 13.sp) }
                }
            }
            item { RowsCard(t("consensus"), v.consensus, t) }
            if (v.riskFiles.isNotEmpty()) item { RowsCard(t("risk_files"), v.riskFiles, t) }
            item {
                MgxCardBox(t("events")) {
                    if (v.events.isEmpty()) Text(t("no_events"), color = MgxMuted, fontSize = 13.sp)
                    v.events.forEach { e ->
                        Column {
                            Text(e.event, color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                            Text(e.time + "  " + e.details, color = MgxMuted, fontSize = 11.sp)
                        }
                    }
                }
            }
        }
        item {
            Text(t("provenance"), color = MgxMuted, fontSize = 11.sp)
            Spacer(Modifier.height(8.dp))
            OutlinedButton(onClick = { askUnpair = true }) { Text(t("unpair"), color = MgxBad) }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun StatusHeaderCard(t: (String) -> String, p: Pairing, v: StatusView?, updatedAt: String, error: String?) {
    MgxCardBox(t("status")) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            val color = when { error != null -> MgxBad; v?.terminalState == "FRESH" -> MgxAccent; else -> MgxWarn }
            Box(Modifier.size(10.dp).background(color, CircleShape))
            Text(t("ea_state") + ": " + t(v?.terminalState ?: NA), color = Color.White, fontWeight = FontWeight.Bold)
        }
        Text(ltr("${p.host}:${p.port} · ${p.deviceId}"), color = MgxMuted, fontSize = 12.sp)
        Text(t("last_update") + ": " + updatedAt + " · " + t("auto_refresh"), color = MgxMuted, fontSize = 12.sp)
        if (v != null) Text(t("age") + ": " + t(v.ageSeconds), color = MgxMuted, fontSize = 12.sp)
        Text(t("exec_locked"), color = MgxAccent, fontSize = 12.sp)
        error?.let { Text(it, color = MgxWarn, fontSize = 12.sp) }
    }
}

@Composable
private fun RowsCard(title: String, rows: List<StatusRow>, t: (String) -> String) {
    MgxCardBox(title) {
        rows.forEach { r ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(t(r.labelKey), color = MgxMuted, fontSize = 13.sp)
                val color = when (r.tone) { Tone.GOOD -> MgxAccent; Tone.WARN -> MgxWarn; Tone.BAD -> MgxBad; Tone.NEUTRAL -> Color.White }
                Text(if (L10n.has(r.value)) t(r.value) else ltr(r.value), color = color, fontSize = 13.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}

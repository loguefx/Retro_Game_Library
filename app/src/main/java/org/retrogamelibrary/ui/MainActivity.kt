package org.retrogamelibrary.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import org.retrogamelibrary.core.Emulator
import org.retrogamelibrary.core.Emulators
import org.retrogamelibrary.core.Game
import org.retrogamelibrary.core.SaveFolders
import org.retrogamelibrary.core.Systems
import org.retrogamelibrary.service.SaveService

private val Bg = Color(0xFF0D1117)
private val CardBg = Color(0xFF161B22)
private val Accent = Color(0xFF2F81F7)
private val Dim = Color(0xFF8B949E)
private val Gold = Color(0xFFFFD25A)

class MainActivity : ComponentActivity() {
    private val model: Model by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        SaveService.start(this)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Accent, background = Bg, surface = CardBg)) {
                Box(Modifier.fillMaxSize().background(Bg)) { Root(model) }
            }
        }
    }
}

@Composable
private fun Root(m: Model) {
    val owner = LocalLifecycleOwner.current
    androidx.compose.runtime.DisposableEffect(owner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) m.refreshDevice() }
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs) }
    }
    when (val s = m.screen) {
        Screen.Setup -> SetupScreen(m)
        Screen.Library -> LibraryScreen(m)
        is Screen.GamePage -> m.game(s.id)?.let { GameScreen(m, it) } ?: run { m.screen = Screen.Library }
    }
    m.askPlayerFor?.let { g ->
        AlertDialog(onDismissRequest = { m.askPlayerFor = null },
            title = { Text("Who's playing?") },
            text = {
                Column {
                    if (m.players.isEmpty()) Text("No players on the NAS yet: add them in Cachy Console.", color = Dim)
                    m.players.forEach { p -> TextButton(onClick = { m.play(g, p) }) { Text(p, fontSize = 20.sp) } }
                }
            },
            confirmButton = { TextButton(onClick = { m.askPlayerFor = null }) { Text("Cancel") } })
    }
    m.message?.let { text ->
        AlertDialog(onDismissRequest = { m.message = null }, text = { Text(text) },
            confirmButton = { TextButton(onClick = { m.message = null }) { Text("OK") } })
    }
    m.busy?.let { text ->
        Box(Modifier.fillMaxSize().background(Color(0xCC0D1117)), contentAlignment = Alignment.Center) {
            Text(text, fontSize = 22.sp, color = Color.White)
        }
    }
}

@Composable
private fun Heading(text: String) = Text(text, fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Color.White)

@Composable
private fun Step(title: String, done: Boolean, body: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp).background(CardBg, RoundedCornerShape(12.dp)).padding(16.dp)) {
        Text((if (done) "✓  " else "") + title, fontSize = 20.sp, fontWeight = FontWeight.SemiBold,
            color = if (done) Color(0xFF3FB950) else Color.White)
        Spacer(Modifier.height(8.dp))
        body()
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SetupScreen(m: Model) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val login = m.app.prefs.login
    var host by rememberSaveable { mutableStateOf(login?.host ?: "") }
    var user by rememberSaveable { mutableStateOf(login?.user ?: "") }
    var password by rememberSaveable { mutableStateOf("") }
    var games by rememberSaveable { mutableStateOf(login?.games?.joinToString("; ") ?: "") }
    var saves by rememberSaveable { mutableStateOf(login?.saves?.joinToString("; ") ?: "") }
    var folderFor by remember { mutableStateOf<Emulator?>(null) }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        val emu = folderFor
        if (uri != null && emu != null) m.setFolder(emu, uri)
    }
    LaunchedEffect(Unit) { if (login != null) m.loadPlayers() }
    BackHandler(enabled = login != null) { m.screen = Screen.Library }

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 32.dp, vertical = 24.dp)) {
        item {
            Heading("Set up this device")
            Text("Once per device. Your games and saves stay on your NAS, shared with Cachy Console and every other device.",
                color = Dim, fontSize = 16.sp)
            Spacer(Modifier.height(12.dp))
        }
        item {
            Step("1. Storage for games and saves", m.storageOk) {
                Text("Games and saves go in the Emulation folder, where every emulator can reach them.", color = Dim)
                if (!m.storageOk) Button(onClick = {
                    val i = if (Build.VERSION.SDK_INT >= 30) Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:${ctx.packageName}")) else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:${ctx.packageName}"))
                    ctx.startActivity(i)
                }) { Text("Allow access to files") }
            }
        }
        item {
            Step("2. Your NAS", login != null && m.nasResult?.first != false) {
                Text("The same shares Cachy Console uses. Folders are Share/folder; separate several with ;", color = Dim)
                OutlinedTextField(host, { host = it }, label = { Text("NAS name or address") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(user, { user = it }, label = { Text("User") }, singleLine = true, modifier = Modifier.weight(1f))
                    OutlinedTextField(password, { password = it }, label = { Text(if (login != null) "Password (kept)" else "Password") },
                        singleLine = true, visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.weight(1f))
                }
                OutlinedTextField(games, { games = it }, label = { Text("Games folder, e.g. Games/Game_Roms") }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
                OutlinedTextField(saves, { saves = it }, label = { Text("Saves folder (empty: the games folder's saves)") },
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Button(onClick = { m.connect(host, user, password.ifEmpty { login?.password ?: "" }, games, saves) }) {
                        Text("Connect and save")
                    }
                    Spacer(Modifier.width(12.dp))
                    m.nasResult?.let { (ok, text) -> Text((if (ok) "✓ " else "✗ ") + text, color = if (ok) Color(0xFF3FB950) else Color(0xFFF85149)) }
                }
            }
        }
        item {
            Step("3. Who plays on this device", m.app.prefs.player.isNotEmpty()) {
                Text("Their saves are used without asking. \"Ask each time\" for a shared device.", color = Dim)
                var open by remember { mutableStateOf(false) }
                var chosen by remember { mutableStateOf(m.app.prefs.player) }
                ExposedDropdownMenuBox(expanded = open, onExpandedChange = { open = it }) {
                    OutlinedTextField(chosen.ifEmpty { "Ask each time" }, {}, readOnly = true,
                        trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(open) },
                        modifier = Modifier.menuAnchor().fillMaxWidth())
                    ExposedDropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                        (listOf("") + m.players).forEach { p ->
                            DropdownMenuItem(text = { Text(p.ifEmpty { "Ask each time" }) }, onClick = {
                                chosen = p; m.app.prefs.player = p; open = false
                            })
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                var name by remember { mutableStateOf(m.app.prefs.deviceName) }
                OutlinedTextField(name, { name = it; m.app.prefs.deviceName = it }, singleLine = true,
                    label = { Text("This device's name in save history") }, modifier = Modifier.fillMaxWidth())
            }
        }
        item {
            Step("4. Emulators", Emulators.all.any { it.key in m.installed }) {
                Text("Each from its own official download. Android asks you to confirm every install.", color = Dim)
            }
        }
        items(Emulators.all) { emu -> EmulatorRow(m, emu) { folderFor = emu; pick.launch(null) } }
        item {
            Step("5. Saves go up as soon as you save", m.app.prefs.saveWatch) {
                var on by remember { mutableStateOf(m.app.prefs.saveWatch) }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("About 30 seconds after a game saves, the save goes to your NAS, however the game was started.",
                        color = Dim, modifier = Modifier.weight(1f))
                    Switch(on, { on = it; m.app.prefs.saveWatch = it; if (it) SaveService.start(ctx) })
                }
            }
            Spacer(Modifier.height(12.dp))
            Button(onClick = { m.scan(); m.screen = Screen.Library }, enabled = m.app.prefs.login != null,
                modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Go to the library", fontSize = 18.sp) }
            Spacer(Modifier.height(40.dp))
        }
    }
}

@Composable
private fun EmulatorRow(m: Model, emu: Emulator, pickFolder: () -> Unit) {
    val have = emu.key in m.installed
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp).background(CardBg, RoundedCornerShape(10.dp)).padding(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text((if (have) "✓ " else "") + emu.name, fontSize = 18.sp, color = Color.White, fontWeight = FontWeight.SemiBold)
                Text(emu.systems.mapNotNull { Systems.display[it] }.take(6).joinToString(", ") +
                    if (emu.systems.size > 6) "…" else "", color = Dim, fontSize = 14.sp)
            }
            if (!have) OutlinedButton(onClick = { m.install(emu) }) { Text("Install") }
            if (emu.saves is SaveFolders.UserFolder) {
                Spacer(Modifier.width(8.dp))
                OutlinedButton(onClick = pickFolder) { Text("Choose its folder") }
            }
        }
        m.progress[emu.key]?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth().padding(top = 6.dp)) }
        if (have) Text(emu.setupNote, color = Dim, fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp))
    }
}

@Composable
private fun LibraryScreen(m: Model) {
    LaunchedEffect(Unit) { if (m.games.isEmpty()) m.scan() }
    val shown = m.shown()
    val bySystem = shown.groupBy { it.system }.toSortedMap(compareBy { Systems.name(it) })
    Column(Modifier.fillMaxSize().padding(horizontal = 28.dp, vertical = 20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Heading("Game Library")
                Text("${m.games.size} games on your NAS  ·  ${m.here.size} on this device" +
                    (if (m.scanning) "  ·  looking for new games…" else ""), color = Dim)
            }
            OutlinedButton(onClick = { m.screen = Screen.Setup }) { Text("Setup") }
        }
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Pill("On this device", m.onlyHere) { m.onlyHere = true }
            Spacer(Modifier.width(8.dp))
            Pill("All games", !m.onlyHere) { m.onlyHere = false }
            Spacer(Modifier.width(16.dp))
            OutlinedTextField(m.query, { m.query = it }, singleLine = true, placeholder = { Text("Search") },
                modifier = Modifier.weight(1f))
        }
        Spacer(Modifier.height(8.dp))
        if (shown.isEmpty()) {
            Text(if (m.onlyHere && m.query.isEmpty()) "No games on this device yet: pick one in All games."
            else "No games match.", color = Dim, fontSize = 18.sp, modifier = Modifier.padding(top = 24.dp))
        }
        LazyVerticalGrid(GridCells.Adaptive(220.dp), Modifier.fillMaxSize(),
            horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            bySystem.forEach { (system, list) ->
                item(span = { GridItemSpan(maxLineSpan) }, key = "h-$system") {
                    Text("${Systems.name(system)}  ${list.size}", fontSize = 18.sp, color = Dim,
                        fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 10.dp))
                }
                items(list, key = { it.id }) { g -> GameCard(m, g) }
            }
        }
    }
}

@Composable
private fun Pill(text: String, on: Boolean, click: () -> Unit) {
    val src = remember { MutableInteractionSource() }
    val focused by src.collectIsFocusedAsState()
    Text(text, color = if (on) Color.White else Dim, fontSize = 17.sp,
        modifier = Modifier.background(if (on) Accent else CardBg, RoundedCornerShape(20.dp))
            .border(2.dp, if (focused) Color.White else Color.Transparent, RoundedCornerShape(20.dp))
            .clickable(interactionSource = src, indication = null, onClick = click)
            .padding(horizontal = 16.dp, vertical = 8.dp))
}

@Composable
private fun GameCard(m: Model, g: Game) {
    val src = remember { MutableInteractionSource() }
    val focused by src.collectIsFocusedAsState()
    val here = g.id in m.here
    Column(Modifier.height(110.dp).fillMaxWidth()
        .background(if (focused) Color(0xFF1F2937) else CardBg, RoundedCornerShape(12.dp))
        .border(3.dp, if (focused) Accent else Color.Transparent, RoundedCornerShape(12.dp))
        .clickable(interactionSource = src, indication = null) { m.openGame(g) }
        .padding(14.dp)) {
        Text(g.title, color = Color.White, fontSize = 17.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
            fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.weight(1f))
        Row {
            Text(Systems.name(g.system), color = Dim, fontSize = 13.sp, modifier = Modifier.weight(1f))
            if (here) Text("on this device", color = Gold, fontSize = 13.sp)
        }
        m.progress[g.id]?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth()) }
    }
}

private fun human(bytes: Long): String = when {
    bytes >= 1L shl 30 -> "%.1f GB".format(bytes / (1L shl 30).toDouble())
    bytes >= 1L shl 20 -> "%.0f MB".format(bytes / (1L shl 20).toDouble())
    else -> "${bytes / 1024} KB"
}

@Composable
private fun GameScreen(m: Model, g: Game) {
    BackHandler { m.screen = Screen.Library }
    val here = g.id in m.here
    val emu = m.emulatorFor(g)
    Column(Modifier.fillMaxSize().padding(40.dp)) {
        Heading(g.title)
        Text("${Systems.name(g.system)}  ·  ${human(g.size)}" + (emu?.let { "  ·  plays in ${it.name}" } ?: ""), color = Dim, fontSize = 17.sp)
        Spacer(Modifier.height(10.dp))
        val player = m.app.prefs.player
        Text(when (val s = m.nasSave) {
            null -> if (player.isEmpty()) "You'll be asked whose save to play." else "No save on the NAS for $player yet."
            else -> "$player's save on the NAS: from ${s.from}, version ${s.version}" +
                (if (s.conflicts > 0) "  ·  ${s.conflicts} other kept to choose from in Cachy Console" else "")
        }, color = if (m.nasSave?.conflicts ?: 0 > 0) Gold else Dim)
        Spacer(Modifier.height(24.dp))
        val progress = m.progress[g.id]
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            when {
                progress != null -> Column(Modifier.width(360.dp)) {
                    Text("Downloading… ${(progress * 100).toInt()}%", color = Color.White)
                    LinearProgressIndicator(progress = { progress }, modifier = Modifier.fillMaxWidth())
                }
                here -> {
                    val f = remember { androidx.compose.ui.focus.FocusRequester() }
                    Button(onClick = { m.play(g) }, modifier = Modifier.height(56.dp).focusRequester(f),
                        colors = ButtonDefaults.buttonColors(containerColor = Accent)) { Text("Play", fontSize = 20.sp) }
                    LaunchedEffect(Unit) { runCatching { f.requestFocus() } }
                    OutlinedButton(onClick = { m.remove(g) }, modifier = Modifier.height(56.dp)) { Text("Remove from this device") }
                }
                else -> Button(onClick = { m.download(g) }, modifier = Modifier.height(56.dp)) {
                    Text("Download (${human(g.size)})", fontSize = 18.sp)
                }
            }
            OutlinedButton(onClick = { m.screen = Screen.Library }, modifier = Modifier.height(56.dp)) { Text("Back") }
        }
        if (emu == null) Text("Install an emulator for ${Systems.name(g.system)} in Setup to play it here.",
            color = Gold, modifier = Modifier.padding(top = 16.dp))
    }
}

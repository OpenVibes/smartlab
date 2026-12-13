package com.openvibes.smartlab.ui

import android.os.Build
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.NotificationsActive
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.openvibes.smartlab.Api
import com.openvibes.smartlab.ApiException
import com.openvibes.smartlab.AppModel
import com.openvibes.smartlab.AuthState
import com.openvibes.smartlab.R
import com.openvibes.smartlab.serverUrl
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun SignInScreen(
    model: AppModel,
    askNotificationsStep: Boolean,
    requestNotifications: (onDone: () -> Unit) -> Unit,
) {
    if (askNotificationsStep) {
        NotificationPermissionStep(
            onAllow = { requestNotifications { model.finishNotificationsStep() } },
            onSkip = { model.finishNotificationsStep() },
        )
        return
    }

    val scope = rememberCoroutineScope()
    var server by remember { mutableStateOf(model.store.server) }
    var email by remember { mutableStateOf(model.store.email) }
    var password by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    var authState by remember { mutableStateOf<AuthState?>(null) }
    var createMode by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    // Quietly check /auth/state when the typed server looks valid so "Create the owner account" shows up automatically.
    LaunchedEffect(server) {
        authState = null
        val url = serverUrl(server) ?: return@LaunchedEffect
        delay(450)
        try {
            val state = Api(url, null).authState()
            authState = state
            if (state.needsOwner) createMode = true
        } catch (_: Exception) {
        }
    }

    fun submit() {
        if (busy) return
        val url = serverUrl(server)
        if (url == null) {
            error = "Enter a server address like http://100.64.0.1:8900"
            return
        }
        val cleanEmail = email.trim()
        if (cleanEmail.isEmpty() || '@' !in cleanEmail) {
            error = "Enter your email address"
            return
        }
        if (password.isEmpty()) {
            error = "Enter your password"
            return
        }
        if (createMode && password.length < 10) {
            error = "Passwords must be at least 10 characters"
            return
        }
        busy = true
        error = null
        scope.launch {
            try {
                val api = Api(url, null)
                val state = authState ?: try { api.authState().also { authState = it } } catch (_: Exception) { null }
                if (!createMode && state?.needsOwner == true) {
                    createMode = true
                    busy = false
                    error = "This server has no owner yet. Enter your name to create the owner account."
                    return@launch
                }
                val (token, user) = if (createMode) {
                    api.register(cleanEmail, password, name.trim().ifEmpty { cleanEmail.substringBefore('@') })
                } else {
                    api.login(cleanEmail, password, Api.device(Build.MODEL))
                }
                model.completeSignIn(url, token, user)
            } catch (e: ApiException) {
                error = e.message ?: "Sign in failed"
            } finally {
                busy = false
            }
        }
    }

    Column(
        Modifier
            .fillMaxSize()
            .background(C.bg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp, vertical = 28.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier
                    .size(44.dp)
                    .clip(CardRadius)
                    .background(C.accent),
                contentAlignment = Alignment.Center,
            ) {
                Image(
                    painter = painterResource(R.drawable.ic_launcher_foreground),
                    contentDescription = "Smart Lab",
                    modifier = Modifier.size(56.dp),
                )
            }
            Spacer(Modifier.width(12.dp))
            Column {
                Text("Smart Lab", color = C.text, fontSize = 22.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.4).sp)
                Text("Notebooks that run anywhere.", color = C.muted, fontSize = 13.sp)
            }
        }

        Spacer(Modifier.height(28.dp))

        Text(
            if (createMode) "Create the owner account" else "Sign in to your lab",
            color = C.text,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.height(14.dp))

        OutlinedTextField(
            value = server,
            onValueChange = { server = it; error = null },
            label = { Text("Server address") },
            placeholder = { Text("http://100.64.0.1:8900", color = C.faint, fontFamily = Mono, fontSize = 13.5.sp) },
            singleLine = true,
            colors = fieldColors(),
            shape = CardRadius,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth(),
        )

        Spacer(Modifier.height(12.dp))

        if (createMode) {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Your name") },
                singleLine = true,
                colors = fieldColors(),
                shape = CardRadius,
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(12.dp))
        }

        OutlinedTextField(
            value = email,
            onValueChange = { email = it; error = null },
            label = { Text("Email") },
            singleLine = true,
            colors = fieldColors(),
            shape = CardRadius,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
            modifier = Modifier.fillMaxWidth(),
        )

        Spacer(Modifier.height(12.dp))

        OutlinedTextField(
            value = password,
            onValueChange = { password = it; error = null },
            label = { Text("Password") },
            singleLine = true,
            colors = fieldColors(),
            shape = CardRadius,
            visualTransformation = if (showPassword) VisualTransformation.None else PasswordVisualTransformation(),
            trailingIcon = {
                IconButton(onClick = { showPassword = !showPassword }) {
                    Icon(
                        if (showPassword) Icons.Outlined.VisibilityOff else Icons.Outlined.Visibility,
                        contentDescription = if (showPassword) "Hide password" else "Show password",
                        tint = C.muted,
                    )
                }
            },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { submit() }),
            modifier = Modifier.fillMaxWidth(),
        )

        if (error != null) {
            Spacer(Modifier.height(12.dp))
            Box(
                Modifier
                    .fillMaxWidth()
                    .clip(CardRadius)
                    .background(C.failedSoft)
                    .border(1.dp, C.failed.copy(alpha = 0.4f), CardRadius)
                    .padding(horizontal = 12.dp, vertical = 10.dp)
            ) {
                Text(error!!, color = C.text, fontSize = 13.sp)
            }
        }

        Spacer(Modifier.height(18.dp))

        Button(
            onClick = { submit() },
            enabled = !busy,
            shape = CardRadius,
            colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) {
            if (busy) {
                CircularProgressIndicator(color = C.accentInk, strokeWidth = 2.dp, modifier = Modifier.size(18.dp))
            } else {
                Text(
                    if (createMode) "Create owner account" else "Sign in",
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp,
                )
            }
        }

        if (authState?.registrationOpen == true && authState?.needsOwner == false) {
            Spacer(Modifier.height(8.dp))
            TextButton(onClick = { createMode = !createMode }, modifier = Modifier.align(Alignment.CenterHorizontally)) {
                Text(
                    if (createMode) "Already have an account? Sign in" else "Create an account",
                    color = C.muted,
                    fontSize = 13.sp,
                )
            }
        }
    }
}

@Composable
private fun NotificationPermissionStep(
    onAllow: () -> Unit,
    onSkip: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .background(C.bg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 24.dp, vertical = 32.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Box(
            Modifier
                .size(48.dp)
                .clip(CardRadius)
                .background(C.accentSoft)
                .border(1.dp, C.accent.copy(alpha = 0.4f), CardRadius),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Outlined.NotificationsActive, contentDescription = null, tint = C.accent, modifier = Modifier.size(24.dp))
        }
        Spacer(Modifier.height(18.dp))
        Text("Know when runs finish or fail", color = C.text, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        Spacer(Modifier.height(10.dp))
        Text(
            "Smart Lab can notify you with metrics when a training run finishes, or alert you right away if a run crashes so you can re-run it from the notification.",
            color = C.muted,
            fontSize = 14.5.sp,
            lineHeight = 21.sp,
        )
        Spacer(Modifier.height(24.dp))
        Button(
            onClick = onAllow,
            shape = CardRadius,
            colors = ButtonDefaults.buttonColors(containerColor = C.accent, contentColor = C.accentInk),
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) {
            Text("Allow notifications", fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
        }
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = onSkip, modifier = Modifier.fillMaxWidth()) {
            Text("Not now", color = C.muted, fontSize = 14.sp)
        }
    }
}

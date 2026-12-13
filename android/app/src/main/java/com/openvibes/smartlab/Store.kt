package com.openvibes.smartlab

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Stores the server address, Android Keystore-encrypted bearer token, user info,
 * run status tracker for notifications, and notification / live settings.
 */
class Store(context: Context) {
    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences("smartlab", Context.MODE_PRIVATE)

    var server: String
        get() = prefs.getString("server", "") ?: ""
        set(v) = prefs.edit().putString("server", v).apply()

    var token: String?
        get() = prefs.getString("token", null)?.let { decrypt(it) }
        set(v) = prefs.edit().apply { if (v == null) remove("token") else putString("token", encrypt(v)) }.apply()

    var email: String
        get() = prefs.getString("email", "") ?: ""
        set(v) = prefs.edit().putString("email", v).apply()

    var name: String
        get() = prefs.getString("name", "") ?: ""
        set(v) = prefs.edit().putString("name", v).apply()

    var role: String
        get() = prefs.getString("role", "") ?: ""
        set(v) = prefs.edit().putString("role", v).apply()

    val signedIn get() = server.isNotEmpty() && token != null

    fun api(): Api? {
        val t = token ?: return null
        if (server.isEmpty()) return null
        return Api(server, t)
    }

    // ---------------------------------------------------------------- run status tracker

    fun <T> tracker(block: (RunStatusTracker) -> T): T = synchronized(LOCK) {
        val t = RunStatusTracker.fromJson(prefs.getString("run_tracker", null))
        val out = block(t)
        prefs.edit().putString("run_tracker", t.toJson()).commit()
        out
    }

    fun resetTracker() = synchronized(LOCK) { prefs.edit().remove("run_tracker").commit() }

    // ---------------------------------------------------------------- app settings

    var live: Boolean
        get() = prefs.getBoolean("live", false)
        set(v) = prefs.edit().putBoolean("live", v).apply()

    var notifyFinished: Boolean
        get() = prefs.getBoolean("notify.finished", true)
        set(v) = prefs.edit().putBoolean("notify.finished", v).apply()

    var notifyFailed: Boolean
        get() = prefs.getBoolean("notify.failed", true)
        set(v) = prefs.edit().putBoolean("notify.failed", v).apply()

    fun notifyPrefs(): NotifyPrefs = NotifyPrefs(onFinished = notifyFinished, onFailed = notifyFailed)

    var askedNotifications: Boolean
        get() = prefs.getBoolean("asked.notifications", false)
        set(v) = prefs.edit().putBoolean("asked.notifications", v).apply()

    fun signOut() {
        prefs.edit()
            .remove("token")
            .remove("run_tracker")
            .remove("live")
            .remove("name")
            .remove("role")
            .apply()
    }

    // ---------------------------------------------------------------- Keystore

    private fun secretKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gen.generateKey()
    }

    private fun encrypt(plain: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, secretKey())
        return Base64.encodeToString(c.iv + c.doFinal(plain.toByteArray()), Base64.NO_WRAP)
    }

    private fun decrypt(stored: String): String? = try {
        val raw = Base64.decode(stored, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, raw, 0, 12))
        String(c.doFinal(raw, 12, raw.size - 12))
    } catch (_: Exception) {
        null
    }

    companion object {
        private const val ALIAS = "smartlab-token"
        private val LOCK = Any()
        /** The run currently open on screen while app is foregrounded: skip redundant notification. */
        @Volatile var openRunId: Long = 0
    }
}

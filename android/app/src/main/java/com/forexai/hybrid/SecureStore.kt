package com.molido.mgxmobile

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.spec.ECGenParameterSpec
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

data class Pairing(
    val host: String,
    val port: Int,
    val fingerprint: String,
    val controlCenterId: String,
    val deviceId: String,
    val expiresAt: Long,
    val token: String,
)

/**
 * Token storage: the bearer token is encrypted with a non-exportable AES-GCM
 * key in Android Keystore before it is written to private SharedPreferences.
 * The device identity is a non-exportable P-256 key whose public part is sent
 * to the Control Center at pairing (design §5 step 3).
 */
class SecureStore(context: Context) {
    private val prefs = context.getSharedPreferences("mgx_pairing", Context.MODE_PRIVATE)
    private val ks: KeyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }

    private fun aesKey(): SecretKey {
        (ks.getKey(AES_ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        gen.init(KeyGenParameterSpec.Builder(AES_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).build())
        return gen.generateKey()
    }

    /** Base64 DER SubjectPublicKeyInfo of the device key (created on first use). */
    fun devicePublicKeyB64(): String {
        if (!ks.containsAlias(EC_ALIAS)) {
            val gen = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, KEYSTORE)
            gen.initialize(KeyGenParameterSpec.Builder(EC_ALIAS, KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256).build())
            gen.generateKeyPair()
        }
        val der = ks.getCertificate(EC_ALIAS).publicKey.encoded
        return Base64.encodeToString(der, Base64.NO_WRAP)
    }

    fun save(p: Pairing) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, aesKey())
        val ct = cipher.doFinal(p.token.toByteArray(Charsets.UTF_8))
        prefs.edit()
            .putString("host", p.host).putInt("port", p.port).putString("fp", p.fingerprint)
            .putString("dev", p.controlCenterId).putString("device_id", p.deviceId).putLong("exp", p.expiresAt)
            .putString("tok_iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .putString("tok_ct", Base64.encodeToString(ct, Base64.NO_WRAP))
            .apply()
    }

    fun load(): Pairing? {
        val host = prefs.getString("host", null) ?: return null
        return try {
            val iv = Base64.decode(prefs.getString("tok_iv", "") ?: "", Base64.NO_WRAP)
            val ct = Base64.decode(prefs.getString("tok_ct", "") ?: "", Base64.NO_WRAP)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, aesKey(), GCMParameterSpec(128, iv))
            Pairing(host, prefs.getInt("port", 0), prefs.getString("fp", "") ?: "",
                prefs.getString("dev", "") ?: "", prefs.getString("device_id", "") ?: "",
                prefs.getLong("exp", 0), String(cipher.doFinal(ct), Charsets.UTF_8))
        } catch (e: Exception) {
            clear(); null
        }
    }

    /** Local unpair: wipes the token and both Keystore keys. */
    fun clear() {
        prefs.edit().clear().apply()
        runCatching { ks.deleteEntry(AES_ALIAS) }
        runCatching { ks.deleteEntry(EC_ALIAS) }
    }

    var language: String
        get() = prefs.getString("lang_ui", null) ?: langPrefs().getString("lang", "fa") ?: "fa"
        set(v) { langPrefs().edit().putString("lang", v).apply() }

    private val appContext = context.applicationContext
    private fun langPrefs() = appContext.getSharedPreferences("mgx_ui", Context.MODE_PRIVATE)

    companion object {
        private const val KEYSTORE = "AndroidKeyStore"
        private const val AES_ALIAS = "mgx_token_aes"
        private const val EC_ALIAS = "mgx_device_ec"
    }
}

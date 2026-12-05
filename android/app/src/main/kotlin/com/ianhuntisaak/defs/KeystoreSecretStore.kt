package com.ianhuntisaak.defs

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import com.ianhuntisaak.defs.core.settings.SecretField
import com.ianhuntisaak.defs.core.settings.SecretStore
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Secrets encrypted with an AES-256-GCM key that never leaves the Android Keystore (no user
 * authentication, so the server can read them in the background). Each secret's IV and ciphertext
 * live in private SharedPreferences; nothing is ever stored in plain text.
 *
 * A secret that no longer decrypts (the key was lost, e.g. after a restore to a new phone) reads
 * as unset, and only the field name is logged; the user enters it again.
 */
class KeystoreSecretStore(context: Context) : SecretStore {
    private val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    override fun read(field: SecretField): String? {
        val stored = prefs.getString(field.key, null) ?: return null
        return try {
            val parts = stored.split(SEPARATOR, limit = 2)
            if (parts.size != 2) {
                Log.w(DefsApp.TAG, "Secret ${field.key} is malformed; it reads as unset")
                return null
            }
            val (iv, ciphertext) = parts.map { Base64.decode(it, Base64.NO_WRAP) }
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, iv))
            cipher.doFinal(ciphertext).decodeToString()
        } catch (_: GeneralSecurityException) {
            Log.w(DefsApp.TAG, "Secret ${field.key} could not be decrypted; it reads as unset")
            null
        } catch (_: IllegalArgumentException) {
            Log.w(DefsApp.TAG, "Secret ${field.key} is malformed; it reads as unset")
            null
        }
    }

    override fun write(field: SecretField, value: String?) {
        val editor = prefs.edit()
        if (value == null) {
            editor.remove(field.key)
        } else {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, key())
            val ciphertext = cipher.doFinal(value.encodeToByteArray())
            editor.putString(field.key, encode(cipher.iv) + SEPARATOR + encode(ciphertext))
        }
        // Synchronous: a save answers only once the secret is on disk.
        check(editor.commit()) { "Could not store secret ${field.key}" }
    }

    @Synchronized
    private fun key(): SecretKey {
        val keyStore = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val spec = KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(KEY_BITS)
            .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE).apply { init(spec) }.generateKey()
    }

    private fun encode(bytes: ByteArray) = Base64.encodeToString(bytes, Base64.NO_WRAP)

    private companion object {
        const val PREFS = "anki-defs-secrets"
        const val KEYSTORE = "AndroidKeyStore"
        const val KEY_ALIAS = "anki-defs-secrets"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val KEY_BITS = 256
        const val TAG_BITS = 128
        const val SEPARATOR = ":"
    }
}

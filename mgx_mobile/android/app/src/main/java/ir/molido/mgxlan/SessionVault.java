package ir.molido.mgxlan;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

final class SessionVault {
    private static final String PROVIDER = "AndroidKeyStore";
    private static final String ALIAS = "mgx-lan-session-v1";
    private static final String ENTRY = "sealed";
    private final SharedPreferences prefs;

    static final class Session {
        final PairCode.Endpoint endpoint;
        final String bearer, device;
        final long expires;

        Session(PairCode.Endpoint endpoint, String bearer, String device, long expires) {
            if (!PairCode.TOKEN.matcher(bearer).matches() || !PairCode.DEVICE.matcher(device).matches()
                    || expires <= System.currentTimeMillis() / 1000L || expires > 4_102_444_800L) {
                throw new IllegalArgumentException("Invalid device grant.");
            }
            this.endpoint = endpoint;
            this.bearer = bearer;
            this.device = device;
            this.expires = expires;
        }
    }

    SessionVault(Context context) {
        prefs = context.getSharedPreferences("mgx_lan", Context.MODE_PRIVATE);
    }

    private KeyStore keyStore() throws Exception {
        KeyStore ks = KeyStore.getInstance(PROVIDER);
        ks.load(null);
        return ks;
    }

    private SecretKey key(boolean create) throws Exception {
        KeyStore ks = keyStore();
        if (ks.containsAlias(ALIAS)) return (SecretKey) ks.getKey(ALIAS, null);
        if (!create) throw new IllegalStateException("Missing session key.");
        KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER);
        kg.init(new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
        return kg.generateKey();
    }

    void save(Session session) throws Exception {
        JSONObject data = new JSONObject().put("endpoint", session.endpoint.origin)
                .put("pin", session.endpoint.pin).put("bearer", session.bearer)
                .put("device", session.device).put("expires", session.expires);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key(true));
        byte[] encrypted = cipher.doFinal(data.toString().getBytes(StandardCharsets.UTF_8));
        String value = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP) + "."
                + Base64.encodeToString(encrypted, Base64.NO_WRAP);
        if (!prefs.edit().putString(ENTRY, value).commit()) throw new IllegalStateException("No private storage.");
    }

    Session load() throws Exception {
        String value = prefs.getString(ENTRY, null);
        if (value == null) return null;
        if (value.length() > 1024) throw new IllegalStateException("Invalid local session.");
        String[] parts = value.split("\\.", -1);
        if (parts.length != 2) throw new IllegalStateException("Invalid local session.");
        byte[] nonce = Base64.decode(parts[0], Base64.NO_WRAP);
        if (nonce.length != 12) throw new IllegalStateException("Invalid local session.");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(false), new GCMParameterSpec(128, nonce));
        JSONObject data = new JSONObject(new String(
                cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)), StandardCharsets.UTF_8));
        return new Session(new PairCode.Endpoint(data.getString("endpoint"), data.getString("pin")),
                data.getString("bearer"), data.getString("device"), data.getLong("expires"));
    }

    void clear() throws Exception {
        KeyStore ks = keyStore();
        if (ks.containsAlias(ALIAS)) ks.deleteEntry(ALIAS);
        if (!prefs.edit().remove(ENTRY).commit()) throw new IllegalStateException("No private storage.");
    }
}

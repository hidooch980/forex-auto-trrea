package ir.molido.mgxlan;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

final class LanClient {
    static final int MAX_BYTES = 65536;
    enum Action {
        PAIR("POST", "/mobile/v1/pair", 201),
        REPORT("GET", "/mobile/v1/account", 200),
        DEMO_QUEUE("POST", "/mobile/v1/demo-update", 202);
        final String method, path;
        final int expected;

        Action(String method, String path, int expected) {
            this.method = method;
            this.path = path;
            this.expected = expected;
        }
    }

    static final class Denied extends IOException {
        final int code;
        Denied(int code) {
            super("MGX desktop rejected the request.");
            this.code = code;
        }
    }

    static final class LeafTrust implements X509TrustManager {
        private final byte[] pin;
        LeafTrust(PairCode.Endpoint endpoint) {
            this.pin = endpoint.pinBytes();
        }

        @Override public void checkClientTrusted(X509Certificate[] chain, String authType)
                throws CertificateException {
            throw new CertificateException("Client certificate authentication not used.");
        }

        @Override public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }

        @Override public void checkServerTrusted(X509Certificate[] chain, String authType)
                throws CertificateException {
            if (chain == null || chain.length == 0) throw new CertificateException("No desktop certificate.");
            X509Certificate leaf = chain[0];
            leaf.checkValidity();
            try {
                byte[] digest = MessageDigest.getInstance("SHA-256").digest(leaf.getEncoded());
                if (MessageDigest.isEqual(pin, digest)) return;
            } catch (java.security.GeneralSecurityException ex) {
                throw new CertificateException("Desktop certificate could not be verified.", ex);
            }
            throw new CertificateException("Desktop certificate does not match pairing code.");
        }
    }

    static String request(PairCode.Endpoint desktop, Action action, String secret) throws Exception {
        if (secret == null || !PairCode.TOKEN.matcher(secret).matches()) {
            throw new IllegalArgumentException("Invalid authorization.");
        }
        SSLContext ssl = SSLContext.getInstance("TLS");
        ssl.init(null, new TrustManager[]{new LeafTrust(desktop)}, null);
        URL url = new URL(desktop.origin + action.path);
        HttpsURLConnection conn = (HttpsURLConnection) url.openConnection(Proxy.NO_PROXY);
        try {
            conn.setSSLSocketFactory(ssl.getSocketFactory());
            // The exact SHA-256 leaf is the trust root, confined to this validated private IP.
            conn.setHostnameVerifier((host, session) -> desktop.host.equals(host)
                    && ("TLSv1.2".equals(session.getProtocol()) || "TLSv1.3".equals(session.getProtocol())));
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(6000);
            conn.setUseCaches(false);
            conn.setRequestMethod(action.method);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Accept-Encoding", "identity");
            conn.setRequestProperty("Connection", "close");
            if (action == Action.PAIR) {
                byte[] body = ("{\"invite\":\"" + secret + "\"}").getBytes(StandardCharsets.US_ASCII);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(body.length);
                // The TLS trust manager runs before any HTTP headers or body leave the device.
                try (OutputStream out = conn.getOutputStream()) {
                    out.write(body);
                }
            } else {
                conn.setRequestProperty("Authorization", "Bearer " + secret);
                if (action == Action.DEMO_QUEUE) {
                    conn.setDoOutput(true);
                    conn.setFixedLengthStreamingMode(0);
                    conn.getOutputStream().close();
                }
            }
            int code = conn.getResponseCode();
            if (code != action.expected) throw new Denied(code);
            String lengthHeader = conn.getHeaderField("Content-Length");
            if (!"application/json".equals(conn.getContentType()) || conn.getContentEncoding() != null
                    || lengthHeader == null || !lengthHeader.matches("[0-9]{1,5}")) {
                throw new IOException("Unexpected desktop response.");
            }
            int length = Integer.parseInt(lengthHeader);
            if (length < 1 || length > MAX_BYTES) throw new IOException("Unexpected response size.");
            try (InputStream input = conn.getInputStream();
                 ByteArrayOutputStream buffer = new ByteArrayOutputStream()) {
                byte[] chunk = new byte[4096];
                int n;
                while ((n = input.read(chunk, 0, Math.min(chunk.length, length + 1 - buffer.size()))) > 0) {
                    if (buffer.size() + n > length) throw new IOException("Response exceeded size limit.");
                    buffer.write(chunk, 0, n);
                }
                if (buffer.size() != length) throw new IOException("Incomplete desktop response.");
                return buffer.toString("UTF-8");
            }
        } finally {
            conn.disconnect();
        }
    }

    private LanClient() {}
}

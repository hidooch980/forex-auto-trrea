package ir.molido.mgxlan;

import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;

public final class ProtocolSmoke {
    private static final String INVITE = "Ab_-012345678901234567890123456789012345678";
    private static final String SAMPLE_PIN = "ab".repeat(32);
    private static final String ORIGIN = "https://192.168.10.2:9443";

    private static String link(String endpointCode) {
        return "mgx-pair://v1?endpoint=" + endpointCode + "&pin=" + SAMPLE_PIN
                + "&invite=" + INVITE + "&exp=1800000120";
    }

    private static void illegal(Runnable action) {
        try {
            action.run();
            throw new AssertionError("Malformed input was accepted.");
        } catch (IllegalArgumentException correct) { /* expected */ }
    }

    private static String hex(byte[] data) {
        StringBuilder out = new StringBuilder();
        for (byte b : data) out.append(String.format("%02x", b & 255));
        return out.toString();
    }

    public static void main(String[] args) throws Exception {
        String code = link("https%3A%2F%2F192.168.10.2%3A9443");
        PairCode parsed = PairCode.parse(code, 1_800_000_000L);
        if (!ORIGIN.equals(parsed.endpoint.origin) || !INVITE.equals(parsed.invite)
                || parsed.expiration != 1_800_000_120L) throw new AssertionError("Code roundtrip mismatch.");
        illegal(() -> PairCode.parse(code + "&pin=" + SAMPLE_PIN, 1_800_000_000L));
        illegal(() -> PairCode.parse(code + "#other", 1_800_000_000L));
        illegal(() -> PairCode.parse(code, 1_800_000_120L));
        illegal(() -> PairCode.parse(code.replace(INVITE, "short"), 1_800_000_000L));
        illegal(() -> PairCode.parse(code.replace(SAMPLE_PIN, "zz".repeat(32)), 1_800_000_000L));
        for (String endpoint : new String[]{"http://192.168.10.2:9443", "https://192.168.10.2:0443",
                "https://192.168.10.2:9443/", "https://192.168.10.2:9443@10.0.0.1:9443",
                "https://127.0.0.1:9443", "https://172.32.0.1:9443", "https://example.com:9443",
                "https://192.168.10.256:9443", "https://192.168.010.2:9443", "https://[::1]:9443"})
            illegal(() -> new PairCode.Endpoint(endpoint, SAMPLE_PIN));

        X509Certificate cert;
        try (InputStream input = Files.newInputStream(Paths.get(args[0]))) {
            cert = (X509Certificate) CertificateFactory.getInstance("X.509").generateCertificate(input);
        }
        byte[] pin = MessageDigest.getInstance("SHA-256").digest(cert.getEncoded());
        X509Certificate[] chain = {cert};
        new LanClient.LeafTrust(new PairCode.Endpoint(ORIGIN, hex(pin))).checkServerTrusted(chain, "RSA");
        try {
            new LanClient.LeafTrust(new PairCode.Endpoint(ORIGIN, SAMPLE_PIN)).checkServerTrusted(chain, "RSA");
            throw new AssertionError("Wrong leaf certificate pin accepted.");
        } catch (CertificateException correct) { /* expected */ }
        System.out.println("MGX Android protocol parser and exact certificate pin checks passed.");
    }
}

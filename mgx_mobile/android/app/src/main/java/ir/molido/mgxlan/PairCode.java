package ir.molido.mgxlan;

import java.net.URI;
import java.net.URLDecoder;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Pattern;

final class PairCode {
    static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{43}");
    static final Pattern DEVICE = Pattern.compile("[a-f0-9]{32}");
    static final Pattern PIN = Pattern.compile("[a-f0-9]{64}");
    private static final Pattern IPV4 = Pattern.compile("[0-9]{1,3}(\\.[0-9]{1,3}){3}");
    final Endpoint endpoint;
    final String invite;
    final long expiration;

    static final class Endpoint {
        final String origin;
        final String host;
        final String pin;

        Endpoint(String origin, String pin) {
            require(origin != null && origin.length() <= 85 && pin != null && PIN.matcher(pin).matches());
            URI uri = URI.create(origin);
            String host = uri.getHost();
            require(host != null && IPV4.matcher(host).matches());
            int port = uri.getPort();
            require(port >= 1 && port <= 65535 && origin.equals("https://" + host + ":" + port));
            String[] parts = host.split("\\.");
            int[] octets = new int[4];
            for (int i = 0; i < 4; i++) {
                octets[i] = Integer.parseInt(parts[i]);
                require(octets[i] <= 255 && parts[i].equals(Integer.toString(octets[i])));
            }
            int a = octets[0], b = octets[1];
            require(a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168));
            this.origin = origin;
            this.host = host;
            this.pin = pin;
        }

        byte[] pinBytes() {
            byte[] out = new byte[32];
            for (int i = 0; i < out.length; i++) {
                out[i] = (byte) Integer.parseInt(pin.substring(i * 2, i * 2 + 2), 16);
            }
            return out;
        }
    }

    private PairCode(Endpoint endpoint, String invite, long expiration) {
        this.endpoint = endpoint;
        this.invite = invite;
        this.expiration = expiration;
    }

    static PairCode parse(String text, long epochNow) {
        require(text != null && text.length() <= 480 && text.startsWith("mgx-pair://v1?"));
        URI uri = URI.create(text);
        require(uri.getRawFragment() == null && uri.getRawQuery() != null);
        Map<String, String> parameters = new HashMap<>();
        for (String part : uri.getRawQuery().split("&", -1)) {
            int divider = part.indexOf('=');
            require(divider > 0);
            String key = part.substring(0, divider);
            require(key.equals("endpoint") || key.equals("pin") || key.equals("invite") || key.equals("exp"));
            require(!parameters.containsKey(key));
            try {
                parameters.put(key, URLDecoder.decode(part.substring(divider + 1), "UTF-8"));
            } catch (java.io.UnsupportedEncodingException impossible) {
                throw new AssertionError(impossible);
            }
        }
        require(parameters.size() == 4);
        String invite = parameters.get("invite"), exp = parameters.get("exp");
        require(TOKEN.matcher(invite).matches() && exp.matches("[0-9]{1,10}"));
        long expiration = Long.parseLong(exp);
        require(expiration > epochNow && expiration <= 4_102_444_800L);
        return new PairCode(new Endpoint(parameters.get("endpoint"), parameters.get("pin")),
                invite, expiration);
    }

    private static void require(boolean valid) {
        if (!valid) throw new IllegalArgumentException("Invalid or expired MGX pairing code.");
    }
}

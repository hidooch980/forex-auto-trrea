package com.molido.mgxmobile

import java.io.IOException
import java.net.URL
import java.security.SecureRandom
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import org.json.JSONObject

class MgxApiException(val status: Int, val reason: String) : IOException(reason)

/**
 * Read-only client for the MGX Mobile LAN gateway. Every connection is TLS with
 * the certificate pinned to the QR fingerprint; no token is sent before the pin
 * check passes (it runs during the TLS handshake). Hosts must pass [HostPolicy].
 * The only non-GET calls are pairing redeem (one-time code) and self-unpair.
 */
class MgxApi(private val host: String, private val port: Int, private val fingerprint: String) {
    init {
        require(HostPolicy.isLanHost(host)) { "host_not_lan" }
    }

    private val sslContext: SSLContext = SSLContext.getInstance("TLS").apply {
        init(null, arrayOf(PinnedTrustManager(fingerprint)), SecureRandom())
    }

    private fun open(path: String, method: String, token: String?): HttpsURLConnection {
        val conn = URL("https", host, port, path).openConnection() as HttpsURLConnection
        conn.sslSocketFactory = sslContext.socketFactory
        // The pinned leaf certificate is the identity check; a LAN IP has no public hostname.
        conn.hostnameVerifier = javax.net.ssl.HostnameVerifier { _, _ -> true }
        conn.instanceFollowRedirects = false
        conn.useCaches = false
        conn.connectTimeout = 6000
        conn.readTimeout = 8000
        conn.requestMethod = method
        conn.setRequestProperty("Accept", "application/json")
        if (token != null) conn.setRequestProperty("Authorization", "Bearer $token")
        return conn
    }

    private fun readJson(conn: HttpsURLConnection): JSONObject {
        try {
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.use { s -> s.readBytes().take(256 * 1024).toByteArray().toString(Charsets.UTF_8) } ?: ""
            if (code !in 200..299) {
                val reason = runCatching { JSONObject(body).optString("detail", "http_$code") }.getOrDefault("http_$code")
                throw MgxApiException(code, reason)
            }
            return JSONObject(body)
        } finally {
            conn.disconnect()
        }
    }

    fun redeem(code: String, deviceName: String, publicKeyB64: String): JSONObject {
        val conn = open("/api/mobile/v1/pair/redeem", "POST", null)
        conn.doOutput = true
        conn.setRequestProperty("Content-Type", "application/json")
        val payload = JSONObject().put("code", code).put("device_name", deviceName.take(64))
            .put("public_key", publicKeyB64).toString()
        conn.outputStream.use { it.write(payload.toByteArray(Charsets.UTF_8)) }
        val res = readJson(conn)
        if (res.optString("scope") != "mobile:read") throw MgxApiException(0, "unexpected_scope")
        return res
    }

    fun status(token: String): JSONObject = readJson(open("/api/mobile/v1/status", "GET", token))

    fun unpair(token: String): JSONObject = readJson(open("/api/mobile/v1/me", "DELETE", token))
}

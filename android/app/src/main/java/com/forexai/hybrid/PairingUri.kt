package com.molido.mgxmobile

import java.net.URLDecoder

/** Parsed contents of an `mgx://pair` QR (see docs/MGX_MOBILE_QR_PAIRING_DESIGN.md §4). */
data class PairingInfo(
    val host: String,
    val port: Int,
    val fingerprint: String,
    val code: String,
    val controlCenterId: String,
    val expiresAt: Long,
)

class PairingUriException(val reason: String) : Exception(reason)

object PairingUri {
    private const val PREFIX = "mgx://pair?"
    private val fpRe = Regex("^[0-9a-f]{64}$")
    private val codeRe = Regex("^[A-Z2-7]{26}$")
    private val devRe = Regex("^cc-[0-9a-f]{16}$")

    /** Throws [PairingUriException] with a stable reason; never trusts unknown versions. */
    fun parse(raw: String, nowEpochSeconds: Long, allowOverlay: Boolean = HostPolicy.ALLOW_OVERLAY): PairingInfo {
        val text = raw.trim()
        if (text.length > 1024 || !text.startsWith(PREFIX)) throw PairingUriException("not_mgx_pairing_qr")
        val params = HashMap<String, String>()
        for (pair in text.removePrefix(PREFIX).split('&')) {
            val idx = pair.indexOf('=')
            if (idx <= 0) throw PairingUriException("malformed_query")
            val key = URLDecoder.decode(pair.substring(0, idx), "UTF-8")
            val value = URLDecoder.decode(pair.substring(idx + 1), "UTF-8")
            if (params.put(key, value) != null) throw PairingUriException("duplicate_key")
        }
        if (params["v"] != "1") throw PairingUriException("unsupported_version")
        val host = params["host"].orEmpty().trim().lowercase()
        if (!HostPolicy.isLanHost(host, allowOverlay)) throw PairingUriException("host_not_lan")
        val port = params["port"]?.toIntOrNull()?.takeIf { it in 1..65535 }
            ?: throw PairingUriException("port_invalid")
        val fp = params["fp"].orEmpty().lowercase().replace(":", "")
        if (!fpRe.matches(fp)) throw PairingUriException("fingerprint_invalid")
        val code = params["code"].orEmpty().uppercase()
        if (!codeRe.matches(code)) throw PairingUriException("code_invalid")
        val dev = params["dev"].orEmpty()
        if (!devRe.matches(dev)) throw PairingUriException("control_center_id_invalid")
        val exp = params["exp"]?.toLongOrNull() ?: throw PairingUriException("expiry_invalid")
        if (exp < nowEpochSeconds) throw PairingUriException("expired")
        if (exp > nowEpochSeconds + 600) throw PairingUriException("expiry_too_far")
        return PairingInfo(host, port, fp, code, dev, exp)
    }
}

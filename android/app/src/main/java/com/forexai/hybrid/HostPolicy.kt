package com.molido.mgxmobile

/**
 * LAN-only host policy for the MGX gateway. Pure Kotlin (no DNS lookups) so it
 * is unit-testable. Public internet hosts are always refused. Overlay networks
 * (Tailscale 100.64.0.0/10, *.ts.net) are refused unless explicitly allowed;
 * this build never allows them (ALLOW_OVERLAY = false).
 */
object HostPolicy {
    const val ALLOW_OVERLAY = false
    private val hostnameRe = Regex("^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\\.(?!-)[a-z0-9-]{1,63}(?<!-))*$")

    fun parseIpv4(host: String): IntArray? {
        val parts = host.split('.')
        if (parts.size != 4) return null
        val out = IntArray(4)
        for ((i, p) in parts.withIndex()) {
            if (p.isEmpty() || p.length > 3 || !p.all { it in '0'..'9' }) return null
            if (p.length > 1 && p[0] == '0') return null
            val v = p.toInt()
            if (v > 255) return null
            out[i] = v
        }
        return out
    }

    fun isLanHost(rawHost: String, allowOverlay: Boolean = ALLOW_OVERLAY): Boolean {
        val host = rawHost.trim().lowercase()
        val ip = parseIpv4(host)
        if (ip == null) {
            if (!hostnameRe.matches(host) || host.all { it.isDigit() || it == '.' }) return false
            if (host.endsWith(".local")) return true
            return allowOverlay && host.endsWith(".ts.net")
        }
        val (a, b) = ip[0] to ip[1]
        return when {
            a == 10 -> true
            a == 172 && b in 16..31 -> true
            a == 192 && b == 168 -> true
            a == 100 && b in 64..127 -> allowOverlay
            else -> false
        }
    }
}

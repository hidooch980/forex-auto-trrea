package com.molido.mgxmobile

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class HostPolicyTest {
    @Test fun lanHostsAreAccepted() {
        for (h in listOf("192.168.1.20", "10.0.0.5", "172.16.0.1", "172.31.255.1", "mgx-pc.local")) assertTrue(h, HostPolicy.isLanHost(h))
    }
    @Test fun publicLoopbackAndOverlayAreRefusedByDefault() {
        for (h in listOf("8.8.8.8", "172.32.0.1", "127.0.0.1", "0.0.0.0", "169.254.1.1", "100.101.1.1",
                "mgx.ts.net", "example.com", "192.168.1.256", "192.168.01.1", "", "1.2.3"))
            assertFalse(h, HostPolicy.isLanHost(h))
        assertFalse(HostPolicy.ALLOW_OVERLAY)
        assertTrue(HostPolicy.isLanHost("100.101.1.1", allowOverlay = true))
    }
}

class PairingUriTest {
    private val fp = "ab".repeat(32)
    private val code = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    private fun uri(host: String = "192.168.1.20", v: String = "1", exp: Long = 1100, c: String = code) =
        "mgx://pair?v=$v&host=$host&port=8443&fp=$fp&code=$c&dev=cc-0123456789abcdef&exp=$exp"

    private fun reason(raw: String, now: Long = 1000): String = try {
        PairingUri.parse(raw, now); fail("expected failure"); ""
    } catch (e: PairingUriException) { e.reason }

    @Test fun validUriParses() {
        val p = PairingUri.parse(uri(), 1000)
        assertEquals("192.168.1.20", p.host); assertEquals(8443, p.port); assertEquals(fp, p.fingerprint)
        assertEquals(code, p.code); assertEquals(1100L, p.expiresAt)
    }
    @Test fun rejectsBadInput() {
        assertEquals("unsupported_version", reason(uri(v = "2")))
        assertEquals("host_not_lan", reason(uri(host = "8.8.8.8")))
        assertEquals("expired", reason(uri(exp = 999)))
        assertEquals("expiry_too_far", reason(uri(exp = 5000)))
        assertEquals("code_invalid", reason(uri(c = "short")))
        assertEquals("not_mgx_pairing_qr", reason("https://evil.example/pair"))
        assertEquals("duplicate_key", reason(uri() + "&host=8.8.8.8"))
    }
}

class CertPinTest {
    @Test fun sha256MatchesKnownVectorAndPinIsExact() {
        val der = "abc".toByteArray()
        val h = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        assertEquals(h, CertPin.sha256Hex(der))
        assertTrue(CertPin.matches(der, h.uppercase()))
        assertFalse(CertPin.matches(der, "00".repeat(32)))
    }
}

class StatusParserTest {
    @Test fun missingDataStaysNotAvailableAndExecutionIsNeverAllowed() {
        val v = StatusParser.parse(JSONObject("""{"read_only":true,"execution_allowed":true,"terminals":"NOT_AVAILABLE","risk_state_files":"NOT_AVAILABLE","audit":"NOT_AVAILABLE"}"""))
        assertEquals(NA, v.terminalState)
        assertTrue(v.overview.all { it.value == NA })
        assertFalse(v.executionAllowed)
        assertTrue(v.events.isEmpty())
    }
    @Test fun parsesTerminalSections() {
        val json = JSONObject("""{"terminals":[{"state":"FRESH","age_seconds":3.2,
            "account":{"profile":"DEMO","balance":1000.5},"locks":{"paused":true,"drawdown_lock":false},
            "risk":{"daily_dd_pct":1.25,"daily_dd_limit_pct":4},"consensus":{"mode":"SHADOW","decision":"NO_TRADE"},
            "positions":{"items":[{"symbol":"XAUUSD","type":"BUY","volume":0.01,"profit":-2.5}]}}],
            "audit":{"events":[{"time_server":"t1","event":"A","details":""},{"time_server":"t2","event":"B","details":""}]}}""")
        val v = StatusParser.parse(json)
        assertEquals("FRESH", v.terminalState)
        assertEquals("DEMO", v.overview.first { it.labelKey == "profile" }.value)
        assertEquals("ON", v.locks.first { it.labelKey == "paused" }.value)
        assertEquals("1.25% / 4%", v.risk.first { it.labelKey == "daily_dd" }.value)
        assertEquals("NO_TRADE", v.consensus.first { it.labelKey == "consensus_decision" }.value)
        assertEquals("XAUUSD · BUY · 0.01 · -2.50", v.positions[0])
        assertEquals("B", v.events[0].event)
    }
}

class L10nTest {
    @Test fun everyStatusLabelHasBothLanguages() {
        val v = StatusParser.parse(JSONObject("{}"))
        (v.overview + v.locks + v.risk + v.consensus).forEach { assertTrue(it.labelKey, L10n.has(it.labelKey)) }
        assertEquals("EN", L10n.t("lang_toggle", "fa")); assertEquals("فا", L10n.t("lang_toggle", "en"))
    }
}

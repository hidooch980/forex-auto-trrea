package com.molido.mgxmobile

import org.json.JSONArray
import org.json.JSONObject

const val NA = "NOT_AVAILABLE"

data class StatusRow(val labelKey: String, val value: String, val tone: Tone = Tone.NEUTRAL)
enum class Tone { NEUTRAL, GOOD, WARN, BAD }

data class EventRow(val time: String, val event: String, val details: String)

data class StatusView(
    val terminalState: String,
    val ageSeconds: String,
    val overview: List<StatusRow>,
    val locks: List<StatusRow>,
    val risk: List<StatusRow>,
    val positions: List<String>,
    val consensus: List<StatusRow>,
    val events: List<EventRow>,
    val riskFiles: List<StatusRow>,
    val executionAllowed: Boolean,
)

/** Turns the /api/mobile/v1/status JSON into display rows. Missing data stays NOT_AVAILABLE. */
object StatusParser {
    private fun section(term: JSONObject?, name: String): JSONObject? = term?.optJSONObject(name)

    private fun v(obj: JSONObject?, key: String, suffix: String = ""): String {
        if (obj == null || !obj.has(key) || obj.isNull(key)) return NA
        val raw = obj.get(key)
        return when (raw) {
            is Boolean -> if (raw) "ON" else "OFF"
            is Number -> {
                val d = raw.toDouble()
                (if (d == Math.floor(d) && Math.abs(d) < 1e12) d.toLong().toString() else "%.2f".format(java.util.Locale.US, d)) + suffix
            }
            else -> raw.toString()
        }
    }

    private fun lockTone(value: String, lockedIsGood: Boolean): Tone = when (value) {
        "ON" -> if (lockedIsGood) Tone.GOOD else Tone.BAD
        "OFF" -> if (lockedIsGood) Tone.WARN else Tone.GOOD
        else -> Tone.NEUTRAL
    }

    fun parse(json: JSONObject): StatusView {
        val terminals: JSONArray? = json.optJSONArray("terminals")
        val term: JSONObject? = terminals?.optJSONObject(0)
        val account = section(term, "account")
        val risk = section(term, "risk")
        val locks = section(term, "locks")
        val perf = section(term, "performance")
        val prop = section(term, "prop_rules")
        val positions = section(term, "positions")
        val consensus = section(term, "consensus")

        val overview = listOf(
            StatusRow("profile", v(account, "profile")),
            StatusRow("account", v(account, "login")),
            StatusRow("balance", v(account, "balance")),
            StatusRow("equity", v(account, "equity")),
            StatusRow("floating", v(account, "floating_pl")),
            StatusRow("prop_preset", v(prop, "preset")),
        )
        val lockRows = listOf(
            StatusRow("paused", v(locks, "paused").let { it }, lockTone(v(locks, "paused"), true)),
            StatusRow("daily_lock", v(locks, "daily_lock"), lockTone(v(locks, "daily_lock"), false)),
            StatusRow("dd_lock", v(locks, "drawdown_lock"), lockTone(v(locks, "drawdown_lock"), false)),
            StatusRow("execution_build", v(locks, "execution_build_enabled"), lockTone(v(locks, "execution_build_enabled"), false)),
            StatusRow("allow_entries", v(locks, "allow_new_entries"), lockTone(v(locks, "allow_new_entries"), false)),
        )
        val riskRows = listOf(
            StatusRow("daily_dd", v(risk, "daily_dd_pct", "%") + " / " + v(risk, "daily_dd_limit_pct", "%")),
            StatusRow("total_dd", v(risk, "total_dd_pct", "%") + " / " + v(risk, "total_dd_limit_pct", "%")),
            StatusRow("open_risk", v(risk, "open_risk_pct", "%")),
            StatusRow("open_positions", v(perf, "open_positions")),
            StatusRow("win_rate", v(perf, "win_rate_pct", "%")),
            StatusRow("profit_factor", v(perf, "profit_factor")),
        )
        val posList = mutableListOf<String>()
        positions?.optJSONArray("items")?.let { arr ->
            for (i in 0 until minOf(arr.length(), 32)) {
                val p = arr.optJSONObject(i) ?: continue
                posList += listOf(v(p, "symbol"), v(p, "type"), v(p, "volume"), v(p, "profit")).joinToString(" · ")
            }
        }
        val consensusRows = listOf(
            StatusRow("consensus_mode", v(consensus, "mode")),
            StatusRow("consensus_decision", v(consensus, "decision")),
            StatusRow("consensus_confidence", v(consensus, "confidence", "%")),
        )
        val events = mutableListOf<EventRow>()
        json.optJSONObject("audit")?.optJSONArray("events")?.let { arr ->
            for (i in arr.length() - 1 downTo maxOf(0, arr.length() - 20)) {
                val e = arr.optJSONObject(i) ?: continue
                events += EventRow(e.optString("time_server"), e.optString("event"), e.optString("details"))
            }
        }
        val riskFiles = mutableListOf<StatusRow>()
        json.optJSONArray("risk_state_files")?.let { arr ->
            for (i in 0 until arr.length()) {
                val f = arr.optJSONObject(i) ?: continue
                val state = f.optString("state", NA)
                riskFiles += StatusRow("risk_file", "${f.optString("account_login", "?")} · $state · daily_lock=${v(f, "daily_lock")} · dd_lock=${v(f, "drawdown_lock")}",
                    if (state == "CHECKSUM_VALID") Tone.GOOD else Tone.WARN)
            }
        }
        return StatusView(
            terminalState = term?.optString("state", NA) ?: NA,
            ageSeconds = if (term != null && term.has("age_seconds")) v(term, "age_seconds") else NA,
            overview = overview, locks = lockRows, risk = riskRows, positions = posList,
            consensus = consensusRows, events = events, riskFiles = riskFiles,
            // The phone never shows an execution grant, whatever the payload says.
            executionAllowed = false,
        )
    }
}

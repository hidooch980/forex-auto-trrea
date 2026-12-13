package com.molido.mgxmobile

/** Persian (default, RTL) and English UI strings. */
object L10n {
    private val table: Map<String, Pair<String, String>> = mapOf(
        "app_title" to ("مرکز کنترل همراه MGX" to "MGX Mobile"),
        "read_only" to ("فقط مشاهده · mobile:read" to "Read-only · mobile:read"),
        "not_paired" to ("هنوز به کامپیوتر متصل نیست" to "Not paired with a PC yet"),
        "pair_hint" to ("در Control Center روی کامپیوتر وارد شوید، «جفت‌سازی موبایل» را باز کنید و QR را اسکن کنید. گوشی و کامپیوتر باید روی یک Wi-Fi باشند." to "Sign in to Control Center on the PC, open “Pair mobile” and scan the QR. Phone and PC must be on the same Wi-Fi."),
        "scan" to ("اسکن QR" to "Scan QR"),
        "paste" to ("یا لینک mgx://pair را بچسبانید" to "or paste the mgx://pair link"),
        "use_link" to ("استفاده از لینک" to "Use link"),
        "camera_needed" to ("برای اسکن، اجازه‌ی دوربین لازم است." to "Camera permission is needed to scan."),
        "grant" to ("اجازه دادن" to "Allow"),
        "cancel" to ("انصراف" to "Cancel"),
        "confirm_title" to ("اتصال به این کامپیوتر؟" to "Pair with this PC?"),
        "confirm_body" to ("گوشی فقط وضعیت را می‌بیند. هیچ فرمان معاملاتی یا کنترلی ندارد." to "The phone only sees status. It has no trading or control commands."),
        "pair_now" to ("اتصال" to "Pair"),
        "pairing" to ("در حال اتصال…" to "Pairing…"),
        "status" to ("وضعیت" to "Status"),
        "unpair" to ("قطع اتصال" to "Unpair"),
        "unpair_confirm" to ("اتصال این گوشی قطع و توکن آن باطل شود؟" to "Unpair this phone and revoke its token?"),
        "last_update" to ("آخرین به‌روزرسانی" to "Last update"),
        "auto_refresh" to ("به‌روزرسانی خودکار هر ۵ ثانیه" to "Auto-refresh every 5 s"),
        "overview" to ("نمای کلی" to "Overview"),
        "locks" to ("قفل‌ها" to "Locks"),
        "risk" to ("ریسک و افت" to "Risk & drawdown"),
        "positions" to ("پوزیشن‌ها" to "Positions"),
        "consensus" to ("رأی‌گیری سایه (فقط سیگنال)" to "Shadow consensus (signal only)"),
        "events" to ("آخرین رویدادها" to "Last events"),
        "risk_files" to ("فایل‌های وضعیت ریسک" to "Risk-state files"),
        "no_positions" to ("پوزیشنی گزارش نشده" to "No positions reported"),
        "no_events" to ("رویدادی در دسترس نیست" to "No events available"),
        "ea_state" to ("وضعیت داده‌ی EA" to "EA data state"),
        "age" to ("سن داده (ثانیه)" to "Data age (s)"),
        "profile" to ("پروفایل" to "Profile"),
        "account" to ("حساب" to "Account"),
        "balance" to ("بالانس" to "Balance"),
        "equity" to ("اکوئیتی" to "Equity"),
        "floating" to ("سود/زیان شناور" to "Floating P/L"),
        "prop_preset" to ("قوانین پراپ" to "Prop rules"),
        "paused" to ("توقف (PAUSED)" to "PAUSED"),
        "daily_lock" to ("قفل روزانه" to "Daily lock"),
        "dd_lock" to ("قفل افت کل" to "Drawdown lock"),
        "execution_build" to ("بیلد اجرا" to "Execution build"),
        "allow_entries" to ("ورود جدید" to "New entries"),
        "daily_dd" to ("افت روزانه / حد" to "Daily DD / limit"),
        "total_dd" to ("افت کل / حد" to "Total DD / limit"),
        "open_risk" to ("ریسک باز" to "Open risk"),
        "open_positions" to ("پوزیشن باز" to "Open positions"),
        "win_rate" to ("درصد برد" to "Win rate"),
        "profit_factor" to ("PF" to "Profit factor"),
        "consensus_mode" to ("حالت" to "Mode"),
        "consensus_decision" to ("نتیجه" to "Decision"),
        "consensus_confidence" to ("اطمینان" to "Confidence"),
        "risk_file" to ("RiskState" to "RiskState"),
        "exec_locked" to ("اجرا قفل است · گوشی هیچ سفارشی ارسال نمی‌کند" to "Execution locked · the phone sends no orders"),
        "provenance" to ("داده‌ی محلی خروجی EA روی کامپیوتر؛ تأییدنشده توسط بروکر" to "Local EA export on the PC; not broker-attested"),
        "error" to ("خطا" to "Error"),
        "token_revoked" to ("دسترسی این گوشی لغو یا منقضی شده است. دوباره جفت کنید." to "This phone's access was revoked or expired. Pair again."),
        "unreachable" to ("کامپیوتر در دسترس نیست (Wi-Fi، فایروال یا اجرای درگاه را بررسی کنید)." to "PC unreachable (check Wi-Fi, firewall, or that the gateway is running)."),
        "pin_mismatch" to ("گواهی امنیتی کامپیوتر با QR نمی‌خواند؛ اتصال قطع شد." to "The PC's certificate does not match the QR; connection refused."),
        "NOT_AVAILABLE" to ("در دسترس نیست" to "Not available"),
        "FRESH" to ("تازه" to "Fresh"),
        "STALE" to ("کهنه" to "Stale"),
        "INVALID" to ("نامعتبر" to "Invalid"),
        "ON" to ("فعال" to "ON"),
        "OFF" to ("خاموش" to "OFF"),
        "lang_toggle" to ("EN" to "فا"),
    )

    fun t(key: String, lang: String): String {
        val pair = table[key] ?: return key
        return if (lang == "en") pair.second else pair.first
    }

    fun has(key: String) = table.containsKey(key)
    fun keys(): Set<String> = table.keys
}

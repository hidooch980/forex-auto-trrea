r"""Generate the FA/EN dashboard string table inside MGX_Risk_Manager.mq5.

The EA source stays pure ASCII: Persian text is emitted as MQL5 "\xhhhh"
escapes (always 4 hex digits), between the markers
//@@MGX_DB_STRINGS_BEGIN and //@@MGX_DB_STRINGS_END.
Run: python mt5/tools/mgx_dashboard_strings.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EA = ROOT / "mt5" / "Experts" / "MGX_Risk_Manager.mq5"
BEGIN = "//@@MGX_DB_STRINGS_BEGIN"
END = "//@@MGX_DB_STRINGS_END"

# (id, English, Persian)
STRINGS = [
    ("TITLE", "MGX Risk Manager", "مدیریت ریسک MGX"),
    ("PILL_LOCKED", "DEMO-ONLY | EXECUTION LOCKED", "فقط دمو | اجرا قفل است"),
    ("PILL_SAFE", "SAFE / PAUSED", "ایمن / متوقف"),
    ("PILL_ARMED", "ARMED", "فعال"),
    ("TAB_OVERVIEW", "Overview", "نمای کلی"),
    ("TAB_RISK", "Risk", "ریسک"),
    ("TAB_PROP", "Prop", "پراپ"),
    ("TAB_POS", "Trades", "پوزیشن‌ها"),
    ("TAB_PERF", "Stats", "عملکرد"),
    ("TAB_EVENTS", "Log", "رویدادها"),
    ("TAB_DEVICE", "Device", "دستگاه"),
    ("TAB_SESS", "Market", "سشن‌ها"),
    ("TAB_VOTE", "Votes", "اجماع"),
    ("BALANCE", "Balance", "موجودی"),
    ("EQUITY", "Equity", "اکوییتی"),
    ("DAY_PL", "Day P/L", "سود/زیان امروز"),
    ("MARGIN_LEVEL", "Margin level", "سطح مارجین"),
    ("STATUS", "Status", "وضعیت"),
    ("PROFILE", "Active profile", "پروفایل فعال"),
    ("ACCOUNT", "Account / server", "حساب / سرور"),
    ("HEDGING", "Hedging account", "حساب هجینگ"),
    ("LIVE_SPREAD", "Live spread", "اسپرد لحظه‌ای"),
    ("EQUITY_CURVE", "Equity curve (closed deals)", "منحنی اکوییتی (معاملات بسته)"),
    ("DAILY_DD", "Daily drawdown", "افت روزانه"),
    ("TOTAL_DD", "Total drawdown", "افت کل"),
    ("LIMIT", "limit", "حد"),
    ("OPEN_RISK", "Open risk (to SL)", "ریسک باز (تا حد ضرر)"),
    ("BUDGET", "Daily risk budget left", "بودجه ریسک باقی‌مانده امروز"),
    ("DURABLE", "Durable risk state", "وضعیت پایدار ریسک"),
    ("EXPOSURE", "Exposure by symbol", "حجم باز به تفکیک نماد"),
    ("NO_POSITIONS", "No open positions", "پوزیشن بازی وجود ندارد"),
    ("SYMBOL", "Symbol", "نماد"),
    ("SIDE", "Side", "جهت"),
    ("LOTS", "Lots", "حجم"),
    ("PL", "P/L", "سود/زیان"),
    ("SL", "SL", "حد ضرر"),
    ("TP", "TP", "حد سود"),
    ("BUY", "BUY", "خرید"),
    ("SELL", "SELL", "فروش"),
    ("TODAY", "Today", "امروز"),
    ("WEEK", "This week", "این هفته"),
    ("MONTH", "This month", "این ماه"),
    ("WINRATE", "Win rate (90d)", "نرخ برد (90 روز)"),
    ("PF", "Profit factor (90d)", "فاکتور سود (90 روز)"),
    ("TRADES", "Closed trades (90d)", "معاملات بسته (90 روز)"),
    ("MAXDD", "Max drawdown (90d)", "بیشترین افت (90 روز)"),
    ("NO_DEALS", "No closed deals yet", "هنوز معامله بسته‌ای نیست"),
    ("EVENTS_TITLE", "Latest audit events", "آخرین رویدادهای ثبت‌شده"),
    ("NO_EVENTS", "No events in this session", "در این نشست رویدادی ثبت نشده"),
    ("DEVICE_ID", "Device ID (terminal hash)", "شناسه دستگاه (هش ترمینال)"),
    ("DEVICE_CHECK", "Expected device", "دستگاه مورد انتظار"),
    ("TERMINAL", "Terminal", "ترمینال"),
    ("BROKER", "Broker / company", "بروکر / شرکت"),
    ("BUILD", "Terminal build", "نسخه ترمینال"),
    ("MOBILE", "Mobile pairing", "اتصال گوشی"),
    ("MOBILE_VAL", "Control Center QR (read-only)", "QR در Control Center (فقط خواندنی)"),
    ("NOT_HW", "Installation hash, not a hardware ID", "هش نصب MT5، نه شناسه سخت‌افزار"),
    ("SESSIONS", "Market sessions", "سشن‌های بازار"),
    ("SYDNEY", "Sydney", "سیدنی"),
    ("TOKYO", "Tokyo", "توکیو"),
    ("LONDON", "London", "لندن"),
    ("NEWYORK", "New York", "نیویورک"),
    ("OPEN", "OPEN", "باز"),
    ("CLOSED", "CLOSED", "بسته"),
    ("SERVER_TIME", "Server", "سرور"),
    ("TEHRAN_TIME", "Tehran", "تهران"),
    ("VOTERS", "Consensus voters", "رأی‌دهنده‌های اجماع"),
    ("SHADOW", "SHADOW — signal only", "سایه — فقط سیگنال"),
    ("V_TREND", "Trend", "روند"),
    ("V_MOM", "Momentum", "مومنتوم"),
    ("V_STRUCT", "Structure", "ساختار"),
    ("V_DXY", "DXY", "DXY"),
    ("V_VOL", "Volatility", "نوسان"),
    ("V_SESS", "Session", "سشن"),
    ("V_SPREAD", "Spread", "اسپرد"),
    ("V_NEWS", "News", "اخبار"),
    ("ST_BUY", "BUY", "خرید"),
    ("ST_SELL", "SELL", "فروش"),
    ("ST_NEUTRAL", "NEUTRAL", "خنثی"),
    ("ST_OK", "OK", "تأیید"),
    ("ST_BLOCK", "BLOCK", "مسدود"),
    ("ST_WAIT", "waiting", "در انتظار"),
    ("Q_AGREE", "Agree", "موافق"),
    ("Q_DIR", "Directional", "جهت‌دار"),
    ("Q_CONF", "Confidence", "اطمینان"),
    ("Q_RULE", "Rule: 6/8 agree | 3/4 directional | conf 0.55+", "قاعده: ۶/۸ موافق | ۳/۴ جهت‌دار | اطمینان ۰٫۵۵+"),
    ("F_WAIT", "Waiting for bars", "در انتظار کندل"),
    ("F_NO_TRADE", "NO TRADE", "بدون معامله"),
    ("F_RISK_VETO", "RISK VETO", "وتوی ریسک"),
    ("F_WOULD_BUY", "WOULD BUY", "خرید فرضی"),
    ("F_WOULD_SELL", "WOULD SELL", "فروش فرضی"),
    ("PAUSE", "PAUSE NEW ENTRIES", "توقف ورودهای جدید"),
    ("PAUSED_BTN", "ENTRIES PAUSED", "ورودها متوقف است"),
    ("RESUME", "RESUME ENTRIES", "ادامه ورودها"),
    ("CLOSE_ALL", "CLOSE ALL", "بستن همه"),
    ("CLOSE_WIN", "CLOSE WIN", "بستن سودها"),
    ("CLOSE_LOSS", "CLOSE LOSS", "بستن ضررها"),
    ("LOCKED_TAG", "[LOCKED]", "[قفل]"),
    ("NO_PATH_TAG", "[NO ORDER PATH]", "[بدون مسیر سفارش]"),
    ("FOOT", "Order actions are refused and audited while locked.", "دستورهای معاملاتی در حالت قفل رد و ثبت می‌شوند."),
    ("SGB_TITLE", "PROP RULES - SGB (SARMAYEGOZAR BARTAR)", "قوانین پراپ سرمایه‌گذار برتر (SGB)"),
    ("SGB_PLAN", "Plan / phase", "پلن / فاز"),
    ("SGB_INIT", "Initial balance", "موجودی اولیه"),
    ("SGB_DAY", "Daily floor 5% / buffer", "کف روزانه 5% / بافر"),
    ("SGB_TOT", "Total floor 12% / buffer", "کف کل 12% / بافر"),
    ("SGB_RISK", "Open risk now / cap", "ریسک باز / سقف"),
    ("SGB_TGT", "Profit target progress", "پیشرفت تارگت سود"),
    ("SGB_DAYS", "Days used / left", "روزهای گذشته / باقی"),
    ("SGB_WKND", "Weekend / crypto", "آخر هفته / کریپتو"),
    ("SGB_AUTO", "Automated entries", "ورود خودکار"),
    ("SGB_PROHIBITED", "PROHIBITED BY SGB", "ممنوع طبق قوانین SGB"),
    ("WARNINGS", "Warnings", "هشدارها"),
    ("NA", "N/A", "نامشخص"),
    ("OK", "OK", "سالم"),
    ("PAUSED", "PAUSED", "متوقف"),
    ("RUNNING", "RUNNING", "در حال اجرا"),
    ("EXEC", "Execution", "اجرا"),
    ("PROFILE_CHIP", "Profile", "پروفایل"),
    ("RISK_CHIP", "Risk state", "وضعیت ریسک"),
    ("PAUSE_CHIP", "Entries", "ورودها"),
    ("LOCKED", "LOCKED", "قفل"),
    ("BLOCKED", "BLOCKED", "مسدود"),
    ("VERIFIED", "VERIFIED (HEDGING)", "تأییدشده (هجینگ)"),
    ("NOT_VERIFIED", "NOT VERIFIED", "تأیید نشده"),
    ("DEGRADED", "DEGRADED (entries blocked)", "ناقص (ورود مسدود)"),
    ("UNAVAILABLE", "UNAVAILABLE (fail-closed)", "در دسترس نیست (قفل ایمن)"),
    ("TESTER_INIT", "OK (TESTER AUTO-INIT)", "سالم (راه‌اندازی تستر)"),
    ("MATCH", "MATCH", "مطابق"),
    ("MISMATCH", "MISMATCH", "عدم تطابق"),
    ("NOT_SET", "NOT SET", "تنظیم نشده"),
    ("NO_SL", "no SL", "بدون حد ضرر"),
    ("VOTERS_NOTE", "Consensus engine not connected - no votes shown", "موتور اجماع وصل نیست؛ رأی ساختگی نمایش داده نمی‌شود"),
    ("NONE", "NONE", "ندارد"),
    ("NO_TARGET", "No target (SGB account)", "بدون تارگت (حساب SGB)"),
    ("NO_LIMIT", "No time limit (Plan B)", "بدون محدودیت زمانی (پلن B)"),
    ("NO_DEADLINE", "No deadline (SGB account)", "بدون مهلت (حساب SGB)"),
    ("FX_OPEN", "FX OPEN", "فارکس باز"),
    ("FX_CLOSED", "FX CLOSED", "فارکس بسته"),
    ("CRYPTO_BLOCKED", "CRYPTO BLOCKED", "کریپتو مسدود"),
    ("NO_MARGIN", "N/A (no margin in use)", "نامشخص (مارجین درگیر نیست)"),
    ("NO_QUOTE", "N/A (no valid quote)", "نامشخص (قیمت معتبر نیست)"),
    ("SET_INITIAL", "N/A (set InpPropInitialBalance)", "نامشخص (InpPropInitialBalance را تنظیم کنید)"),
    ("SET_FIRST", "N/A (set first trade)", "نامشخص (زمان اولین معامله را تنظیم کنید)"),
    ("DAILY_LOCK", "DAILY LOCK", "قفل روزانه"),
    ("DD_LOCK", "DRAWDOWN LOCK", "قفل افت"),
    ("CORE_LINK", "MGX CORE LINK: DISCONNECTED / NOT IMPLEMENTED", "اتصال MGX Core: قطع / پیاده‌سازی نشده"),
    ("CONFIRM", "CONFIRM", "تایید"),
    ("DEMO_ONLY", "DEMO", "دمو"),
    ("NO_DATA", "NO DATA", "بدون داده"),
]


def mql_escape(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if ch == '"' or ch == "\\":
            out.append("\\" + ch)
        elif code < 128:
            # A hex digit right after a \xhhhh escape is safe (MQL5 reads at most 4),
            # but escape it anyway so other C-like tools parse the literal the same way.
            if out and out[-1].startswith("\\x") and ch in "0123456789abcdefABCDEF":
                out.append("\\x%04x" % code)
            else:
                out.append(ch)
        else:
            out.append("\\x%04x" % code)
    return "".join(out)


def render() -> str:
    lines = [BEGIN, "// Generated by mt5/tools/mgx_dashboard_strings.py; do not edit by hand.", "enum ENUM_MGX_DB_STR", "  {"]
    for index, (key, _, _) in enumerate(STRINGS):
        lines.append("   MGX_S_%s=%d," % (key, index))
    lines.append("   MGX_S_COUNT=%d" % len(STRINGS))
    lines.append("  };")
    for name, column in (("mgxDbStrEn", 1), ("mgxDbStrFa", 2)):
        lines.append("string %s[MGX_S_COUNT]=" % name)
        lines.append("  {")
        for index, row in enumerate(STRINGS):
            sep = "," if index < len(STRINGS) - 1 else ""
            lines.append('   "%s"%s' % (mql_escape(row[column]), sep))
        lines.append("  };")
    lines.append(END)
    return "\n".join(lines)


def main() -> None:
    source = EA.read_text(encoding="utf-8")
    start = source.index(BEGIN)
    end = source.index(END) + len(END)
    EA.write_text(source[:start] + render() + source[end:], encoding="utf-8", newline="")


if __name__ == "__main__":
    main()

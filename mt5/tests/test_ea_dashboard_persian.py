"""Persian (FA) dashboard text: string table, shaping table and RTL order."""
import ast
import re
import unittest
import unicodedata
from pathlib import Path

import fa_shaper_reference as ref

REPO = Path(__file__).resolve().parents[2]
EA = (REPO / "mt5" / "Experts" / "MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
GEN = (REPO / "mt5" / "tools" / "mgx_dashboard_strings.py")

SAMPLES = [
    "مدیریت ریسک MGX", "سلام دنیا", "نرخ برد (90 روز)", "پوزیشن‌ها", "لا اله", "گچ ژ ک ی پ",
    "کف روزانه 5% / بافر", "حساب 12345 @ Demo-Server", "اتصال MGX Core: قطع / پیاده‌سازی نشده",
    "فقط دمو | اجرا قفل است", "ورودها متوقف است", "XAUUSD 2,345.67",
]


def mql_array(name):
    m = re.search(r"ushort %s\[MGX_FA_N\]=\{([^}]*)\};" % name, EA)
    return [int(x, 16) for x in m.group(1).split(",")]


def decode_mql(literal):
    return re.sub(r"\\x([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), literal).replace('\\"', '"').replace("\\\\", "\\")


def table(name):
    block = EA[EA.index("string %s[MGX_S_COUNT]=" % name):]
    block = block[:block.index("};")]
    return [decode_mql(x) for x in re.findall(r'^\s+"((?:[^"\\]|\\.)*)",?$', block, re.M)]


class PersianStringTable(unittest.TestCase):
    def test_tables_match_generator_and_enum(self):
        module = ast.parse(GEN.read_text(encoding="utf-8"))
        rows = next(ast.literal_eval(n.value) for n in module.body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "STRINGS")
        count = int(re.search(r"MGX_S_COUNT=(\d+)", EA).group(1))
        self.assertEqual(count, len(rows))
        self.assertEqual(table("mgxDbStrEn"), [r[1] for r in rows])
        self.assertEqual(table("mgxDbStrFa"), [r[2] for r in rows])
        for index, (key, _, _) in enumerate(rows):
            self.assertIn("MGX_S_%s=%d," % (key, index), EA)

    def test_every_used_string_id_exists_and_fa_is_persian(self):
        used = set(re.findall(r"MGX_S_([A-Z_0-9]+)", EA)) - {"COUNT"}
        for key in used:
            self.assertRegex(EA, r"MGX_S_%s=\d+," % key)
        fa = table("mgxDbStrFa")
        persian = [s for s in fa if any("\u0600" <= c <= "\u06ff" for c in s)]
        self.assertGreater(len(persian), 0.85 * len(fa))


class PersianShapingTable(unittest.TestCase):
    def test_forms_match_unicode_database(self):
        base = mql_array("MGX_FA_BASE")
        self.assertEqual(base, sorted(base))  # binary search
        self.assertEqual(base, ref.LETTERS)
        for name, tag in (("MGX_FA_ISO", "isolated"), ("MGX_FA_FIN", "final"),
                          ("MGX_FA_INI", "initial"), ("MGX_FA_MED", "medial")):
            for letter, form in zip(base, mql_array(name)):
                expected = ref.forms(letter).get(tag, 0)
                self.assertEqual(form, expected, "%s %04x" % (name, letter))
                if form and letter != 0x0640:
                    self.assertEqual(unicodedata.decomposition(chr(form)), "<%s> %04X" % (tag, letter))

    def test_persian_letters_and_lam_alef_present(self):
        for letter in (0x067E, 0x0686, 0x0698, 0x06AF, 0x06A9, 0x06CC):
            self.assertIn(letter, mql_array("MGX_FA_BASE"))
        for alef, lig in ((0x0622, 0xFEF5), (0x0623, 0xFEF7), (0x0625, 0xFEF9), (0x0627, 0xFEFB)):
            self.assertIn("if(c==0x%04X) return(0x%04X);" % (alef, lig), EA)
        self.assertIn("if(c==0x200C)", EA)


class PersianReference(unittest.TestCase):
    def test_known_outputs(self):
        self.assertEqual(ref.shape("سلام"), "\ufeb3\ufefc\ufee1")
        self.assertEqual(ref.visual("سلام"), "\ufee1\ufefc\ufeb3")
        self.assertEqual(ref.visual("نرخ 90%"), "90% " + "\ufea5\ufeae\ufee7")
        self.assertEqual(ref.visual("XAUUSD"), "XAUUSD")
        self.assertEqual(ref.visual("(روز)"), "(" + ref.shape("روز")[::-1] + ")")

    def test_matches_arabic_reshaper_and_python_bidi_when_installed(self):
        try:
            import arabic_reshaper
            from bidi.algorithm import get_display
        except ImportError:
            self.skipTest("arabic_reshaper / python-bidi not installed (optional cross-check)")
        reshaper = arabic_reshaper.ArabicReshaper({"delete_harakat": False, "support_ligatures": True,
                                                   "language": "Farsi"})
        for text in SAMPLES:
            if "%" in text or "@" in text:
                # Known simplifications of the EA's one-line bidi: "5%" stays "5%", and a number
                # next to Latin text through a neutral stays in one left-to-right run.
                continue
            expected = get_display(reshaper.reshape(text), base_dir="R").replace("\u200c", "")
            self.assertEqual(ref.visual(text), expected, text)


class EaShaperMatchesReference(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import mql5_view_shim
        if mql5_view_shim.find_compiler() is None:
            raise unittest.SkipTest("no C++ compiler to run the EA view region")
        cls.shaper = mql5_view_shim.Shaper()

    @classmethod
    def tearDownClass(cls):
        cls.shaper.close()

    def test_ea_visual_equals_reference(self):
        for digits in (False, True):
            for reorder in (True, False):
                got = self.shaper.visual(SAMPLES, persian_digits=digits, reorder=reorder)
                for text, actual in zip(SAMPLES, got):
                    self.assertEqual(actual, ref.visual(text, digits, reorder), (text, digits, reorder))

    def test_fa_table_strings_shape_identically(self):
        fa = table("mgxDbStrFa")
        got = self.shaper.visual(fa, persian_digits=True)
        for text, actual in zip(fa, got):
            self.assertEqual(actual, ref.visual(text, True), text)


if __name__ == "__main__":
    unittest.main()

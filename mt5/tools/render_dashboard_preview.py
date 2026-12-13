"""Render the dashboard LAYOUT PREVIEW (sample values) by running the EA's
own view region (compiled as C++ via mql5_view_shim) and drawing its recorded
text calls with PIL in plain left-to-right order, the way MT5 does.

python mt5/tools/render_dashboard_preview.py OUT_DIR
Needs a C++ compiler and Pillow; the font must contain Arabic presentation forms.
"""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import mql5_view_shim as shim  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

FONT_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

MAIN = r'''
static void fill_model(){
  mgxDbVersion=u"1.0.0-demo.1"; mgxDbSymbol=u"XAUUSD"; mgxDbPropVisible=true;
  mgxDbPillStr=MGX_S_PILL_LOCKED; mgxDbPillLevel=2;
  mgxDbChipVal[0]=MGXDbT(MGX_S_LOCKED); mgxDbChipLevel[0]=2;
  mgxDbChipVal[1]=u"DEMO"; mgxDbChipLevel[1]=0;
  mgxDbChipVal[2]=MGXDbT(MGX_S_OK); mgxDbChipLevel[2]=0;
  mgxDbChipVal[3]=MGXDbT(MGX_S_PAUSED); mgxDbChipLevel[3]=1;
  mgxDbBalance=u"10,000.00 USD"; mgxDbEquity=u"9,962.40 USD"; mgxDbDayPl=u"-37.60"; mgxDbDayPlLevel=2;
  mgxDbMargin=u"2,481.3%";
  mgxDbInfoVal[0]=u"DEMO"; mgxDbInfoLevel[0]=0;
  mgxDbInfoVal[1]=u"52814907 @ Demo-Server"; mgxDbInfoLevel[1]=3;
  mgxDbInfoVal[2]=MGXDbT(MGX_S_VERIFIED); mgxDbInfoLevel[2]=0;
  mgxDbInfoVal[3]=u"18.0 / 30 pts"; mgxDbInfoLevel[3]=0;
  mgxDbInfoVal[4]=MGXDbT(MGX_S_OK); mgxDbInfoLevel[4]=0;
  double base=10000; for(int i=0;i<60;i++){ base+= std::sin(i*0.35)*14 + (i%7==0?-25:6); mgxDbSpark[i]=base; } mgxDbSparkN=60;
  for(int i=0;i<60;i++) mgxDbPerfSpark[i]=mgxDbSpark[i]-10000; mgxDbPerfSparkN=60;
  mgxDbDdFrac[0]=0.376; mgxDbDdMark[0]=0.8; mgxDbDdMain[0]=u"0.38%"; mgxDbDdSub[0]=MGXDbT(MGX_S_LIMIT)+u" 1.00%";
  mgxDbDdFrac[1]=0.12; mgxDbDdMark[1]=0.83; mgxDbDdMain[1]=u"0.60%"; mgxDbDdSub[1]=MGXDbT(MGX_S_LIMIT)+u" 5.00%";
  mgxDbOpenRiskFrac=0.33; mgxDbOpenRiskTxt=u"0.50% / 1.50%"; mgxDbOpenRiskLevel=0; mgxDbBudget=u"62.40 USD";
  mgxDbExpN=2; mgxDbExpSym[0]=u"XAUUSD"; mgxDbExpTxt[0]=u"+0.05 | 0.50%"; mgxDbExpFrac[0]=0.33; mgxDbExpLevel[0]=0;
  mgxDbExpSym[1]=u"EURUSD"; mgxDbExpTxt[1]=u"-0.10 | "+MGXDbT(MGX_S_NO_SL); mgxDbExpFrac[1]=0.0; mgxDbExpLevel[1]=2;
  mgxDbPausedNow=true; mgxDbLockedNow=true;
  for(int i=0;i<4;i++){ mgxDbSessOpen[i]=(i>=2); }
  mgxDbSessTime[0]=u"06:15"; mgxDbSessTime[1]=u"04:15"; mgxDbSessTime[2]=u"19:15"; mgxDbSessTime[3]=u"14:15";
  mgxDbServerTime=u"21:15"; mgxDbTehranTime=u"22:45";
}
int main(int argc,char**argv){
  mgxDbLang=std::atoi(argv[1]); mgxDbTab=std::atoi(argv[2]);
  fill_model();
  mgxDbH=MGXDbFullHeight();
  mgxDbCanvas.Create(MGX_DB_W,mgxDbH);
  mgxDbCanvas.ops=std::fopen(argv[4],"w");
  MGXDbPaint();
  std::fclose(mgxDbCanvas.ops);
  FILE*f=std::fopen(argv[3],"wb"); std::fwrite(&mgxDbCanvas.w,4,1,f); std::fwrite(&mgxDbCanvas.h,4,1,f);
  std::fwrite(mgxDbCanvas.px.data(),4,mgxDbCanvas.px.size(),f); std::fclose(f); return 0;
}
'''


def render(exe, lang, tab, tmp):
    raw, ops = tmp / ("px_%d_%d.bin" % (lang, tab)), tmp / ("ops_%d_%d.txt" % (lang, tab))
    subprocess.run([str(exe), str(lang), str(tab), str(raw), str(ops)], check=True)
    data = raw.read_bytes()
    w, h = struct.unpack("<ii", data[:8])
    img = Image.new("RGBA", (w, h))
    px = struct.unpack("<%dI" % (w * h), data[8:])
    img.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255, (p >> 24) & 255) for p in px])
    draw = ImageDraw.Draw(img)
    for line in ops.read_text().splitlines():
        _, x, y, align, size, flags, clr, _font, hexes = line.split("\t")
        text = "".join(chr(int(c, 16)) for c in hexes.split()) if hexes.strip() else ""
        font = ImageFont.truetype(FONT_BOLD if int(flags) >= 700 else FONT_REGULAR, max(6, round(int(size) * 0.86)),
                                  layout_engine=ImageFont.Layout.BASIC)
        x, y, align, c = int(x), int(y), int(align), int(clr, 16)
        width = draw.textlength(text, font=font)
        if align & 6 == 6:
            x -= width / 2
        elif align & 2:
            x -= width
        draw.text((x, y), text, font=font, fill=((c >> 16) & 255, (c >> 8) & 255, c & 255, 255))
    return img


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        exe = shim.build(MAIN.replace("std::atoi", "atoi"), tmp) if False else shim.build("#include <cstdlib>\n" + MAIN, tmp)
        for lang, name in ((1, "fa"), (0, "en")):
            panels = [render(exe, lang, tab, tmp) for tab in (0, 1)]
            w, h = panels[0].size
            sheet = Image.new("RGB", (w * 2 + 60, h + 70), (8, 9, 11))
            d = ImageDraw.Draw(sheet)
            label = ImageFont.truetype(FONT_BOLD, 18)
            d.text((20, 18), "LAYOUT PREVIEW \u2014 SAMPLE VALUES  (MGX dashboard v2, %s, tabs: Overview / Risk)" % name.upper(),
                   font=label, fill=(245, 158, 11))
            for i, p in enumerate(panels):
                sheet.paste(p, (20 + i * (w + 20), 55), p)
            sheet.save(out / ("mgx_dashboard_v2_%s.png" % name))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dashboard-preview")

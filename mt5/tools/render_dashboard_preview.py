"""Render the dashboard LAYOUT PREVIEW (sample values) by running the EA's own view
region (compiled as C++ via mql5_view_shim) and drawing its recorded text calls with PIL.

python mt5/tools/render_dashboard_preview.py OUT_DIR --vazirmatn TTF_DIR [--scale 1.0]

Text is placed the way the EA asks for it: the font size passed to CCanvas.FontSet is
the CELL height, so the glyph em is size / (cell-per-em ratio) and the baseline sits
winAscent below the cell top. Text widths used for fitting come from the real Vazirmatn
advances. Segoe UI (EN) is not available off Windows, so EN is drawn with Vazirmatn as a
stand-in of similar width. Needs a C++ compiler, Pillow and fontTools.
"""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import mql5_view_shim as shim  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402

VAZIR_DIR = None
SCALE = 1.0
# (cell height / em, ascent / em) per font family, from the font files
METRICS = {"Vazirmatn": (1.709, 1.074), "Segoe": (1.331, 1.079), "Tahoma": (1.207, 1.0)}
WEIGHTS = ("Regular", "Medium", "SemiBold", "Bold")


def family(name):
    for key in METRICS:
        if key in name:
            return key
    return "Tahoma"


def ttf_for(name, bold):
    """Vazirmatn face for a GDI font name (Segoe/Tahoma use Vazirmatn as a stand-in)."""
    if "SemiBold" in name or "Semibold" in name:
        w = "SemiBold"
    elif "Medium" in name:
        w = "Medium"
    elif bold:
        w = "Bold"
    elif family(name) == "Segoe":
        w = "Medium"
    else:
        w = "Regular"
    return Path(VAZIR_DIR) / ("Vazirmatn-%s.ttf" % w), w


def adv_table():
    rows = {}
    for w in WEIGHTS:
        f = TTFont(str(Path(VAZIR_DIR) / ("Vazirmatn-%s.ttf" % w)))
        cmap, hmtx, upm = f.getBestCmap(), f["hmtx"], f["head"].unitsPerEm
        for cp, g in cmap.items():
            if cp < 0x10000:
                rows.setdefault(cp, {})[w] = hmtx[g][0] / upm
    out = ["static const struct{unsigned short c;float a[4];}ADV[]={"]
    for cp in sorted(rows):
        r = rows[cp]
        out.append("{%d,{%f,%f,%f,%f}}," % (cp, r.get("Regular", .55), r.get("Medium", .55), r.get("SemiBold", .55), r.get("Bold", .55)))
    out.append("};")
    return "\n".join(out)


HOOK = r'''
#include <map>
#include <cstdlib>
static std::map<unsigned short,const float*> advMap;
static double advHook(char16_t c,const std::string &font,bool bold){
  int k=1; if(font.find("SemiBold")!=std::string::npos||font.find("Semibold")!=std::string::npos)k=2; else if(font.find("Medium")!=std::string::npos)k=1; else if(bold)k=3; else if(font.find("Segoe")!=std::string::npos)k=1; else k=0;
  auto it=advMap.find((unsigned short)c); return it==advMap.end()?0.55:it->second[k]; }
static void install_hook(){ for(auto &r:ADV)advMap[r.c]=r.a; mgxAdvHook=advHook; }
'''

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
  for(int i=0;i<60;i++) mgxDbPerfSpark[i]=mgxDbSpark[i]-10000; mgxDbPerfSparkN=60; mgxDbPerfHasDeals=true;
  mgxDbDdFrac[0]=0.376; mgxDbDdMark[0]=0.8; mgxDbDdMain[0]=u"0.38%"; mgxDbDdSub[0]=MGXDbT(MGX_S_LIMIT)+u" 1.00%";
  mgxDbDdFrac[1]=0.12; mgxDbDdMark[1]=0.83; mgxDbDdMain[1]=u"0.60%"; mgxDbDdSub[1]=MGXDbT(MGX_S_LIMIT)+u" 5.00%";
  mgxDbOpenRiskFrac=0.33; mgxDbOpenRiskTxt=u"0.50% / 1.50%"; mgxDbOpenRiskLevel=0; mgxDbBudget=u"62.40 USD";
  mgxDbExpN=2; mgxDbExpSym[0]=u"XAUUSD"; mgxDbExpTxt[0]=u"+0.05 | 0.50%"; mgxDbExpFrac[0]=0.33; mgxDbExpLevel[0]=0;
  mgxDbExpSym[1]=u"EURUSD"; mgxDbExpTxt[1]=u"-0.10 | "+MGXDbT(MGX_S_NO_SL); mgxDbExpFrac[1]=0.0; mgxDbExpLevel[1]=2;
  mgxDbPausedNow=true; mgxDbLockedNow=true;
  for(int i=0;i<4;i++){ mgxDbSessOpen[i]=(i>=2); }
  mgxDbSessTime[0]=u"06:15"; mgxDbSessTime[1]=u"04:15"; mgxDbSessTime[2]=u"19:15"; mgxDbSessTime[3]=u"14:15";
  mgxDbServerTime=u"21:15"; mgxDbTehranTime=u"22:45";
  // SAMPLE positions / events / device / performance / prop (layout preview only)
  mgxDbPosN=3;
  const char16_t* P0[6]={u"XAUUSD",u"",u"0.05",u"+12.40",u"2310.50",u"2335.00"};
  const char16_t* P1[6]={u"EURUSD",u"",u"0.10",u"-8.20",u"1.08200",u"1.09100"};
  const char16_t* P2[6]={u"GBPUSD",u"",u"0.02",u"+3.10",u"1.26100",u"1.27400"};
  for(int c=0;c<6;c++){mgxDbPosCell[0][c]=P0[c];mgxDbPosCell[1][c]=P1[c];mgxDbPosCell[2][c]=P2[c];}
  mgxDbPosCell[0][1]=MGXDbT(MGX_S_BUY); mgxDbPosCell[1][1]=MGXDbT(MGX_S_SELL); mgxDbPosCell[2][1]=MGXDbT(MGX_S_BUY);
  mgxDbPosLevel[0]=0; mgxDbPosLevel[1]=2; mgxDbPosLevel[2]=0;
  mgxDbPerfVal[0]=u"+24.10"; mgxDbPerfVal[1]=u"-61.80"; mgxDbPerfVal[2]=u"+210.55"; mgxDbPerfLevel[0]=0; mgxDbPerfLevel[1]=2; mgxDbPerfLevel[2]=0;
  mgxDbPerfStat[0]=u"58.3%"; mgxDbPerfStat[1]=u"1.42"; mgxDbPerfStat[2]=u"36"; mgxDbPerfStat[3]=u"2.10%";
  const char16_t* EN_[6]={u"SHADOW_CONSENSUS",u"DASHBOARD_ACTION_REFUSED_LOCKED",u"DASHBOARD_PAUSE_ENTRIES",u"DEVICE_ID",u"DURABLE_RISK_STATE_UNAVAILABLE",u"STARTUP"};
  const char16_t* ED_[6]={u"final=NO_TRADE side=LONG reason=BLOCKED_BY_CONTEXT agree=3/8 directional=2/4",u"action=RESUME_ENTRIES reason=EXECUTION_BUILD_LOCKED paused_flag_untouched=true",u"Dashboard pause requested; new entries paused",u"login=52814907 status=NOT SET (terminal-installation hash)",u"Missing or busy durable risk snapshot; new entries disabled",u"MGX EA initialised"};
  for(int i=0;i<6;i++){ mgxDbEvtTime[i]=u"21:1"+IntegerToString(i); mgxDbEvtName[i]=EN_[i]; mgxDbEvtDetail[i]=ED_[i]; }
  mgxDbEvtCount=6; mgxDbEvtHead=6;
  mgxDbDevVal[0]=u"e1c5cf032198"; mgxDbDevLevel[0]=0; mgxDbDevVal[1]=MGXDbT(MGX_S_NOT_SET); mgxDbDevLevel[1]=1;
  mgxDbDevVal[2]=MGXDbT(MGX_S_NOT_SET); mgxDbDevLevel[2]=3; mgxDbDevVal[3]=u"MetaTrader 5"; mgxDbDevLevel[3]=3;
  mgxDbDevVal[4]=u"RoboForex Ltd"; mgxDbDevLevel[4]=3; mgxDbDevVal[5]=u"6410"; mgxDbDevLevel[5]=3;
  mgxDbDevVal[6]=u"52814907 @ Demo-Server"; mgxDbDevLevel[6]=3; mgxDbDevVal[7]=MGXDbT(MGX_S_MOBILE_VAL); mgxDbDevLevel[7]=3;
  const char16_t* PV[9]={u"Plan B / Phase 1",u"10,000 USD",u"4.20% / 0.8%",u"8.10% / 3.9%",u"0.50% / 1.50%",u"2.4% / 10%",u"12 / 18",u"FX OPEN",MGXDbT(MGX_S_NONE).c_str()};
  for(int i=0;i<9;i++){ mgxDbPropVal[i]=PV[i]; mgxDbPropLevel[i]=i==4?1:0; mgxDbPropFrac[i]=(i==2||i==3||i==4||i==5)?0.3+0.1*i/3.0:-1.0; }
  mgxDbPropWarn=u"none";
  // SAMPLE shadow votes (layout preview only, not market data)
  int st[8]={MGX_V_LONG,MGX_V_LONG,MGX_V_ABSTAIN,MGX_V_ABSTAIN,MGX_V_ENDORSE,MGX_V_ENDORSE,MGX_V_ENDORSE,MGX_V_BLOCK};
  double cf[8]={0.72,0.61,0.0,0.0,0.83,1.0,0.58,1.0};
  int kd[8]={0,0,0,0,1,1,1,1};
  for(int i=0;i<8;i++){ mgxDbVStance[i]=st[i]; mgxDbVConf[i]=cf[i]; }
  mgxDbQReason=MGXConsensusAggregate(mgxDbVStance,kd,mgxDbVConf,8,mgxDbQSide,mgxDbQAgree,mgxDbQDir,mgxDbQOpp,mgxDbQConf);
  mgxDbQFinal=MGXConsensusFinal(mgxDbQReason,false); mgxDbVReady=true;
}
int main(int argc,char**argv){
  install_hook();
  mgxDbFontFa=u"Vazirmatn Medium"; mgxDbFontFaStrong=u"Vazirmatn SemiBold"; mgxDbFaStrongFlag=false;
  mgxDbFontEn=u"Segoe UI Semibold"; mgxDbFontEnStrong=u"Segoe UI"; mgxDbEnStrongFlag=true;
  mgxDbLang=std::atoi(argv[1]); mgxDbTab=std::atoi(argv[2]);
  fill_model();
  mgxDbScale=std::atof(argv[5]);
  mgxDbH=MGXDbFullHeight();
  mgxDbCanvas.Create(MGXDbS(MGX_DB_W),MGXDbS(mgxDbH));
  mgxDbCanvas.ops=std::fopen(argv[4],"w");
  MGXDbPaint();
  std::fclose(mgxDbCanvas.ops);
  FILE*f=std::fopen(argv[3],"wb"); std::fwrite(&mgxDbCanvas.w,4,1,f); std::fwrite(&mgxDbCanvas.h,4,1,f);
  std::fwrite(mgxDbCanvas.px.data(),4,mgxDbCanvas.px.size(),f); std::fclose(f); return 0;
}
'''


def render(exe, lang, tab, tmp):
    raw, ops = tmp / ("px_%d_%d.bin" % (lang, tab)), tmp / ("ops_%d_%d.txt" % (lang, tab))
    subprocess.run([str(exe), str(lang), str(tab), str(raw), str(ops), str(SCALE)], check=True)
    data = raw.read_bytes()
    w, h = struct.unpack("<ii", data[:8])
    img = Image.new("RGBA", (w, h))
    px = struct.unpack("<%dI" % (w * h), data[8:])
    img.putdata([((p >> 16) & 255, (p >> 8) & 255, p & 255, (p >> 24) & 255) for p in px])
    draw = ImageDraw.Draw(img)
    for line in ops.read_text().splitlines():
        _, x, y, align, size, flags, clr, name, hexes = line.split("\t")
        text = "".join(chr(int(c, 16)) for c in hexes.split()) if hexes.strip() else ""
        size, bold = int(size), int(flags) >= 700
        ratio, asc = METRICS[family(name)]
        em = size / ratio
        path, _ = ttf_for(name, bold)
        font = ImageFont.truetype(str(path), em, layout_engine=ImageFont.Layout.BASIC)
        x, y, align, c = int(x), int(y), int(align), int(clr, 16)
        width = draw.textlength(text, font=font)
        if align & 6 == 6:
            x -= width / 2
        elif align & 2:
            x -= width
        draw.text((x, y + asc * em), text, font=font, fill=((c >> 16) & 255, (c >> 8) & 255, c & 255, 255), anchor="ls")
    return img


def sheet(panels, title, path):
    w, h = panels[0].size
    cols = min(len(panels), 2 if len(panels) <= 2 else 3)
    rows = (len(panels) + cols - 1) // cols
    out = Image.new("RGB", (cols * (w + 20) + 20, rows * (h + 20) + 70), (8, 9, 11))
    d = ImageDraw.Draw(out)
    d.text((20, 18), title, font=ImageFont.truetype(str(Path(VAZIR_DIR) / "Vazirmatn-Bold.ttf"), 20), fill=(245, 158, 11))
    for i, p in enumerate(panels):
        out.paste(p, (20 + (i % cols) * (w + 20), 60 + (i // cols) * (h + 20)), p)
    out.save(path)


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        exe = shim.build(HOOK_AND(), tmp)
        for lang, name in ((1, "fa"), (0, "en")):
            label = "LAYOUT PREVIEW \u2014 SAMPLE VALUES (not market data) | v3.1 %s | %d%% scale" % (name.upper(), round(SCALE * 100))
            if lang == 0:
                label += " | EN font stand-in"
            sheet([render(exe, lang, t, tmp) for t in (0, 8)], label, out / ("mgx_dashboard_v31_%s.png" % name))
            sheet([render(exe, lang, t, tmp) for t in (1, 2, 3, 4, 5, 6, 7)], label + " | other tabs",
                  out / ("mgx_dashboard_v31_%s_tabs.png" % name))


def HOOK_AND():
    return "#include <cstdlib>\n" + adv_table() + "\n" + HOOK + MAIN


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--vazirmatn" in args:
        i = args.index("--vazirmatn")
        VAZIR_DIR = args[i + 1]
        del args[i:i + 2]
    if "--scale" in args:
        i = args.index("--scale")
        SCALE = float(args[i + 1])
        del args[i:i + 2]
    if not VAZIR_DIR:
        sys.exit("--vazirmatn DIR is required")
    main(args[0] if args else "dashboard-preview")

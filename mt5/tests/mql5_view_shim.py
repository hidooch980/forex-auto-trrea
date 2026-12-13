"""Compile the MQL5 dashboard VIEW region (MGX_Risk_Manager.mq5) as C++.

The region between //@@MGX_DB_VIEW_BEGIN and //@@MGX_DB_VIEW_END is written in
a C-like MQL5 subset, so a few mechanical rewrites turn it into C++. This lets
the tests run the real Persian shaper and lets the preview renderer execute the
real drawing code against a recording canvas. Test and preview helper only.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EA_PATH = ROOT / "mt5" / "Experts" / "MGX_Risk_Manager.mq5"

PRELUDE = r'''
#include <string>
#include <vector>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <iostream>
typedef unsigned short ushort;
typedef unsigned int uint;
typedef std::u16string mqlstring;
#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define FW_NORMAL 400
#define FW_BOLD 700
#define TA_LEFT 0
#define TA_RIGHT 2
#define TA_CENTER 6
#define TA_TOP 0
static double MathMax(double a,double b){return a>b?a:b;}
static double MathMin(double a,double b){return a<b?a:b;}
static int MathMax(int a,int b){return a>b?a:b;}
static int MathMin(int a,int b){return a<b?a:b;}
static double MathAbs(double a){return std::fabs(a);}
static double MathPow(double a,double b){return std::pow(a,b);}
static double MathSqrt(double a){return std::sqrt(a);}
static double MathRound(double a){return std::round(a);}
static double MathFloor(double a){return std::floor(a);}
static double MathCeil(double a){return std::ceil(a);}
static double MathArctan2(double y,double x){return std::atan2(y,x);}
static int StringLen(const mqlstring &s){return (int)s.size();}
static ushort StringGetCharacter(const mqlstring &s,int i){return (ushort)s[i];}
static mqlstring ShortArrayToString(const ushort *a,int start,int count){return mqlstring((const char16_t*)a+start,(size_t)count);}
static mqlstring StringSubstr(const mqlstring &s,int start,int len=-1){if(start>=(int)s.size())return u"";return len<0?s.substr(start):s.substr(start,len);}
static int StringFind(const mqlstring &s,const mqlstring &f){size_t p=s.find(f);return p==mqlstring::npos?-1:(int)p;}
static mqlstring IntegerToString(long v){std::string a=std::to_string(v);return mqlstring(a.begin(),a.end());}
static mqlstring DoubleToString(double v,int d){char b[64];std::snprintf(b,sizeof b,"%.*f",d,v);std::string a(b);return mqlstring(a.begin(),a.end());}
static void dump_text(const mqlstring &s){for(size_t i=0;i<s.size();i++){std::printf("%s%04x",i?" ":"",(unsigned)s[i]);}}
static double (*mgxAdvHook)(char16_t,const std::string&,bool)=nullptr;
struct CCanvas {
  int w=0,h=0; std::vector<uint> px; mqlstring font; int size=12; uint flags=0; FILE *ops=nullptr;
  void Create(int W,int H){w=W;h=H;px.assign((size_t)W*H,0);}
  void Erase(uint c){std::fill(px.begin(),px.end(),c);}
  void FillRectangle(int x1,int y1,int x2,int y2,uint c){if(x1>x2)std::swap(x1,x2);if(y1>y2)std::swap(y1,y2);for(int y=std::max(0,y1);y<=std::min(h-1,y2);y++)for(int x=std::max(0,x1);x<=std::min(w-1,x2);x++)px[(size_t)y*w+x]=c;}
  uint PixelGet(int x,int y){if(x<0||y<0||x>=w||y>=h)return 0;return px[(size_t)y*w+x];}
  void PixelSet(int x,int y,uint c){if(x<0||y<0||x>=w||y>=h)return;px[(size_t)y*w+x]=c;}
  bool FontSet(const mqlstring &n,int s,uint f,uint a){font=n;size=s;flags=f;(void)a;return true;}
  // Width: real advances when the preview installs mgxAdvHook, otherwise a rough estimate.
  int TextWidth(const mqlstring &t){
    std::string f(font.begin(),font.end());
    double ratio=f.find("Vazirmatn")!=std::string::npos?1.709:(f.find("Segoe")!=std::string::npos?1.331:1.207);
    double em=size/ratio, w=0;
    for(char16_t c:t){
      if(mgxAdvHook){w+=mgxAdvHook(c,f,flags>=700)*em;continue;}
      double k=0.54;if((c>=0x0600&&c<=0x06FF)||(c>=0xFB50&&c<=0xFEFF))k=0.50;else if(c==' ')k=0.28;else if(c>='0'&&c<='9')k=0.56;else if(c>='A'&&c<='Z')k=0.64;else if(c=='.'||c==','||c==':'||c=='|'||c=='/')k=0.3;
      w+=k*em;}
    if(!mgxAdvHook&&flags>=700)w*=1.07;
    return (int)(w+0.5);}
  void TextOut(int x,int y,const mqlstring &t,uint c,uint align){if(!ops)return;std::string f(font.begin(),font.end());std::fprintf(ops,"T\t%d\t%d\t%u\t%d\t%u\t%08x\t%s\t",x,y,align,size,flags,c,f.c_str());for(size_t i=0;i<t.size();i++)std::fprintf(ops,"%s%04x",i?" ":"",(unsigned)t[i]);std::fprintf(ops,"\n");}
};
'''


def view_source() -> str:
    text = EA_PATH.read_text(encoding="utf-8")
    start = text.index("//@@MGX_DB_VIEW_BEGIN")
    end = text.index("//@@MGX_DB_VIEW_END")
    return text[start:end]


def to_cpp(src: str) -> str:
    out = re.sub(r'"((?:[^"\\\n]|\\.)*)"', r'u"\1"', src)
    out = re.sub(r"\bstring\b", "mqlstring", out)
    out = re.sub(r"(const\s+)?(\w+)\s*&(\w+)\[\]", lambda m: "%s%s *%s" % (m.group(1) or "", m.group(2), m.group(3)), out)
    return out


def find_compiler() -> list[str] | None:
    for name in ("g++", "clang++", "c++"):
        path = shutil.which(name)
        if path:
            return [path]
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "c++"]
    except ImportError:
        return None


def build(main_code: str, workdir: Path) -> Path:
    compiler = find_compiler()
    if compiler is None:
        raise RuntimeError("no C++ compiler")
    cpp = workdir / "mgx_view.cpp"
    cpp.write_text(PRELUDE + to_cpp(view_source()) + "\n" + main_code, encoding="utf-8")
    exe = workdir / "mgx_view"
    subprocess.run(compiler + ["-std=c++17", "-O1", "-w", str(cpp), "-o", str(exe)], check=True,
                   capture_output=True, text=True)
    return exe


SHAPER_MAIN = r'''
int main(){
  std::string line;
  while(std::getline(std::cin,line)){
    // line: "<flags> <hex codepoints...>" flags bit0 persian digits, bit1 reorder
    int flags=0; mqlstring s; size_t p=0; flags=std::stoi(line.substr(0,line.find(' ')));
    p=line.find(' '); while(p!=std::string::npos && p+1<line.size()){size_t q=line.find(' ',p+1); std::string h=line.substr(p+1,q==std::string::npos?std::string::npos:q-p-1); if(!h.empty()) s.push_back((char16_t)std::stoul(h,nullptr,16)); p=q;}
    mgxDbRtlReorder=(flags&2)!=0;
    dump_text(MGXFaVisual(s,(flags&1)!=0)); std::printf("\n");
  }
  return 0;
}
'''


class Shaper:
    """Runs the EA's own MGXFaVisual() compiled as C++."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.exe = build(SHAPER_MAIN, Path(self._tmp.name))

    def visual(self, texts: list[str], persian_digits: bool = False, reorder: bool = True) -> list[str]:
        flags = (1 if persian_digits else 0) | (2 if reorder else 0)
        lines = ["%d %s" % (flags, " ".join("%04x" % ord(c) for c in t)) for t in texts]
        res = subprocess.run([str(self.exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True)
        out = []
        for row in res.stdout.splitlines():
            out.append("".join(chr(int(h, 16)) for h in row.split()) if row.strip() else "")
        return out

    def close(self) -> None:
        self._tmp.cleanup()

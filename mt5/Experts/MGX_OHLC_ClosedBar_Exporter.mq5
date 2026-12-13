//+------------------------------------------------------------------+
//| MGX read-only closed OHLC exporter - schema v2                    |
//| Operator-labelled broker/terminal identity; no account IDs/orders |
//+------------------------------------------------------------------+
#property strict
#property version   "2.00"
#property description "MGX local closed-bar OHLC exporter; research-only schema v2."

input group "01 - Operator identity (labels are not cryptographic proof)"
input string InpBrokerServerId="";
input string InpTerminalInstanceId="";

input group "02 - Instrument scope"
input bool InpMarketWatchOnly=true;
input bool InpChartSymbol=true;
input bool InpOnlyForexSymbols=true;

input group "03 - Timeframes"
input bool InpM5=true;
input bool InpM15=true;
input bool InpM30=true;
input bool InpH1=true;
input bool InpH4=true;
input bool InpD1=true;
input bool InpW1=true;

input group "04 - UTC offset evidence (operator supplied)"
input int InpServerUtcOffsetSeconds=0;
input string InpOffsetEvidenceRef="";
input string InpOffsetVerifiedAtUtc="";
input string InpOffsetValidFromUtc="";
input string InpOffsetValidUntilUtc="";

input group "05 - Export"
input int InpBarsPerSeries=300;
input int InpPollSeconds=5;
input string InpOutputFile="MGX/market_data/closed_ohlc_v2.csv";

int g_file=INVALID_HANDLE;
string g_symbols[];
ENUM_TIMEFRAMES g_timeframes[];
string g_last_keys[];
datetime g_last_times[];
datetime g_offset_verified=0;
datetime g_offset_from=0;
datetime g_offset_until=0;
bool g_write_failed=false;

bool ParseUtcInput(const string value,datetime &parsed)
  {
   if(StringLen(value)!=20 || StringSubstr(value,10,1)!="T" ||
      StringSubstr(value,19,1)!="Z") return(false);
   string normalized=value;
   StringReplace(normalized,"-",".");
   StringReplace(normalized,"T"," ");
   StringReplace(normalized,"Z","");
   parsed=StringToTime(normalized);
   return(parsed>0);
  }

bool IsSafeIdentityToken(const string value,const int min_length,const int max_length)
  {
   int length=StringLen(value);
   if(length<min_length || length>max_length) return(false);
   for(int i=0;i<length;i++)
     {
      ushort ch=StringGetCharacter(value,i);
      bool alpha_numeric=(ch>='A' && ch<='Z') ||
                         (ch>='a' && ch<='z') ||
                         (ch>='0' && ch<='9');
      bool punctuation=(ch=='.' || ch=='_' || ch==':' || ch=='-');
      if(!alpha_numeric && !punctuation) return(false);
      if(i==0 && !alpha_numeric) return(false);
     }
   return(true);
  }

bool IsForexSymbol(const string symbol)
  {
   long mode=0;
   if(!SymbolInfoInteger(symbol,SYMBOL_TRADE_CALC_MODE,mode))
      return(false);
   return(mode==SYMBOL_CALC_MODE_FOREX || mode==SYMBOL_CALC_MODE_FOREX_NO_LEVERAGE);
  }

bool AddSymbol(const string symbol)
  {
   if(symbol=="") return(false);
   if(InpOnlyForexSymbols && !IsForexSymbol(symbol)) return(false);
   for(int i=0;i<ArraySize(g_symbols);i++)
      if(g_symbols[i]==symbol) return(true);
   int n=ArraySize(g_symbols);
   if(ArrayResize(g_symbols,n+1)!=n+1) return(false);
   g_symbols[n]=symbol;
   return(true);
  }

void AddTimeframe(const ENUM_TIMEFRAMES tf)
  {
   int n=ArraySize(g_timeframes);
   if(ArrayResize(g_timeframes,n+1)==n+1) g_timeframes[n]=tf;
  }

string TimeframeName(const ENUM_TIMEFRAMES tf)
  {
   switch(tf)
     {
      case PERIOD_M5: return("M5");
      case PERIOD_M15: return("M15");
      case PERIOD_M30: return("M30");
      case PERIOD_H1: return("H1");
      case PERIOD_H4: return("H4");
      case PERIOD_D1: return("D1");
      case PERIOD_W1: return("W1");
     }
   return("");
  }

string UtcTimestamp(const datetime value)
  {
   string s=TimeToString(value,TIME_DATE|TIME_SECONDS);
   StringReplace(s,".","-");
   StringReplace(s," ","T");
   return(s+"Z");
  }

string SeriesKey(const string symbol,const ENUM_TIMEFRAMES tf)
  {
   return(symbol+"|"+TimeframeName(tf));
  }

int LastIndex(const string key)
  {
   for(int i=0;i<ArraySize(g_last_keys);i++)
      if(g_last_keys[i]==key) return(i);
   return(-1);
  }

bool HeaderMatches()
  {
   int h=FileOpen(InpOutputFile,FILE_READ|FILE_CSV|FILE_ANSI,',');
   if(h==INVALID_HANDLE) return(false);
   string expected[]={"schema_version","source","broker_server_id","terminal_instance_id",
      "symbol","timeframe","bar_open_utc","server_utc_offset_seconds","offset_evidence_ref",
      "offset_verified_at_utc","offset_valid_from_utc","offset_valid_until_utc",
      "open","high","low","close","tick_volume","volume_kind","bar_closed","captured_at_utc"};
   bool ok=true;
   for(int i=0;i<ArraySize(expected);i++)
     {
      if(FileIsEnding(h) || FileReadString(h)!=expected[i]) { ok=false; break; }
     }
   if(ok && !FileIsLineEnding(h)) ok=false;
   FileClose(h);
   return(ok);
  }

bool OpenOutput()
  {
   if(g_file!=INVALID_HANDLE) return(true);
   FolderCreate("MGX");
   FolderCreate("MGX/market_data");
   g_file=FileOpen(InpOutputFile,FILE_READ|FILE_WRITE|FILE_CSV|FILE_SHARE_READ|FILE_ANSI,',');
   if(g_file==INVALID_HANDLE)
     {
      Print("MGX OHLC exporter: cannot open CSV. Error=",GetLastError());
      return(false);
     }
   if(FileSize(g_file)==0)
     {
      uint n=FileWrite(g_file,"schema_version","source","broker_server_id","terminal_instance_id",
         "symbol","timeframe","bar_open_utc","server_utc_offset_seconds","offset_evidence_ref",
         "offset_verified_at_utc","offset_valid_from_utc","offset_valid_until_utc",
         "open","high","low","close","tick_volume","volume_kind","bar_closed","captured_at_utc");
      if(n==0)
        {
         int e=GetLastError(); FileClose(g_file); g_file=INVALID_HANDLE;
         Print("MGX OHLC exporter: header write failed. Error=",e); return(false);
        }
      FileFlush(g_file);
     }
   else if(!HeaderMatches())
     {
      FileClose(g_file); g_file=INVALID_HANDLE;
      Print("MGX OHLC exporter: incompatible existing file (including v1); refusing append. Use a new v2 file.");
      return(false);
     }
   FileSeek(g_file,0,SEEK_END);
   return(true);
  }

void CaptureSeries(const string symbol,const ENUM_TIMEFRAMES tf)
  {
   if(g_write_failed || !OpenOutput()) return;
   MqlRates rates[];
   ArraySetAsSeries(rates,false);
   int copied=CopyRates(symbol,tf,1,InpBarsPerSeries,rates);
   if(copied<=0) return;
   string key=SeriesKey(symbol,tf);
   int index=LastIndex(key);
   datetime last=(index<0 ? 0 : g_last_times[index]);
   datetime captured=TimeGMT();
   if(captured<=0 || g_offset_verified>captured) return;

   int digits=(int)SymbolInfoInteger(symbol,SYMBOL_DIGITS);
   for(int i=0;i<copied;i++)
     {
      datetime bar_time=rates[i].time;
      if(bar_time<=last) continue;
      if(bar_time<=0 || rates[i].open<=0 || rates[i].high<=0 ||
         rates[i].low<=0 || rates[i].close<=0 ||
         rates[i].high<MathMax(rates[i].open,MathMax(rates[i].close,rates[i].low)) ||
         rates[i].low>MathMin(rates[i].open,MathMin(rates[i].close,rates[i].high)))
         continue;
      datetime utc_bar=bar_time-InpServerUtcOffsetSeconds;
      if(utc_bar<g_offset_from || utc_bar>=g_offset_until) continue;
      uint n=FileWrite(g_file,"2","MT5_TERMINAL",InpBrokerServerId,InpTerminalInstanceId,
         symbol,TimeframeName(tf),UtcTimestamp(utc_bar),(string)InpServerUtcOffsetSeconds,
         InpOffsetEvidenceRef,UtcTimestamp(g_offset_verified),UtcTimestamp(g_offset_from),
         UtcTimestamp(g_offset_until),DoubleToString(rates[i].open,digits),
         DoubleToString(rates[i].high,digits),DoubleToString(rates[i].low,digits),
         DoubleToString(rates[i].close,digits),(string)rates[i].tick_volume,
         "BROKER_TICK","true",UtcTimestamp(captured));
      if(n==0)
        {
         g_write_failed=true;
         Print("MGX OHLC exporter: write failed for ",symbol," ",TimeframeName(tf),
               ". Error=",GetLastError());
         return;
        }
      last=bar_time;
     }
   if(index<0)
     {
      index=ArraySize(g_last_keys);
      if(ArrayResize(g_last_keys,index+1)!=index+1 ||
         ArrayResize(g_last_times,index+1)!=index+1) return;
      g_last_keys[index]=key;
     }
   g_last_times[index]=last;
  }

void CaptureAll()
  {
   for(int s=0;s<ArraySize(g_symbols);s++)
      for(int t=0;t<ArraySize(g_timeframes);t++)
         CaptureSeries(g_symbols[s],g_timeframes[t]);
   if(g_file!=INVALID_HANDLE) FileFlush(g_file);
  }

int OnInit()
  {
   if(!IsSafeIdentityToken(InpBrokerServerId,2,96) ||
      !IsSafeIdentityToken(InpTerminalInstanceId,8,96) ||
      !IsSafeIdentityToken(InpOffsetEvidenceRef,1,512) ||
      !ParseUtcInput(InpOffsetVerifiedAtUtc,g_offset_verified) ||
      !ParseUtcInput(InpOffsetValidFromUtc,g_offset_from) ||
      !ParseUtcInput(InpOffsetValidUntilUtc,g_offset_until) ||
      g_offset_from>=g_offset_until || InpServerUtcOffsetSeconds < -50400 ||
      InpServerUtcOffsetSeconds > 50400 || InpBarsPerSeries<5 ||
      InpBarsPerSeries>5000 || InpPollSeconds<1 || InpPollSeconds>3600)
     {
      Print("MGX OHLC exporter: broker/terminal identity and valid offset evidence are mandatory.");
      return(INIT_PARAMETERS_INCORRECT);
     }
   if(InpM5) AddTimeframe(PERIOD_M5);
   if(InpM15) AddTimeframe(PERIOD_M15);
   if(InpM30) AddTimeframe(PERIOD_M30);
   if(InpH1) AddTimeframe(PERIOD_H1);
   if(InpH4) AddTimeframe(PERIOD_H4);
   if(InpD1) AddTimeframe(PERIOD_D1);
   if(InpW1) AddTimeframe(PERIOD_W1);
   if(ArraySize(g_timeframes)==0) return(INIT_PARAMETERS_INCORRECT);

   if(InpChartSymbol) AddSymbol(_Symbol);
   if(InpMarketWatchOnly)
     {
      int total=SymbolsTotal(true);
      for(int i=0;i<total;i++) AddSymbol(SymbolName(i,true));
     }
   if(ArraySize(g_symbols)==0) return(INIT_FAILED);
   if(!OpenOutput()) return(INIT_FAILED);
   if(!EventSetTimer(InpPollSeconds)) return(INIT_FAILED);
   Print("MGX schema v2 exporter started. Identity labels are operator assertions, not authenticated identity.",
      " Symbols=",ArraySize(g_symbols)," timeframes=",ArraySize(g_timeframes),
      ". No account identifiers or order functions are used.");
   CaptureAll();
   return(INIT_SUCCEEDED);
  }

void OnTimer()
  {
   if(g_write_failed)
     {
      if(g_file!=INVALID_HANDLE) { FileFlush(g_file); FileClose(g_file); g_file=INVALID_HANDLE; }
      if(!OpenOutput()) return;
      g_write_failed=false;
      Print("MGX OHLC exporter: output handle recovered; resuming.");
     }
   CaptureAll();
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(g_file!=INVALID_HANDLE) { FileFlush(g_file); FileClose(g_file); g_file=INVALID_HANDLE; }
   Print("MGX schema v2 closed OHLC exporter stopped. Reason=",reason);
  }

//+------------------------------------------------------------------+
//| MGX TITAN read-only FX market-data collector                      |
//| Captures the chart symbol OnTick and samples selected FX symbols  |
//| from Market Watch on a timer. It never sends or modifies orders.  |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#property description "MGX TITAN read-only local MT5 FX quote collector."

input group "01 - Collection scope"
input bool InpCollectMarketWatchFXSymbols=true;
input bool InpCollectChartSymbol=true;
input bool InpOnlyForexSymbols=true;

input group "02 - Sampling and storage"
input int InpPollMilliseconds=250; // Other Market Watch symbols are sampled, not full tick tape.
input string InpOutputFile="MGX/market_data/quotes.csv";
input int InpFlushEveryRecords=10;

int g_file=INVALID_HANDLE;
string g_symbols[];
string g_last_signatures[];
int g_records_since_flush=0;
bool g_write_failed=false;

bool IsForexSymbol(const string symbol)
  {
   long mode=0;
   if(!SymbolInfoInteger(symbol,SYMBOL_TRADE_CALC_MODE,mode))
      return(false);
   return(mode==SYMBOL_CALC_MODE_FOREX ||
          mode==SYMBOL_CALC_MODE_FOREX_NO_LEVERAGE);
  }

int FindSymbolIndex(const string symbol)
  {
   for(int i=0;i<ArraySize(g_symbols);i++)
      if(g_symbols[i]==symbol)
         return(i);
   return(-1);
  }

bool AddSymbol(const string symbol)
  {
   if(symbol=="")
      return(false);
   if(InpOnlyForexSymbols && !IsForexSymbol(symbol))
      return(false);
   if(FindSymbolIndex(symbol)>=0)
      return(true);

   int n=ArraySize(g_symbols);
   if(ArrayResize(g_symbols,n+1)!=n+1)
      return(false);
   if(ArrayResize(g_last_signatures,n+1)!=n+1)
     {
      ArrayResize(g_symbols,n);
      return(false);
     }
   g_symbols[n]=symbol;
   g_last_signatures[n]="";
   return(true);
  }

bool ExistingHeaderMatches()
  {
   int reader=FileOpen(InpOutputFile,FILE_READ|FILE_CSV|FILE_ANSI,',');
   if(reader==INVALID_HANDLE)
      return(false);

   string expected[]=
     {
      "schema_version","source","symbol","calc_mode","source_time_msc",
      "server_utc_offset_seconds","received_utc","bid","ask","last","volume","volume_real","flags",
      "digits","point","tick_size","quality","capture_mode"
     };
   bool matches=true;
   for(int i=0;i<ArraySize(expected);i++)
     {
      if(FileIsEnding(reader) || FileReadString(reader)!=expected[i])
        {
         matches=false;
         break;
        }
     }
   // The schema must match exactly. A valid prefix with extra legacy columns
   // would make every appended 17-field row misalign with the CSV header.
   if(matches && !FileIsLineEnding(reader))
      matches=false;
   FileClose(reader);
   return(matches);
  }

bool OpenOutput()
  {
   if(g_file!=INVALID_HANDLE)
      return(true);

   FolderCreate("MGX");
   FolderCreate("MGX/market_data");
   g_file=FileOpen(InpOutputFile,
                   FILE_READ|FILE_WRITE|FILE_CSV|FILE_SHARE_READ|FILE_ANSI,
                   ',');
   if(g_file==INVALID_HANDLE)
     {
      Print("MGX collector: cannot open output file. Error=",GetLastError());
      return(false);
     }

   if(FileSize(g_file)==0)
     {
      uint headerWritten=FileWrite(g_file,
                "schema_version","source","symbol",
                "calc_mode","source_time_msc","server_utc_offset_seconds","received_utc",
                "bid","ask","last","volume","volume_real","flags",
                "digits","point","tick_size","quality","capture_mode");
      if(headerWritten==0)
        {
         int writeError=GetLastError();
         FileClose(g_file);
         g_file=INVALID_HANDLE;
         Print("MGX collector: CSV header write failed. Error=",writeError);
         return(false);
        }
      FileFlush(g_file);
     }
   else if(!ExistingHeaderMatches())
     {
      FileClose(g_file);
      g_file=INVALID_HANDLE;
      Print("MGX collector: existing CSV header does not match the privacy-minimized schema. Refusing to append; rename the old file or choose a new InpOutputFile.");
      return(false);
     }
   FileSeek(g_file,0,SEEK_END);
   return(true);
  }

string UtcTimestamp(datetime value)
  {
   string timestamp=TimeToString(value,TIME_DATE|TIME_SECONDS);
   StringReplace(timestamp,".","-");
   StringReplace(timestamp," ","T");
   return(timestamp+"Z");
  }

string TickSignature(const MqlTick &tick,const string symbol)
  {
   int digits=(int)SymbolInfoInteger(symbol,SYMBOL_DIGITS);
   return((string)tick.time_msc+"|"+
          DoubleToString(tick.bid,digits)+"|"+
          DoubleToString(tick.ask,digits)+"|"+
          DoubleToString(tick.last,digits)+"|"+
          (string)tick.volume+"|"+
          DoubleToString(tick.volume_real,8)+"|"+
          (string)tick.flags);
  }

void CaptureSymbol(const string symbol,const string capture_mode)
  {
   if(g_write_failed || !OpenOutput())
      return;

   int index=FindSymbolIndex(symbol);
   if(index<0)
     {
      if(!AddSymbol(symbol))
         return;
      index=FindSymbolIndex(symbol);
      if(index<0)
         return;
     }

   MqlTick tick;
   if(!SymbolInfoTick(symbol,tick))
      return;
   if(tick.time_msc<=0)
      return;

   string signature=TickSignature(tick,symbol);
   if(signature==g_last_signatures[index])
      return;

   long calc_mode=0;
   SymbolInfoInteger(symbol,SYMBOL_TRADE_CALC_MODE,calc_mode);
   int digits=(int)SymbolInfoInteger(symbol,SYMBOL_DIGITS);
   double point=SymbolInfoDouble(symbol,SYMBOL_POINT);
   double tick_size=SymbolInfoDouble(symbol,SYMBOL_TRADE_TICK_SIZE);
   string quality=(tick.bid>0.0 && tick.ask>0.0 && tick.ask>=tick.bid)
                  ? "VALID" : "INVALID_QUOTE";

   datetime serverNow=TimeTradeServer();
   datetime utcNow=TimeGMT();
   if(serverNow<=0 || utcNow<=0)
      return;
   long serverUtcOffsetSeconds=(long)(serverNow-utcNow);
   // MqlTick timestamps use broker-server time. Persist the contemporaneous
   // server-to-UTC offset so the importer can normalize each row across DST.
   if(serverUtcOffsetSeconds < -50400 || serverUtcOffsetSeconds > 50400)
      return;

   uint written=FileWrite(g_file,
      "2","MT5_TERMINAL",symbol,
      (string)calc_mode,(string)tick.time_msc,
      (string)serverUtcOffsetSeconds,UtcTimestamp(utcNow),
      DoubleToString(tick.bid,digits),DoubleToString(tick.ask,digits),
      DoubleToString(tick.last,digits),(string)tick.volume,
      DoubleToString(tick.volume_real,8),(string)tick.flags,
      (string)digits,DoubleToString(point,10),DoubleToString(tick_size,10),
      quality,capture_mode);

   if(written==0)
     {
      g_write_failed=true;
      Print("MGX collector: CSV write failed for ",symbol,
            ". Collection paused until the file can be reopened. Error=",GetLastError());
      return;
     }

   g_last_signatures[index]=signature;
   g_records_since_flush++;
   if(g_records_since_flush>=MathMax(1,InpFlushEveryRecords))
     {
      FileFlush(g_file);
      g_records_since_flush=0;
     }
  }

int OnInit()
  {
   if(InpPollMilliseconds<50 || InpPollMilliseconds>5000)
     {
      Print("MGX collector: polling interval must be between 50 and 5000 ms.");
      return(INIT_PARAMETERS_INCORRECT);
     }
   if(!OpenOutput())
      return(INIT_FAILED);

   if(InpCollectChartSymbol)
      AddSymbol(_Symbol);

   if(InpCollectMarketWatchFXSymbols)
     {
      int total=SymbolsTotal(true);
      for(int i=0;i<total;i++)
         AddSymbol(SymbolName(i,true));
     }

   int timer_ms=MathMax(50,MathMin(5000,InpPollMilliseconds));
   if(!EventSetMillisecondTimer(timer_ms))
     {
      Print("MGX collector: timer initialization failed. Error=",GetLastError());
      return(INIT_FAILED);
     }

   Print("MGX read-only collector started. Symbols=",ArraySize(g_symbols),
         ". Output=MQL5/Files/",InpOutputFile);
   return(INIT_SUCCEEDED);
  }

void OnTick()
  {
   if(InpCollectChartSymbol)
     {
      AddSymbol(_Symbol);
      CaptureSymbol(_Symbol,"ON_TICK");
     }
  }

void OnTimer()
  {
   if(g_write_failed)
     {
      if(g_file!=INVALID_HANDLE)
        {
         FileFlush(g_file);
         FileClose(g_file);
         g_file=INVALID_HANDLE;
        }
      if(!OpenOutput())
         return;
      g_write_failed=false;
      g_records_since_flush=0;
      Print("MGX collector: local CSV handle recovered; collection resumed.");
     }

   if(InpCollectMarketWatchFXSymbols)
     {
      int total=SymbolsTotal(true);
      for(int i=0;i<total;i++)
        {
         string symbol=SymbolName(i,true);
         // The chart symbol is captured from OnTick when that mode is enabled.
         // Do not let timer polling consume its shared signature first.
         if(InpCollectChartSymbol && symbol==_Symbol)
            continue;
         if(AddSymbol(symbol))
            CaptureSymbol(symbol,"POLL_LATEST");
        }
     }

  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(g_file!=INVALID_HANDLE)
     {
      FileFlush(g_file);
      FileClose(g_file);
      g_file=INVALID_HANDLE;
     }
   Print("MGX read-only collector stopped. Reason=",reason);
  }

//+------------------------------------------------------------------+
//| MGX MetaTrader 5 Risk Manager EA                                 |
//| Research-first, local-terminal execution only.                   |
//| No VPS, hosted API, domain, remote database or external feed.    |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#property description "MGX MT5 EA: offline research and risk safeguards; execution locked in Stage A."

// Stage A is source/offline only. Enabling broker execution requires a separately reviewed build.
#define MGX_EXECUTION_BUILD_ENABLED false

#include <Trade/Trade.mqh>
#include "MGX_Order_Lifecycle.mqh"

enum ENUM_MGX_LOT_MODE
  {
   MGX_LOT_RISK_PERCENT=0,
   MGX_LOT_FIXED=1
  };

enum ENUM_MGX_ACCOUNT_PROFILE
  {
   MGX_PROFILE_DEMO=0,
   MGX_PROFILE_PROP_CHALLENGE=1,
   MGX_PROFILE_PROP_FUNDED=2,
   MGX_PROFILE_PERSONAL_REAL=3
  };

input group "01 - Trading permissions"
input ENUM_MGX_ACCOUNT_PROFILE InpAccountProfile=MGX_PROFILE_DEMO; // Non-DEMO profiles remain blocked in this build
input bool               InpStartEnabled=false;       // Must be explicitly enabled on chart
input bool               InpEnableAuditLog=true;       // Local CSV event log in MQL5/Files
input bool               InpAllowNewEntries=false;     // Independent second gate
input bool               InpAllowLong=true;
input bool               InpAllowShort=true;
input ulong              InpMagicNumber=63012026;
input int                InpDeviationPoints=20;
input bool               InpManageOnlyThisMagic=true;  // Never manage manual/other-EA positions

input group "02 - Position sizing"
input ENUM_MGX_LOT_MODE  InpLotMode=MGX_LOT_RISK_PERCENT;
input double             InpRiskPercent=0.25;
input double             InpFixedLots=0.01;
input double             InpMaxLots=1.00;
input double             InpMinFreeMarginPercent=30.0;

input group "02A - Verified pre-trade costs (account currency)"
input bool               InpCostAssumptionsVerified=false; // Must be confirmed for this broker/symbol/account
input double             InpRoundTurnCostPerLotAccountCurrency=0.0; // Commission plus broker fees, both sides, per 1 lot
input double             InpSwapReservePerLotAccountCurrency=0.0; // Conservative overnight reserve per 1 lot
input int                InpSlippagePointsPerSide=0; // Adverse entry AND stop-exit allowance

input group "03 - Capital protection"
input double             InpMaxDailyLossPercent=1.0;
input double             InpMaxEquityDrawdownPercent=5.0;
input double             InpMaxAggregateOpenRiskPercent=1.5; // Sum of open SL risk, account currency
input int                InpMaxPositionsPerSymbol=1;
input int                InpMaxTotalPositions=3;          // Across symbols, this EA's Magic Number
input int                InpMaxTradesPerDay=3;            // Account-wide, same Magic Number

input bool               InpStopAfterDailyLoss=true;

input group "04 - Market filters"
input int                InpMaxSpreadPoints=30;
input bool               InpUseTradingSession=false;
input int                InpSessionStartHour=7;        // Broker server time
input int                InpSessionEndHour=20;         // Broker server time

input group "05 - Signal (baseline strategy, not a profit guarantee)"
input ENUM_TIMEFRAMES    InpSignalTimeframe=PERIOD_M15;
input int                InpFastEMA=20;
input int                InpSlowEMA=50;
input int                InpRSIPeriod=14;
input double             InpRSIBuyMin=52.0;
input double             InpRSIBuyMax=70.0;
input double             InpRSISellMin=30.0;
input double             InpRSISellMax=48.0;

input group "06 - Stop loss and take profit"
input int                InpATRPeriod=14;
input double             InpATRStopMultiplier=2.0;
input double             InpRewardRiskRatio=2.0;
input int                InpMinStopPoints=50;

input group "07 - Position management"
input bool               InpUseBreakEven=true;
input double             InpBreakEvenAtR=1.0;
input int                InpBreakEvenOffsetPoints=2;
input bool               InpUseTrailingStop=true;
input double             InpTrailingStartR=1.5;
input double             InpTrailingATRMultiplier=1.5;

CTrade trade;
CMGXOrderLifecycle mgxOrderLifecycle;
int fastHandle=INVALID_HANDLE;
int slowHandle=INVALID_HANDLE;
int rsiHandle=INVALID_HANDLE;
int atrHandle=INVALID_HANDLE;
bool runtimeEnabled=false;
bool mgxCommandChannelWarningReported=false;
bool accountProfileAllowsValidation=false;
bool accountMarginModelValidated=false;
bool dailyLock=false;
bool equityDrawdownLock=false;
bool stateHealthy=true;
bool dailyStateHealthy=true;
datetime lastBarTime=0;
datetime closeConfirmUntil=0;
string buttonToggle="MGX_EA_TOGGLE";
string buttonClose="MGX_EA_CLOSE";
int mgxPanelPage=0;
string mgxPageButtons[8]={"MGX_PAGE_DASH","MGX_PAGE_TECH","MGX_PAGE_FUND","MGX_PAGE_SCAN",
                          "MGX_PAGE_COUNCIL","MGX_PAGE_RISK","MGX_PAGE_POS","MGX_PAGE_LOG"};
string mgxPageLabels[8]={"DASHBOARD","TECHNICAL","FUNDAMENTAL","SCANNER",
                         "COUNCILS","RISK / ACCOUNT","POSITIONS","REPORTS / SETTINGS"};
string gvPrefix="MGX_EA_";
string pauseKey="";
string dailyLockKey="";
string drawdownLockKey="";
string dayRolloverLockKey="";
int currentDayKey=0;
double dayStartEquity=0.0;
double equityPeak=0.0;
bool durableStateLoaded=false;
bool durableSnapshotCacheValid=false;
int durableDayCache=0;
double durableDayEqCache=0.0;
double durablePeakCache=0.0;
bool durableLockCache=false;
bool durableDrawdownLockCache=false;

//+------------------------------------------------------------------+
string RiskStateFileName()
  {
   return("MGX_RiskState_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
          (string)InpMagicNumber+"_"+RiskScopeHash()+".csv");
  }
//+------------------------------------------------------------------+
string RiskStateLockName()
  {
   return("MGX_RiskState_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
          (string)InpMagicNumber+"_"+RiskScopeHash()+".lock");
  }
//+------------------------------------------------------------------+
ulong LegacyRiskStateChecksum(const string payload)
  {
   ulong hash=2166136261;
   for(int i=0;i<StringLen(payload);i++)
      hash=(hash*16777619+(ulong)StringGetCharacter(payload,i))%4294967291;
   return(hash);
  }
//+------------------------------------------------------------------+
string RiskStateChecksum(const string payload)
  {
   uchar data[];
   uchar key[];
   uchar digest[];
   int copied=StringToCharArray(payload,data,0,WHOLE_ARRAY,CP_UTF8);
   if(copied<=1)
      return("");
   if(ArrayResize(data,copied-1)<0)
      return("");
   ArrayResize(key,0);
   int encoded=CryptEncode(CRYPT_HASH_SHA256,data,key,digest);
   if(encoded!=32 || ArraySize(digest)!=32)
      return("");
   string checksum="";
   for(int i=0;i<32;i++)
      checksum+=StringFormat("%02X",(uint)digest[i]);
   return(checksum);
  }
//+------------------------------------------------------------------+
bool ReadRiskSnapshotUnlocked(int &savedDay,double &savedDayEquity,
                              double &savedPeak,bool &savedDailyLock,
                              bool &savedDrawdownLock,bool &legacyFormat)
  {
   string fileName=RiskStateFileName();
   if(!FileIsExist(fileName,FILE_COMMON))
      return(false);
   int handle=FileOpen(fileName,FILE_READ|FILE_CSV|FILE_ANSI|FILE_COMMON,'|');
   if(handle==INVALID_HANDLE)
      return(false);
   if(FileSize(handle)<=0 || FileSize(handle)>1024)
     {
      FileClose(handle);
      return(false);
     }

   string version=FileReadString(handle);
   int fieldCount=0;
   if(version=="MGX_RISK_STATE_V1")
      fieldCount=9;
   else if(version=="MGX_RISK_STATE_V2" || version=="MGX_RISK_STATE_V3")
      fieldCount=10;
   else
     {
      FileClose(handle);
      return(false);
     }

   string fields[];
   ArrayResize(fields,fieldCount);
   fields[0]=version;
   for(int i=1;i<fieldCount;i++)
      fields[i]=FileReadString(handle);
   bool exactRecord=FileIsEnding(handle);
   FileClose(handle);
   if(!exactRecord ||
      fields[1]!=(string)AccountInfoInteger(ACCOUNT_LOGIN) ||
      fields[2]!=(string)InpMagicNumber || fields[3]!=RiskScopeHash())
      return(false);

   legacyFormat=(version=="MGX_RISK_STATE_V1");
   string payload=fields[0]+"|"+fields[1]+"|"+fields[2]+"|"+fields[3]+"|"+
                  fields[4]+"|"+fields[5]+"|"+fields[6]+"|"+fields[7];
   int checksumIndex=8;
   if(!legacyFormat)
     {
      payload=payload+"|"+fields[8];
      checksumIndex=9;
     }
   if(version=="MGX_RISK_STATE_V3")
     {
      string expectedChecksum=RiskStateChecksum(payload);
      if(expectedChecksum=="" || fields[checksumIndex]!=expectedChecksum)
         return(false);
     }
   else if(StringToInteger(fields[checksumIndex])!=(long)LegacyRiskStateChecksum(payload))
      return(false);

   double savedDayValue=StringToDouble(fields[4]);
   savedDayEquity=StringToDouble(fields[5]);
   savedPeak=StringToDouble(fields[6]);
   if(!IsValidRiskDayValue(savedDayValue) ||
      !MathIsValidNumber(savedDayEquity) || savedDayEquity<=0.0 ||
      !MathIsValidNumber(savedPeak) || savedPeak<=0.0 ||
      (fields[7]!="0" && fields[7]!="1"))
      return(false);

   savedDay=(int)savedDayValue;
   savedDailyLock=(fields[7]=="1");
   // V1 did not distinguish daily loss from lifetime drawdown. If its single
   // lock was active, migrate conservatively to a permanent drawdown lock.
   if(legacyFormat)
      savedDrawdownLock=savedDailyLock;
   else
     {
      if(fields[8]!="0" && fields[8]!="1")
         return(false);
      savedDrawdownLock=(fields[8]=="1");
     }
   return(true);
  }
//+------------------------------------------------------------------+
bool WriteRiskSnapshotUnlocked()
  {
   string dayKey=StateKey("DAY");
   string dayEqKey=StateKey("DAY_EQ");
   string peakKey=StateKey("PEAK_EQ");
   if(!GlobalVariableCheck(dayKey) || !GlobalVariableCheck(dayEqKey) ||
      !GlobalVariableCheck(peakKey) || !GlobalVariableCheck(dailyLockKey) ||
      !GlobalVariableCheck(drawdownLockKey))
      return(false);
   double savedDayValue=GlobalVariableGet(dayKey);
   double savedDayEquity=GlobalVariableGet(dayEqKey);
   double savedPeak=GlobalVariableGet(peakKey);
   double savedLockValue=GlobalVariableGet(dailyLockKey);
   double savedDrawdownLockValue=GlobalVariableGet(drawdownLockKey);
   if(!IsValidRiskDayValue(savedDayValue) ||
      !MathIsValidNumber(savedDayEquity) || savedDayEquity<=0.0 ||
      !MathIsValidNumber(savedPeak) || savedPeak<=0.0 ||
      !IsValidDailyLockValue(savedLockValue) ||
      !IsValidDailyLockValue(savedDrawdownLockValue))
      return(false);
   int savedDay=(int)savedDayValue;
   bool savedDailyLock=(savedLockValue==1.0);
   bool savedDrawdownLock=(savedDrawdownLockValue==1.0);

   string payload="MGX_RISK_STATE_V3|"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+
                  "|"+(string)InpMagicNumber+"|"+RiskScopeHash()+"|"+(string)savedDay+
                  "|"+DoubleToString(savedDayEquity,8)+"|"+
                  DoubleToString(savedPeak,8)+"|"+(savedDailyLock ? "1" : "0")+
                  "|"+(savedDrawdownLock ? "1" : "0");
   string checksum=RiskStateChecksum(payload);
   if(checksum=="")
      return(false);
   string tempName=RiskStateFileName()+".tmp";
   FileDelete(tempName,FILE_COMMON);
   int handle=FileOpen(tempName,FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_COMMON,'|');
   if(handle==INVALID_HANDLE)
      return(false);
   uint written=FileWrite(handle,"MGX_RISK_STATE_V3",
                          (string)AccountInfoInteger(ACCOUNT_LOGIN),
                          (string)InpMagicNumber,RiskScopeHash(),(string)savedDay,
                          DoubleToString(savedDayEquity,8),
                          DoubleToString(savedPeak,8),
                          savedDailyLock ? "1" : "0",
                          savedDrawdownLock ? "1" : "0",
                          checksum);
   FileFlush(handle);
   FileClose(handle);
   if(written==0)
     {
      FileDelete(tempName,FILE_COMMON);
      return(false);
     }
   if(!FileMove(tempName,FILE_COMMON,RiskStateFileName(),FILE_COMMON|FILE_REWRITE) ||
      !FileIsExist(RiskStateFileName(),FILE_COMMON))
      return(false);
   durableDayCache=savedDay;
   durableDayEqCache=savedDayEquity;
   durablePeakCache=savedPeak;
   durableLockCache=savedDailyLock;
   durableDrawdownLockCache=savedDrawdownLock;
   durableSnapshotCacheValid=true;
   return(true);
  }
//+------------------------------------------------------------------+
bool LoadOrMigrateRiskSnapshot()
  {
   // No FILE_SHARE flags: the lock file provides exclusive cross-chart access.
   int lockHandle=FileOpen(RiskStateLockName(),FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(lockHandle==INVALID_HANDLE)
      return(false);
   int savedDay=0;
   double savedDayEquity=0.0;
   double savedPeak=0.0;
   bool savedDailyLock=false;
   bool savedDrawdownLock=false;
   bool legacyFormat=false;
   bool exists=FileIsExist(RiskStateFileName(),FILE_COMMON);
   bool ok=false;
   if(exists)
      ok=ReadRiskSnapshotUnlocked(savedDay,savedDayEquity,savedPeak,savedDailyLock,
                                      savedDrawdownLock,legacyFormat);
   else
      ok=false; // Never import unscoped legacy globals into a broker-specific account state.
   if(ok)
     {
      // Merge concurrent chart state before restoring the snapshot. Never let a
      // stale disk snapshot lower a newer peak or clear a same-day loss latch.
      bool merged=legacyFormat;
      string drawdownKey=StateKey("DD_LOCK");
      bool liveDrawdownLockExists=GlobalVariableCheck(drawdownKey);
      if(liveDrawdownLockExists)
        {
         double liveDrawdownLock=GlobalVariableGet(drawdownKey);
         // A malformed or already-set lifetime lock can never be cleared by
         // restoring an older snapshot.
         if(!IsValidDailyLockValue(liveDrawdownLock) || liveDrawdownLock==1.0)
           {
            savedDrawdownLock=true;
            merged=true;
           }
        }
      string dayKey=StateKey("DAY");
      string dayEqKey=StateKey("DAY_EQ");
      string peakKey=StateKey("PEAK_EQ");
      if(GlobalVariableCheck(peakKey))
        {
         double livePeak=GlobalVariableGet(peakKey);
         if(!MathIsValidNumber(livePeak) || livePeak<=0.0)
            ok=false; // A corrupt live peak may hide a higher historical watermark.
         else if(livePeak>savedPeak)
           {
            savedPeak=livePeak;
            merged=true;
           }
        }
      bool liveLockExists=GlobalVariableCheck(dailyLockKey);
      bool liveDayExists=GlobalVariableCheck(dayKey);
      if(!liveDayExists && liveLockExists)
        {
         double unknownDayLock=GlobalVariableGet(dailyLockKey);
         // Missing day context or malformed lock state must never clear a
         // persisted loss latch.
         // Without the day marker, even a zero lock value has no trustworthy
         // same-day context. Preserve safety by latching until a validated
         // rollover establishes the current day.
         savedDailyLock=true;
         merged=true;
        }
      if(liveDayExists)
        {
         double liveDayValue=GlobalVariableGet(dayKey);
         if(!MathIsValidNumber(liveDayValue) || liveDayValue<20000101.0 ||
            liveDayValue>29991231.0 || MathFloor(liveDayValue)!=liveDayValue)
            ok=false;
         else
           {
            int liveDay=(int)liveDayValue;
            if(liveDay>savedDay)
              {
               if(!GlobalVariableCheck(dayEqKey))
                  ok=false;
               else
                 {
                  double liveDayEq=GlobalVariableGet(dayEqKey);
                  if(!MathIsValidNumber(liveDayEq) || liveDayEq<=0.0)
                     ok=false;
                  else
                    {
                     savedDay=liveDay;
                     savedDayEquity=liveDayEq;
                     if(!liveLockExists)
                        savedDailyLock=true;
                     else
                       {
                        double liveLock=GlobalVariableGet(dailyLockKey);
                        // Invalid lock state is treated as locked, never unlocked.
                        savedDailyLock=(!MathIsValidNumber(liveLock) ||
                                        liveLock<0.0 || liveLock>1.0 ||
                                        liveLock>0.5);
                       }
                     merged=true;
                    }
                 }
              }
            else if(liveDay==savedDay)
              {
               if(GlobalVariableCheck(dayEqKey))
                 {
                  double liveDayEq=GlobalVariableGet(dayEqKey);
                  if(!MathIsValidNumber(liveDayEq) || liveDayEq<=0.0)
                     ok=false;
                  else if(liveDayEq>savedDayEquity)
                    {
                     savedDayEquity=liveDayEq;
                     merged=true;
                    }
                 }
               if(!liveLockExists)
                 {
                  if(!savedDailyLock)
                     merged=true;
                  savedDailyLock=true;
                 }
               else
                 {
                  double liveLock=GlobalVariableGet(dailyLockKey);
                  if(!MathIsValidNumber(liveLock) || liveLock<0.0 ||
                     liveLock>1.0 || liveLock>0.5)
                    {
                     if(!savedDailyLock)
                        merged=true;
                     savedDailyLock=true;
                    }
                 }
              }
           }
        }
      if(savedDay<20000101 || savedDay>29991231 ||
         !MathIsValidNumber(savedDayEquity) || savedDayEquity<=0.0 ||
         !MathIsValidNumber(savedPeak) || savedPeak<=0.0)
         ok=false;
      if(ok)
        {
         ok=GlobalVariableSet(dayKey,(double)savedDay)!=0 &&
            GlobalVariableSet(dayEqKey,savedDayEquity)!=0 &&
            GlobalVariableSet(peakKey,savedPeak)!=0 &&
            GlobalVariableSet(dailyLockKey,savedDailyLock ? 1.0 : 0.0)!=0 &&
            GlobalVariableSet(drawdownKey,savedDrawdownLock ? 1.0 : 0.0)!=0;
         if(ok && merged)
            ok=WriteRiskSnapshotUnlocked();
        }
      if(ok)
        {
         durableDayCache=savedDay;
         durableDayEqCache=savedDayEquity;
         durablePeakCache=savedPeak;
         durableLockCache=savedDailyLock;
         durableDrawdownLockCache=savedDrawdownLock;
         equityDrawdownLock=savedDrawdownLock;
         durableSnapshotCacheValid=true;
         durableStateLoaded=true;
        }
     }
   FileClose(lockHandle);
   return(ok);
  }
//+------------------------------------------------------------------+
bool PersistRiskSnapshot()
  {
   int lockHandle=FileOpen(RiskStateLockName(),FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(lockHandle==INVALID_HANDLE)
      return(false);
   bool changed=!durableSnapshotCacheValid;
   string dayKey=StateKey("DAY");
   string dayEqKey=StateKey("DAY_EQ");
   string peakKey=StateKey("PEAK_EQ");
   if(!GlobalVariableCheck(dayKey) || !GlobalVariableCheck(dayEqKey) ||
      !GlobalVariableCheck(peakKey) || !GlobalVariableCheck(dailyLockKey) ||
      !GlobalVariableCheck(drawdownLockKey))
     {
      FileClose(lockHandle);
      return(false);
     }
   int sharedDay=(int)GlobalVariableGet(dayKey);
   double sharedDayEq=GlobalVariableGet(dayEqKey);
   double sharedPeak=GlobalVariableGet(peakKey);
   double sharedLockValue=GlobalVariableGet(dailyLockKey);
   double sharedDrawdownLockValue=GlobalVariableGet(drawdownLockKey);
   if(!IsValidDailyLockValue(sharedLockValue) ||
      !IsValidDailyLockValue(sharedDrawdownLockValue))
     {
      FileClose(lockHandle);
      return(false);
     }
   bool sharedLock=(sharedLockValue==1.0);
   bool sharedDrawdownLock=(sharedDrawdownLockValue==1.0);
   if(!changed)
      changed=(sharedDay!=durableDayCache ||
               MathAbs(sharedDayEq-durableDayEqCache)>0.00000001 ||
               MathAbs(sharedPeak-durablePeakCache)>0.00000001 ||
               sharedLock!=durableLockCache ||
               sharedDrawdownLock!=durableDrawdownLockCache);
   bool ok=true;
   if(changed)
      ok=WriteRiskSnapshotUnlocked();
   FileClose(lockHandle);
   return(ok);
  }

//+------------------------------------------------------------------+
string RiskScopeHash()
  {
   string identity=(string)AccountInfoInteger(ACCOUNT_LOGIN)+"|"+
                   (string)InpMagicNumber+"|"+AccountInfoString(ACCOUNT_SERVER)+"|"+
                   AccountInfoString(ACCOUNT_CURRENCY);
   ulong hashA=2166136261;
   ulong hashB=2246822519;
   for(int i=0;i<StringLen(identity);i++)
     {
      ulong ch=(ulong)StringGetCharacter(identity,i);
      hashA=(hashA*16777619+ch)%4294967291;
      hashB=(hashB*3266489917+ch)%4294967279;
     }
   return((string)hashA+"_"+(string)hashB);
  }
//+------------------------------------------------------------------+
string SymbolStateHash()
  {
   string identity=_Symbol+"|"+EnumToString(InpSignalTimeframe);
   ulong hash=2166136261;
   for(int i=0;i<StringLen(identity);i++)
      hash=(hash*16777619+(ulong)StringGetCharacter(identity,i))%4294967291;
   return((string)hash);
  }
//+------------------------------------------------------------------+
string SymbolStateKey(string suffix)
  {
   // Keep every terminal Global Variable name comfortably below MT5's 63-char limit.
   return(gvPrefix+RiskScopeHash()+"_S"+SymbolStateHash()+"_"+suffix);
  }
//+------------------------------------------------------------------+
string PositionRiskKey(ulong identifier)
  {
   return(gvPrefix+RiskScopeHash()+"_R_"+(string)identifier);
  }
//+------------------------------------------------------------------+
void AuditEvent(string eventName,string details)
  {
   if(!InpEnableAuditLog)
      return;
   string fileName="MGX_Audit_"+(string)InpMagicNumber+"_"+_Symbol+"_"+EnumToString(InpSignalTimeframe)+".csv";
   int handle=FileOpen(fileName,FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_SHARE_READ|FILE_SHARE_WRITE,',');
   if(handle==INVALID_HANDLE)
     {
      PrintFormat("MGX: audit log open failed, error=%d",GetLastError());
      return;
     }
   if(FileSize(handle)==0)
      FileWrite(handle,"time_server","symbol","magic","event","details");
   FileSeek(handle,0,SEEK_END);
   FileWrite(handle,TimeToString(TimeCurrent(),TIME_DATE|TIME_SECONDS),
             _Symbol,(string)InpMagicNumber,eventName,details);
   FileFlush(handle);
   FileClose(handle);
  }
//+------------------------------------------------------------------+
void StoreInitialRiskForDeal(ulong dealTicket)
  {
   // Bind the risk baseline to the exact deal's position identifier. Selecting
   // the newest chart position is ambiguous when two hedged entries share a
   // millisecond timestamp or a netting position already exists.
   if(dealTicket==0)
     {
      stateHealthy=false;
      AuditEvent("DEAL_HISTORY_UNAVAILABLE","Order accepted without a selectable deal ticket; R-based management remains fail-closed");
      return;
     }
   if(!HistoryDealSelect(dealTicket))
     {
      stateHealthy=false;
      AuditEvent("DEAL_HISTORY_UNAVAILABLE","Accepted deal history is not selectable; R-based management remains fail-closed");
      return;
     }

   if((ulong)HistoryDealGetInteger(dealTicket,DEAL_MAGIC)!=InpMagicNumber ||
      HistoryDealGetString(dealTicket,DEAL_SYMBOL)!=_Symbol)
      return;

   ulong positionIdentifier=(ulong)HistoryDealGetInteger(dealTicket,DEAL_POSITION_ID);
   if(positionIdentifier==0)
      return;

   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      if((ulong)PositionGetInteger(POSITION_IDENTIFIER)!=positionIdentifier)
         continue;

      string key=PositionRiskKey(positionIdentifier);
      if(GlobalVariableCheck(key))
         return; // Preserve valid baselines and the missing-baseline sentinel.

      double actualOpen=PositionGetDouble(POSITION_PRICE_OPEN);
      double actualSL=PositionGetDouble(POSITION_SL);
      if(actualSL<=0.0)
        {
         stateHealthy=false;
         AuditEvent("INITIAL_RISK_UNAVAILABLE","Position has no stop loss; initial R baseline not stored");
         return;
        }

      double actualRisk=MathAbs(actualOpen-actualSL);
      if(!MathIsValidNumber(actualRisk) || actualRisk<=0.0 ||
         GlobalVariableSet(key,actualRisk)==0)
        {
         stateHealthy=false;
         AuditEvent("STATE_WRITE_FAILED","Could not persist initial position risk for deal");
        }
      return;
     }
   // The position may not be visible yet for an asynchronous broker response.
   // The exact position/deal transaction callback will retry when it appears.
  }
//+------------------------------------------------------------------+
int DayKey(datetime value)
  {
   MqlDateTime dt;
   TimeToStruct(value,dt);
   return(dt.year*10000+dt.mon*100+dt.day);
  }
//+------------------------------------------------------------------+
string StateKey(string suffix)
  {
   return(gvPrefix+RiskScopeHash()+"_"+suffix);
  }
//+------------------------------------------------------------------+
bool UpdateSharedMaximum(const string key,const double value)
  {
   if(!MathIsValidNumber(value) || value<0.0)
      return(false);
   if(!GlobalVariableCheck(key) && GlobalVariableSet(key,value)==0)
      return(false);
   for(int attempt=0;attempt<20;attempt++)
     {
      double current=GlobalVariableGet(key);
      if(current>=value)
         return(true);
      if(GlobalVariableSetOnCondition(key,value,current))
         return(true);
     }
   return(false);
  }
//+------------------------------------------------------------------+
bool IsValidRiskDayValue(const double value)
  {
   if(!MathIsValidNumber(value) || value<20000101.0 ||
      value>29991231.0 || MathFloor(value)!=value)
      return(false);
   int dayKey=(int)value;
   int year=dayKey/10000;
   int month=(dayKey/100)%100;
   int day=dayKey%100;
   if(month<1 || month>12 || day<1 || day>31)
      return(false);
   MqlDateTime parts;
   parts.year=year;
   parts.mon=month;
   parts.day=day;
   parts.hour=0;
   parts.min=0;
   parts.sec=0;
   datetime stamp=StructToTime(parts);
   MqlDateTime normalized;
   if(stamp<=0 || !TimeToStruct(stamp,normalized))
      return(false);
   return(normalized.year==year && normalized.mon==month &&
          normalized.day==day);
  }
//+------------------------------------------------------------------+
bool IsValidDailyLockValue(const double value)
  {
   return(MathIsValidNumber(value) && (value==0.0 || value==1.0));
  }
//+------------------------------------------------------------------+
bool EnsureDailyState(const int today,const double equity)
  {
   if(!IsValidRiskDayValue((double)today) ||
      !MathIsValidNumber(equity) || equity<=0.0)
      return(false);

   string dayKey=StateKey("DAY");
   string dayEqKey=StateKey("DAY_EQ");
   string peakKey=StateKey("PEAK_EQ");
   bool hasDayKey=GlobalVariableCheck(dayKey);
   bool hasDayEqKey=GlobalVariableCheck(dayEqKey);
   bool hasPeakKey=GlobalVariableCheck(peakKey);
   bool hasDailyLockKey=GlobalVariableCheck(dailyLockKey);

   // Existing state is never silently rebuilt from current equity. A missing
   // component could hide a historical peak or a previously latched loss.
   if(hasDayKey)
     {
      double storedDayValue=GlobalVariableGet(dayKey);
      if(!IsValidRiskDayValue(storedDayValue) ||
         (int)storedDayValue>today ||
         !hasDayEqKey || !hasPeakKey || !hasDailyLockKey)
         return(false);

      double storedDayEquity=GlobalVariableGet(dayEqKey);
      double storedPeak=GlobalVariableGet(peakKey);
      double storedLock=GlobalVariableGet(dailyLockKey);
      if(!MathIsValidNumber(storedDayEquity) || storedDayEquity<=0.0 ||
         !MathIsValidNumber(storedPeak) || storedPeak<=0.0 ||
         !IsValidDailyLockValue(storedLock))
         return(false);

      if((int)storedDayValue==today)
        {
         currentDayKey=today;
         dayStartEquity=storedDayEquity;
         equityPeak=MathMax(equityPeak,storedPeak);
         dailyLock=(storedLock==1.0);
         return(true);
        }
     }
   else if(hasDayEqKey || hasPeakKey || hasDailyLockKey)
      return(false); // Partial state without a day marker is ambiguous.

   // Serialize the once-per-day reset so one chart cannot overwrite another
   // chart's newly-triggered daily lock or establish a different equity base.
   if(!GlobalVariableCheck(dayRolloverLockKey) &&
      GlobalVariableSet(dayRolloverLockKey,0.0)==0)
      return(false);
   double current=GlobalVariableGet(dayRolloverLockKey);
   if(!MathIsValidNumber(current) || current<0.0)
      return(false);
   // Never steal a rollover lock based on elapsed wall-clock time. A paused
   // chart must not resume beside a second chart and overwrite the daily base.
   // A stale non-zero lock is deliberately fail-closed and needs operator review.
   if(current>0.0)
      return(false);
   double token=(double)TimeLocal()+((double)(ChartID()%1000000)/1000000.0);
   if(!MathIsValidNumber(token) || token<=0.0 ||
      !GlobalVariableSetOnCondition(dayRolloverLockKey,token,0.0))
      return(false);

   bool ok=true;
   // Re-read every shared component after acquiring the lease. Another chart
   // may have completed the rollover while this instance was waiting.
   hasDayKey=GlobalVariableCheck(dayKey);
   hasDayEqKey=GlobalVariableCheck(dayEqKey);
   hasPeakKey=GlobalVariableCheck(peakKey);
   hasDailyLockKey=GlobalVariableCheck(dailyLockKey);

   if(hasDayKey)
     {
      double storedDayValue=GlobalVariableGet(dayKey);
      if(!IsValidRiskDayValue(storedDayValue) ||
         (int)storedDayValue>today ||
         !hasDayEqKey || !hasPeakKey || !hasDailyLockKey)
         ok=false;
      else
        {
         double storedDayEquity=GlobalVariableGet(dayEqKey);
         double storedPeak=GlobalVariableGet(peakKey);
         double storedLock=GlobalVariableGet(dailyLockKey);
         if(!MathIsValidNumber(storedDayEquity) || storedDayEquity<=0.0 ||
            !MathIsValidNumber(storedPeak) || storedPeak<=0.0 ||
            !IsValidDailyLockValue(storedLock))
            ok=false;
         else if((int)storedDayValue==today)
           {
            currentDayKey=today;
            dayStartEquity=storedDayEquity;
            equityPeak=MathMax(equityPeak,storedPeak);
            dailyLock=(storedLock==1.0);
           }
         else
           {
            // Forward-only rollover: preserve the historical peak, and only
            // clear the daily latch after validating a strictly older day.
            if(GlobalVariableSet(dayEqKey,equity)==0 ||
               GlobalVariableSet(dailyLockKey,0.0)==0 ||
               GlobalVariableSet(dayKey,(double)today)==0)
               ok=false; // DAY is the commit marker and is written last.
           }
        }
     }
   else
     {
      if(hasDayEqKey || hasPeakKey || hasDailyLockKey)
         ok=false;
      else if(GlobalVariableSet(peakKey,equity)==0 ||
              GlobalVariableSet(dayEqKey,equity)==0 ||
              GlobalVariableSet(dailyLockKey,0.0)==0 ||
              GlobalVariableSet(dayKey,(double)today)==0)
         ok=false; // DAY is the commit marker and is written last.
     }

   if(!GlobalVariableSetOnCondition(dayRolloverLockKey,0.0,token))
      ok=false;
   if(!ok)
      return(false);

   if(!GlobalVariableCheck(dayKey) || !GlobalVariableCheck(dayEqKey) ||
      !GlobalVariableCheck(peakKey) || !GlobalVariableCheck(dailyLockKey))
      return(false);
   double finalDay=GlobalVariableGet(dayKey);
   double finalDayEquity=GlobalVariableGet(dayEqKey);
   double finalPeak=GlobalVariableGet(peakKey);
   double finalLock=GlobalVariableGet(dailyLockKey);
   if(!IsValidRiskDayValue(finalDay) || (int)finalDay!=today ||
      !MathIsValidNumber(finalDayEquity) || finalDayEquity<=0.0 ||
      !MathIsValidNumber(finalPeak) || finalPeak<=0.0 ||
      !IsValidDailyLockValue(finalLock))
      return(false);

   currentDayKey=today;
   dayStartEquity=finalDayEquity;
   equityPeak=MathMax(equityPeak,finalPeak);
   dailyLock=(finalLock==1.0);
   return(true);
  }
//+------------------------------------------------------------------+
bool SaveRiskState()
  {
   bool ok=true;
   if(!GlobalVariableCheck(drawdownLockKey))
      ok=false;
   else
     {
      double sharedDrawdownLock=GlobalVariableGet(drawdownLockKey);
      if(!IsValidDailyLockValue(sharedDrawdownLock))
         ok=false;
      else if(equityDrawdownLock && sharedDrawdownLock==0.0 &&
              !GlobalVariableSetOnCondition(drawdownLockKey,1.0,0.0))
        {
         double afterRace=GlobalVariableGet(drawdownLockKey);
         if(!IsValidDailyLockValue(afterRace) || afterRace!=1.0)
            ok=false;
        }
     }
   if(GlobalVariableSet(StateKey("DAY_EQ"),dayStartEquity)==0) ok=false;
   if(!UpdateSharedMaximum(StateKey("PEAK_EQ"),equityPeak)) ok=false;
   // Daily lock is a one-way latch during the broker-server day. Never write
   // zero from a normal refresh; only the serialized day rollover may reset it.
   if(dailyLock && !GlobalVariableSetOnCondition(dailyLockKey,1.0,0.0) &&
      (!GlobalVariableCheck(dailyLockKey) || GlobalVariableGet(dailyLockKey)<0.5))
      ok=false;
   if(ok && !PersistRiskSnapshot())
      ok=false;
   if(!ok)
     {
      stateHealthy=false;
      Print("MGX: persistent risk-state write failed; new entries disabled.");
     }
   return(ok);
  }
//+------------------------------------------------------------------+
void LoadRiskState()
  {
   datetime brokerNow=TimeCurrent();
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   pauseKey=StateKey("PAUSED");
   dailyLockKey=StateKey("DAILY_LOCK");
   drawdownLockKey=StateKey("DD_LOCK");
   dayRolloverLockKey=StateKey("DAY_ROLLOVER_LOCK");
   string entryLockKey=StateKey("ENTRY_LOCK");
   if(!GlobalVariableCheck(entryLockKey) && GlobalVariableSet(entryLockKey,0.0)==0)
      stateHealthy=false;
   if(!GlobalVariableCheck(pauseKey) && GlobalVariableSet(pauseKey,1.0)==0)
      stateHealthy=false; // fail-safe: all charts start paused
   if(brokerNow<=0)
     {
      dailyStateHealthy=false;
      AuditEvent("BROKER_TIME_UNAVAILABLE","Risk state initialization blocked until valid broker server time is available");
      return;
     }

   if(StringLen(AccountInfoString(ACCOUNT_SERVER))==0 || !LoadOrMigrateRiskSnapshot())
     {
      dailyStateHealthy=false;
      AuditEvent("DURABLE_RISK_STATE_UNAVAILABLE",
                 "Missing, corrupt, identity-mismatched or busy durable risk snapshot; new entries disabled");
      return;
     }

   if(!GlobalVariableCheck(drawdownLockKey) ||
      !IsValidDailyLockValue(GlobalVariableGet(drawdownLockKey)))
     {
      stateHealthy=false;
      dailyStateHealthy=false;
      AuditEvent("DRAWDOWN_LOCK_STATE_INVALID","Lifetime drawdown lock is missing or malformed; new entries disabled");
      return;
     }
   equityDrawdownLock=(GlobalVariableGet(drawdownLockKey)==1.0);

   dailyStateHealthy=EnsureDailyState(DayKey(brokerNow),equity);
   if(!dailyStateHealthy)
      AuditEvent("DAILY_STATE_INIT_FAILED",
                 "Could not safely initialize shared daily risk state; new entries disabled until a later refresh succeeds");
   string peakKey=StateKey("PEAK_EQ");
   if(GlobalVariableCheck(peakKey))
      equityPeak=MathMax(GlobalVariableGet(peakKey),equity);
   else
     {
      stateHealthy=false;
      AuditEvent("PEAK_EQUITY_STATE_MISSING",
                 "Historical equity peak unavailable; new entries disabled");
     }
   if(stateHealthy && dailyStateHealthy && !SaveRiskState())
      stateHealthy=false;
  }
//+------------------------------------------------------------------+
void RefreshRiskState()
  {
   bool sharedRiskKeysPresent=GlobalVariableCheck(StateKey("DAY")) &&
                              GlobalVariableCheck(StateKey("DAY_EQ")) &&
                              GlobalVariableCheck(StateKey("PEAK_EQ")) &&
                              GlobalVariableCheck(dailyLockKey) &&
                              GlobalVariableCheck(drawdownLockKey);
   if(!durableStateLoaded || !sharedRiskKeysPresent)
     {
      if(!LoadOrMigrateRiskSnapshot())
        {
         dailyStateHealthy=false;
         AuditEvent("DURABLE_RISK_STATE_RELOAD_FAILED",
                    "Durable risk snapshot unavailable; new entries remain disabled");
         return;
        }
      dailyStateHealthy=true;
      double recoveredPeak=GlobalVariableGet(StateKey("PEAK_EQ"));
      equityPeak=MathMax(equityPeak,recoveredPeak);
     }
   bool wasLocked=dailyLock;
   datetime brokerNow=TimeCurrent();
   if(brokerNow<=0)
     {
      dailyStateHealthy=false;
      AuditEvent("BROKER_TIME_UNAVAILABLE","Risk refresh blocked; daily rollover cannot use an invalid server timestamp");
      return;
     }
   int today=DayKey(brokerNow);
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!EnsureDailyState(today,equity))
     {
      dailyStateHealthy=false;
      AuditEvent("DAILY_STATE_REFRESH_FAILED","Shared daily rollover or lock state unavailable; new entries disabled until a later refresh succeeds");
      return;
     }
   dailyStateHealthy=true;
   if(!GlobalVariableCheck(drawdownLockKey))
     {
      stateHealthy=false;
      AuditEvent("DRAWDOWN_LOCK_STATE_MISSING","Lifetime drawdown lock key disappeared; new entries disabled");
      return;
     }
   double sharedDrawdownLockValue=GlobalVariableGet(drawdownLockKey);
   if(!IsValidDailyLockValue(sharedDrawdownLockValue))
     {
      stateHealthy=false;
      AuditEvent("DRAWDOWN_LOCK_STATE_INVALID","Lifetime drawdown lock is malformed; new entries disabled");
      return;
     }
   equityDrawdownLock=(sharedDrawdownLockValue==1.0);

   string sharedPeakKey=StateKey("PEAK_EQ");
   if(GlobalVariableCheck(sharedPeakKey))
      equityPeak=MathMax(equityPeak,GlobalVariableGet(sharedPeakKey));
   else
     {
      stateHealthy=false;
      AuditEvent("RISK_STATE_MISSING","Shared equity-peak state unavailable; new entries disabled");
      return;
     }
   if(equity>equityPeak)
      equityPeak=equity;

   if(InpStopAfterDailyLoss && InpMaxDailyLossPercent>0.0 && dayStartEquity>0.0)
     {
      double lossPct=(dayStartEquity-equity)/dayStartEquity*100.0;
      if(lossPct>=InpMaxDailyLossPercent)
         dailyLock=true;
     }
   if(InpMaxEquityDrawdownPercent>0.0 && equityPeak>0.0)
     {
      double ddPct=(equityPeak-equity)/equityPeak*100.0;
      if(ddPct>=InpMaxEquityDrawdownPercent && !equityDrawdownLock)
        {
         if(!GlobalVariableSetOnCondition(drawdownLockKey,1.0,0.0))
           {
            double afterRace=GlobalVariableGet(drawdownLockKey);
            if(!IsValidDailyLockValue(afterRace) || afterRace!=1.0)
              {
               stateHealthy=false;
               AuditEvent("DRAWDOWN_LOCK_WRITE_FAILED","Could not persist lifetime equity drawdown circuit breaker");
               return;
              }
           }
         equityDrawdownLock=true;
         AuditEvent("EQUITY_DRAWDOWN_LOCK","Lifetime peak drawdown threshold reached; permanent lock persisted");
        }
     }

   SaveRiskState();
   // Read the shared latch back so every chart instance converges immediately.
   dailyLock=GlobalVariableCheck(dailyLockKey) && GlobalVariableGet(dailyLockKey)>0.5;
   if(!wasLocked && dailyLock)
      AuditEvent("RISK_LOCK","Daily loss or peak drawdown threshold reached; shared persistent lock activated");
  }
//+------------------------------------------------------------------+
bool IsNewBar()
  {
   datetime t=iTime(_Symbol,InpSignalTimeframe,0);
   if(t<=0)
      return(false);
   string barKey=SymbolStateKey("LAST_BAR");
   if(lastBarTime==0 && GlobalVariableCheck(barKey))
      lastBarTime=(datetime)GlobalVariableGet(barKey);
   if(t<=lastBarTime)
      return(false);
   lastBarTime=t;
   if(GlobalVariableSet(barKey,(double)lastBarTime)==0)
     {
      stateHealthy=false;
      AuditEvent("STATE_WRITE_FAILED","Could not persist processed bar timestamp");
      return(false);
     }
   return(true);
  }
//+------------------------------------------------------------------+
bool ReadValue(int handle,int buffer,int shift,double &value)
  {
   double data[];
   ArraySetAsSeries(data,true);
   if(CopyBuffer(handle,buffer,shift,1,data)!=1)
      return(false);
   value=data[0];
   return(MathIsValidNumber(value));
  }
//+------------------------------------------------------------------+
double NormalizePrice(double price)
  {
   if(!MathIsValidNumber(price) || price<=0.0)
      return(0.0);
   int digits=(int)SymbolInfoInteger(_Symbol,SYMBOL_DIGITS);
   if(digits<0 || digits>8)
      return(0.0);
   double tickSize=SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE);
   if(!MathIsValidNumber(tickSize))
      return(0.0);
   if(tickSize<=0.0)
      tickSize=_Point;
   if(!MathIsValidNumber(tickSize) || tickSize<=0.0)
      return(0.0);
   double normalized=MathRound(price/tickSize)*tickSize;
   if(!MathIsValidNumber(normalized) || normalized<=0.0)
      return(0.0);
   normalized=NormalizeDouble(normalized,digits);
   if(!MathIsValidNumber(normalized) || normalized<=0.0)
      return(0.0);
   return(normalized);
  }
//+------------------------------------------------------------------+
double NormalizeVolume(double volume)
  {
   double minVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double rawMaxVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   double step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   if(!MathIsValidNumber(volume) || volume<=0.0 ||
      !MathIsValidNumber(minVol) || minVol<=0.0 ||
      !MathIsValidNumber(rawMaxVol) || rawMaxVol<=0.0 ||
      !MathIsValidNumber(InpMaxLots) || InpMaxLots<=0.0 ||
      !MathIsValidNumber(step) || step<=0.0)
      return(0.0);
   double maxVol=MathMin(rawMaxVol,InpMaxLots);
   if(!MathIsValidNumber(maxVol) || maxVol<minVol)
      return(0.0);
   volume=MathMin(volume,maxVol);
   volume=MathFloor(volume/step+1e-8)*step;
   if(!MathIsValidNumber(volume) || volume<=0.0)
      return(0.0);
   // Derive decimal precision from the broker's actual volume step.
   // Fixed 2-4 digit rounding can create invalid lots for finer steps.
   int precision=0;
   double scaledStep=step;
   while(precision<8 && MathAbs(scaledStep-MathRound(scaledStep))>1e-8)
     {
      scaledStep*=10.0;
      if(!MathIsValidNumber(scaledStep))
         return(0.0);
      precision++;
     }
   volume=NormalizeDouble(volume,precision);
   if(!MathIsValidNumber(volume) || volume<minVol || volume>maxVol)
      return(0.0);
   return(volume);
  }
//+------------------------------------------------------------------+
bool EstimatePreTradeRiskPerLot(const bool isBuy,const double entryPrice,
                                 const double stopPrice,double &grossStopLoss,
                                 double &slippageCost,double &totalRisk)
  {
   grossStopLoss=0.0;
   slippageCost=0.0;
   totalRisk=0.0;
   if(!InpCostAssumptionsVerified ||
      !MathIsValidNumber(InpRoundTurnCostPerLotAccountCurrency) ||
      !MathIsValidNumber(InpSwapReservePerLotAccountCurrency) ||
      InpRoundTurnCostPerLotAccountCurrency<0.0 ||
      InpSwapReservePerLotAccountCurrency<0.0 ||
      InpSlippagePointsPerSide<0 ||
      !MathIsValidNumber(entryPrice) || entryPrice<=0.0 ||
      !MathIsValidNumber(stopPrice) || stopPrice<=0.0)
     {
      AuditEvent("COST_ASSUMPTIONS_UNVERIFIED",
                 "Pre-trade cost assumptions are not verified or contain invalid values; entry blocked");
      return(false);
     }

   double slipDistance=(double)InpSlippagePointsPerSide*_Point;
   double adverseEntry=isBuy ? entryPrice+slipDistance : entryPrice-slipDistance;
   double adverseStop=isBuy ? stopPrice-slipDistance : stopPrice+slipDistance;
   if(!MathIsValidNumber(adverseEntry) || !MathIsValidNumber(adverseStop) ||
      adverseEntry<=0.0 || adverseStop<=0.0)
      return(false);

   ENUM_ORDER_TYPE orderType=isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double adverseProfit=0.0;
   double baseProfit=0.0;
   if(!OrderCalcProfit(orderType,_Symbol,1.0,adverseEntry,adverseStop,adverseProfit) ||
      !OrderCalcProfit(orderType,_Symbol,1.0,entryPrice,stopPrice,baseProfit) ||
      !MathIsValidNumber(adverseProfit) || !MathIsValidNumber(baseProfit))
     {
      AuditEvent("PRETRADE_COST_CALCULATION_FAILED",
                 "Broker P/L conversion failed for adverse entry/exit prices");
      return(false);
     }
   grossStopLoss=MathAbs(baseProfit);
   slippageCost=MathMax(0.0,MathAbs(adverseProfit)-grossStopLoss);
   totalRisk=MathAbs(adverseProfit)+
             InpRoundTurnCostPerLotAccountCurrency+
             InpSwapReservePerLotAccountCurrency;
   if(!MathIsValidNumber(grossStopLoss) || grossStopLoss<=0.0 ||
      !MathIsValidNumber(slippageCost) || !MathIsValidNumber(totalRisk) ||
      totalRisk<=0.0)
      return(false);
   return(true);
  }
//+------------------------------------------------------------------+
double CalculateLots(bool isBuy,double entryPrice,double stopPrice)
  {
   if(InpLotMode==MGX_LOT_FIXED)
      return(NormalizeVolume(InpFixedLots));

   if(!MathIsValidNumber(InpRiskPercent) || InpRiskPercent<=0.0 ||
      !MathIsValidNumber(entryPrice) || entryPrice<=0.0 ||
      !MathIsValidNumber(stopPrice) || stopPrice<=0.0)
      return(0.0);

   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(equity) || equity<=0.0)
      return(0.0);
   double riskCash=equity*InpRiskPercent/100.0;
   if(!MathIsValidNumber(riskCash) || riskCash<=0.0)
      return(0.0);

   // Position size includes adverse entry/stop slippage, round-turn commission/fees
   // and a configured swap reserve. Unknown cost assumptions fail closed.
   double grossStopLoss=0.0;
   double slippageCost=0.0;
   double lossPerLot=0.0;
   if(!EstimatePreTradeRiskPerLot(isBuy,entryPrice,stopPrice,
                                  grossStopLoss,slippageCost,lossPerLot))
      return(0.0);
   if(!MathIsValidNumber(lossPerLot) || lossPerLot<=0.0)
      return(0.0);
   double requestedLots=riskCash/lossPerLot;
   if(!MathIsValidNumber(requestedLots) || requestedLots<=0.0)
      return(0.0);
   return(NormalizeVolume(requestedLots));
  }
//+------------------------------------------------------------------+
bool SessionAllowed()
  {
   if(!InpUseTradingSession)
      return(true);
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(),dt);
   if(InpSessionStartHour==InpSessionEndHour)
      return(true);
   if(InpSessionStartHour<InpSessionEndHour)
      return(dt.hour>=InpSessionStartHour && dt.hour<InpSessionEndHour);
   return(dt.hour>=InpSessionStartHour || dt.hour<InpSessionEndHour);
  }
//+------------------------------------------------------------------+
bool SpreadAllowed()
  {
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.ask<=0.0 || tick.bid<=0.0 ||
      tick.ask<tick.bid)
      return(false); // Missing, invalid or crossed quotes fail closed.
   double spread=(tick.ask-tick.bid)/_Point;
   return(spread<=InpMaxSpreadPoints);
  }
//+------------------------------------------------------------------+
int CountOwnPositions()
  {
   int count=0;
   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      if(PositionGetString(POSITION_SYMBOL)!=_Symbol)
         continue;
      if(InpManageOnlyThisMagic && (ulong)PositionGetInteger(POSITION_MAGIC)!=InpMagicNumber)
         continue;
      count++;
     }
   return(count);
  }
//+------------------------------------------------------------------+
int CountAccountPositions()
  {
   int count=0;
   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC)!=InpMagicNumber)
         continue;
      count++;
     }
   return(count);
  }
//+------------------------------------------------------------------+
int CountTodayEntries()
  {
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(),dt);
   dt.hour=0; dt.min=0; dt.sec=0;
   datetime from=StructToTime(dt);
   if(!HistorySelect(from,TimeCurrent()))
      return(-1); // Fail closed when account history is unavailable
   int count=0;
   for(int i=0;i<HistoryDealsTotal();i++)
     {
      ulong deal=HistoryDealGetTicket(i);
      if(deal==0)
         continue;
      if((ulong)HistoryDealGetInteger(deal,DEAL_MAGIC)!=InpMagicNumber)
         continue;
      ENUM_DEAL_ENTRY entry=(ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal,DEAL_ENTRY);
      if(entry==DEAL_ENTRY_IN || entry==DEAL_ENTRY_INOUT)
         count++;
     }
   return(count);
  }
//+------------------------------------------------------------------+
bool AggregateOpenRiskAllowed(double additionalRiskCash)
  {
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(equity) || equity<=0.0 ||
      !MathIsValidNumber(additionalRiskCash) || additionalRiskCash<0.0 ||
      !MathIsValidNumber(InpMaxAggregateOpenRiskPercent) ||
      InpMaxAggregateOpenRiskPercent<=0.0)
      return(false);
   double totalRiskCash=0.0;
   // Account-wide protection: include MGX, other EAs and manual positions.
   // If a position changes/disappears during enumeration, fail closed.
   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
        {
         AuditEvent("ACCOUNT_POSITION_SNAPSHOT_UNAVAILABLE",
                    "Could not select an account position while calculating aggregate risk");
         return(false);
        }
      string symbol=PositionGetString(POSITION_SYMBOL);
      double volume=PositionGetDouble(POSITION_VOLUME);
      double openPrice=PositionGetDouble(POSITION_PRICE_OPEN);
      double stopPrice=PositionGetDouble(POSITION_SL);
      if(symbol=="" || !MathIsValidNumber(volume) || volume<=0.0 ||
         !MathIsValidNumber(openPrice) || openPrice<=0.0 ||
         !MathIsValidNumber(stopPrice) || stopPrice<=0.0)
        {
         AuditEvent("ACCOUNT_POSITION_UNPROTECTED",
                    StringFormat("ticket=%I64u symbol=%s missing or invalid risk inputs; all new entries blocked",
                                 ticket,symbol));
         return(false); // Any manual/other-EA/MGX position without a valid SL blocks entries.
        }
      ENUM_POSITION_TYPE positionType=(ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
      ENUM_ORDER_TYPE orderType=positionType==POSITION_TYPE_BUY ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
      double estimatedProfit=0.0;
      if(!OrderCalcProfit(orderType,symbol,volume,openPrice,stopPrice,estimatedProfit) ||
         !MathIsValidNumber(estimatedProfit))
        {
         AuditEvent("ACCOUNT_POSITION_RISK_UNKNOWN",
                    StringFormat("ticket=%I64u symbol=%s OrderCalcProfit failed; all new entries blocked",
                                 ticket,symbol));
         return(false);
        }
      totalRiskCash+=MathMax(0.0,-estimatedProfit);
      if(!MathIsValidNumber(totalRiskCash))
         return(false);
     }
   double riskPercent=(totalRiskCash+additionalRiskCash)/equity*100.0;
   if(!MathIsValidNumber(riskPercent))
      return(false);
   return(riskPercent<InpMaxAggregateOpenRiskPercent);
  }
//+------------------------------------------------------------------+
bool FreeMarginAllowed(ENUM_ORDER_TYPE orderType,double lots,double price)
  {
   if(!MathIsValidNumber(lots) || lots<=0.0 ||
      !MathIsValidNumber(price) || price<=0.0)
      return(false);
   double required=0.0;
   if(!OrderCalcMargin(orderType,_Symbol,lots,price,required))
      return(false);
   double freeMargin=AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(required) || required<0.0 ||
      !MathIsValidNumber(freeMargin) || freeMargin<0.0 ||
      !MathIsValidNumber(equity) || equity<=0.0)
      return(false);
   double requiredReserve=equity*InpMinFreeMarginPercent/100.0;
   if(!MathIsValidNumber(requiredReserve) || requiredReserve<0.0)
      return(false);
   return(freeMargin-required>=requiredReserve);
  }
//+------------------------------------------------------------------+
bool GetSignal(bool &buySignal,bool &sellSignal,double &atrValue)
  {
   buySignal=false;
   sellSignal=false;
   double fast1,fast2,slow1,slow2,rsi;
   if(!ReadValue(fastHandle,0,1,fast1) || !ReadValue(fastHandle,0,2,fast2) ||
      !ReadValue(slowHandle,0,1,slow1) || !ReadValue(slowHandle,0,2,slow2) ||
      !ReadValue(rsiHandle,0,1,rsi) || !ReadValue(atrHandle,0,1,atrValue))
      return(false);
   if(atrValue<=0.0)
      return(false);

   buySignal=(fast2<=slow2 && fast1>slow1 && rsi>=InpRSIBuyMin && rsi<=InpRSIBuyMax);
   sellSignal=(fast2>=slow2 && fast1<slow1 && rsi>=InpRSISellMin && rsi<=InpRSISellMax);
   return(true);
  }
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
string UnknownOrderOutcomeKey()
  {
   return(StateKey("ORDER_OUTCOME_UNKNOWN"));
  }
//+------------------------------------------------------------------+
bool IsDefinitiveOrderRejection(const uint retcode)
  {
   // Only explicit broker rejections are safe to classify as not executed.
   // Any unrecognized response is ambiguous and must block further entries.
   switch(retcode)
     {
      case TRADE_RETCODE_REQUOTE:
      case TRADE_RETCODE_REJECT:
      case TRADE_RETCODE_CANCEL:
      case TRADE_RETCODE_INVALID:
      case TRADE_RETCODE_INVALID_VOLUME:
      case TRADE_RETCODE_INVALID_PRICE:
      case TRADE_RETCODE_INVALID_STOPS:
      case TRADE_RETCODE_TRADE_DISABLED:
      case TRADE_RETCODE_MARKET_CLOSED:
      case TRADE_RETCODE_NO_MONEY:
      case TRADE_RETCODE_PRICE_CHANGED:
      case TRADE_RETCODE_PRICE_OFF:
      case TRADE_RETCODE_INVALID_FILL:
      case TRADE_RETCODE_FROZEN:
         return(true);
     }
   return(false);
  }
//+------------------------------------------------------------------+
string BuildOrderIntentComment(const datetime intentBar)
  {
   // Short correlation token retained in broker order/deal comments.
   return("MGX"+(string)((long)intentBar));
  }
//+------------------------------------------------------------------+
bool ReconcileUnknownOrderEvidence()
  {
   string latchKey=UnknownOrderOutcomeKey();
   if(!GlobalVariableCheck(latchKey))
      return(true);
   double latchTimeValue=GlobalVariableGet(latchKey);
   string intentBarKey=StateKey("UNKNOWN_INTENT_BAR");
   if(!MathIsValidNumber(latchTimeValue) || latchTimeValue<=0.0 ||
      !GlobalVariableCheck(intentBarKey))
     {
      stateHealthy=false;
      AuditEvent("ORDER_RECONCILIATION_INCOMPLETE",
                 "Unknown outcome has no valid persisted correlation token; manual broker-terminal reconciliation required");
      return(false);
     }
   double intentBarValue=GlobalVariableGet(intentBarKey);
   if(!MathIsValidNumber(intentBarValue) || intentBarValue<=0.0 ||
      MathFloor(intentBarValue)!=intentBarValue)
     {
      stateHealthy=false;
      AuditEvent("ORDER_RECONCILIATION_INCOMPLETE",
                 "Persisted intent correlation token is invalid; latch retained");
      return(false);
     }
   string token=BuildOrderIntentComment((datetime)intentBarValue);
   string lifecycleIntentId=mgxOrderLifecycle.FindByCorrelation(token);
   if(lifecycleIntentId=="")
     {
      stateHealthy=false;
      AuditEvent("ORDER_JOURNAL_INTENT_MISSING","Unknown outcome latch has no matching durable lifecycle intent; manual review required");
      return(false);
     }
   int activeOrderMatches=0;
   int positionMatches=0;
   int historyOrderMatches=0;
   int dealMatches=0;

   for(int i=OrdersTotal()-1;i>=0;i--)
     {
      ulong ticket=OrderGetTicket(i);
      if(ticket==0)
         continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC)!=InpMagicNumber ||
         OrderGetString(ORDER_SYMBOL)!=_Symbol)
         continue;
      if(OrderGetString(ORDER_COMMENT)==token)
         activeOrderMatches++;
     }
   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC)!=InpMagicNumber ||
         PositionGetString(POSITION_SYMBOL)!=_Symbol)
         continue;
      if(PositionGetString(POSITION_COMMENT)==token)
         positionMatches++;
     }
   datetime fromTime=(datetime)MathMax(0.0,latchTimeValue-60.0);
   datetime toTime=TimeCurrent()+60;
   if(!HistorySelect(fromTime,toTime))
     {
      mgxOrderLifecycle.RecordReconciliationEvidence(lifecycleIntentId,false,false);
      stateHealthy=false;
      AuditEvent("ORDER_RECONCILIATION_HISTORY_UNAVAILABLE",
                 "Broker history query failed; unknown-outcome latch retained");
      return(false);
     }
   for(int i=HistoryOrdersTotal()-1;i>=0;i--)
     {
      ulong ticket=HistoryOrderGetTicket(i);
      if(ticket==0)
         continue;
      if((ulong)HistoryOrderGetInteger(ticket,ORDER_MAGIC)!=InpMagicNumber ||
         HistoryOrderGetString(ticket,ORDER_SYMBOL)!=_Symbol)
         continue;
      if(HistoryOrderGetString(ticket,ORDER_COMMENT)==token)
         historyOrderMatches++;
     }
   for(int i=HistoryDealsTotal()-1;i>=0;i--)
     {
      ulong ticket=HistoryDealGetTicket(i);
      if(ticket==0)
         continue;
      if((ulong)HistoryDealGetInteger(ticket,DEAL_MAGIC)!=InpMagicNumber ||
         HistoryDealGetString(ticket,DEAL_SYMBOL)!=_Symbol)
         continue;
      if(HistoryDealGetString(ticket,DEAL_COMMENT)==token)
         dealMatches++;
     }

   int totalMatches=activeOrderMatches+positionMatches+historyOrderMatches+dealMatches;
   if(!mgxOrderLifecycle.RecordReconciliationEvidence(lifecycleIntentId,true,totalMatches>0))
     {
      stateHealthy=false;
      AuditEvent("ORDER_JOURNAL_RECONCILIATION_WRITE_FAILED","Could not append reconciliation evidence; latch retained");
      return(false);
     }
   if(totalMatches>0)
      AuditEvent("ORDER_RECONCILIATION_EVIDENCE",StringFormat(
                 "token=%s active_orders=%d positions=%d history_orders=%d deals=%d; latch retained for operator review",
                 token,activeOrderMatches,positionMatches,historyOrderMatches,dealMatches));
   else
      AuditEvent("ORDER_RECONCILIATION_NO_MATCH",StringFormat(
                 "token=%s no exact broker-comment match found; this is not proof of rejection; latch retained",
                 token));
   // Never clear the latch automatically: broker comment rewriting, delayed
   // history synchronization and partial fills can make a negative match inconclusive.
   stateHealthy=false;
   return(false);
  }
//+------------------------------------------------------------------+
bool PlaceEntryUnderLock(bool isBuy,double atr)
  {
   if(!MGX_EXECUTION_BUILD_ENABLED)
     {
      AuditEvent("EXECUTION_BUILD_LOCKED","Stage A build cannot submit new broker orders");
      return(false);
     }
   string unknownOrderKey=UnknownOrderOutcomeKey();
   if(GlobalVariableCheck(unknownOrderKey))
     {
      stateHealthy=false;
      AuditEvent("ORDER_OUTCOME_UNKNOWN_BLOCK",
                 "An earlier order may have reached the broker; reconcile orders, positions and history before any retry");
      return(false);
     }
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.bid<=0.0 || tick.ask<=0.0 ||
      tick.ask<tick.bid)
     {
      AuditEvent("QUOTE_INVALID","Missing, non-positive or crossed quote at order-send boundary");
      return(false);
     }
   double liveSpreadPoints=(tick.ask-tick.bid)/_Point;
   if(!MathIsValidNumber(liveSpreadPoints) || liveSpreadPoints>InpMaxSpreadPoints)
     {
      AuditEvent("SPREAD_BLOCK","Spread changed beyond configured limit before order send");
      return(false);
     }
   long tradeMode=SymbolInfoInteger(_Symbol,SYMBOL_TRADE_MODE);
   if(tradeMode==SYMBOL_TRADE_MODE_DISABLED || tradeMode==SYMBOL_TRADE_MODE_CLOSEONLY)
      return(false);
   if((isBuy && tradeMode==SYMBOL_TRADE_MODE_SHORTONLY) ||
      (!isBuy && tradeMode==SYMBOL_TRADE_MODE_LONGONLY))
      return(false);
   int stopsLevel=(int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL);
   int freezeLevel=(int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_FREEZE_LEVEL);
   double spreadDistance=tick.ask-tick.bid;
   double minStop=MathMax((double)InpMinStopPoints*_Point,
                          (double)MathMax(stopsLevel,freezeLevel)*_Point+spreadDistance);
   if(!MathIsValidNumber(atr) || atr<=0.0)
     {
      AuditEvent("ATR_INVALID","Non-finite or non-positive ATR at order-send boundary");
      return(false);
     }
   double stopDistance=MathMax(atr*InpATRStopMultiplier,minStop);
   if(!MathIsValidNumber(stopDistance) || stopDistance<=0.0)
      return(false);
   double entry=isBuy ? tick.ask : tick.bid;
   double sl=isBuy ? entry-stopDistance : entry+stopDistance;
   double tp=isBuy ? entry+stopDistance*InpRewardRiskRatio : entry-stopDistance*InpRewardRiskRatio;
   sl=NormalizePrice(sl);
   tp=NormalizePrice(tp);
   if(!MathIsValidNumber(sl) || !MathIsValidNumber(tp) || sl<=0.0 || tp<=0.0)
     {
      AuditEvent("NORMALIZED_PRICE_INVALID","Invalid normalized SL/TP; order rejected");
      return(false);
     }
   double brokerMinDistance=(double)MathMax(stopsLevel,freezeLevel)*_Point;
   if((isBuy && ((tick.bid-sl)<brokerMinDistance || (tp-tick.bid)<brokerMinDistance)) ||
      (!isBuy && ((sl-tick.ask)<brokerMinDistance || (tick.ask-tp)<brokerMinDistance)))
     {
      AuditEvent("STOP_DISTANCE_BLOCK","Normalized SL/TP violates broker stops or freeze distance");
      return(false);
     }

   double lots=CalculateLots(isBuy,entry,sl);
   if(lots<=0.0)
     {
      Print("MGX: volume calculation returned zero; entry rejected.");
      return(false);
     }
   ENUM_ORDER_TYPE orderType=isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double grossStopLossPerLot=0.0;
   double slippageCostPerLot=0.0;
   double totalRiskPerLot=0.0;
   if(!EstimatePreTradeRiskPerLot(isBuy,entry,sl,grossStopLossPerLot,
                                  slippageCostPerLot,totalRiskPerLot))
      return(false);
   double projectedRisk=totalRiskPerLot*lots;
   if(!MathIsValidNumber(projectedRisk) || projectedRisk<=0.0 ||
      !AggregateOpenRiskAllowed(projectedRisk))
     {
      AuditEvent("PROJECTED_RISK_BLOCK","Cost-adjusted stop risk exceeds aggregate limit or is invalid");
      return(false);
     }
   AuditEvent("PRETRADE_COST_ESTIMATE",StringFormat(
              "gross_stop=%.2f slippage=%.2f commission_fees=%.2f swap_reserve=%.2f total_risk=%.2f account_currency lots=%.3f",
              grossStopLossPerLot*lots,slippageCostPerLot*lots,
              InpRoundTurnCostPerLotAccountCurrency*lots,
              InpSwapReservePerLotAccountCurrency*lots,projectedRisk,lots));
   if(!FreeMarginAllowed(orderType,lots,entry))
     {
      Print("MGX: free-margin safety gate rejected entry.");
      return(false);
     }

   string intentKey=SymbolStateKey("REQ_"+(string)lastBarTime);
   if(GlobalVariableCheck(intentKey))
     {
      AuditEvent("DUPLICATE_SUPPRESSED","A request intent already exists for this symbol/timeframe bar");
      return(false);
     }
   if(GlobalVariableSet(intentKey,(double)TimeCurrent())==0)
     {
      stateHealthy=false;
      AuditEvent("STATE_WRITE_FAILED","Could not persist order intent; order not sent");
      return(false);
     }
   string intentComment=BuildOrderIntentComment(lastBarTime);
   AuditEvent("ORDER_INTENT",StringFormat("side=%s lots=%.3f sl=%.*f tp=%.*f token=%s",
              isBuy ? "BUY" : "SELL",lots,_Digits,sl,_Digits,tp,intentComment));

   // Last-moment fail-closed permission check immediately before OrderSend.
   // Shared pause or daily lock may change while sizing and broker checks run.
   bool finalPauseClear=GlobalVariableCheck(pauseKey) &&
                        GlobalVariableGet(pauseKey)<0.5;
   bool finalDailyClear=GlobalVariableCheck(dailyLockKey) &&
                        GlobalVariableGet(dailyLockKey)<0.5;
   bool finalDrawdownClear=GlobalVariableCheck(drawdownLockKey) &&
                           GlobalVariableGet(drawdownLockKey)<0.5;
   if(!stateHealthy || !dailyStateHealthy || !finalPauseClear ||
      !finalDailyClear || !finalDrawdownClear || equityDrawdownLock ||
      !accountProfileAllowsValidation || !runtimeEnabled || !InpStartEnabled ||
      !InpAllowNewEntries || !TerminalInfoInteger(TERMINAL_CONNECTED) ||
      !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ||
      !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
     {
      AuditEvent("FINAL_PERMISSION_RECHECK_BLOCK",
                 "Permission, connection, pause or daily-risk state changed before OrderSend");
      return(false);
     }

   string lifecycleIntentId=mgxOrderLifecycle.CreateIntentId(lastBarTime);
   if(GlobalVariableSet(StateKey("UNKNOWN_INTENT_BAR"),(double)lastBarTime)==0)
     {
      stateHealthy=false;
      AuditEvent("ORDER_JOURNAL_CORRELATION_WRITE_FAILED","Could not persist recovery correlation; broker submission refused");
      return(false);
     }
   if(!mgxOrderLifecycle.RecordIntent(lifecycleIntentId,intentComment,lastBarTime,lots,sl,tp))
     {
      stateHealthy=false;
      AuditEvent("ORDER_JOURNAL_WRITE_FAILED","Could not durably record unique order intent; broker submission refused");
      return(false);
     }
   bool ok=false;
   if(isBuy)
      ok=trade.Buy(lots,_Symbol,0.0,sl,tp,intentComment);
   else
      ok=trade.Sell(lots,_Symbol,0.0,sl,tp,intentComment);

   uint retcode=trade.ResultRetcode();
   if(ok && retcode==TRADE_RETCODE_DONE)
     {
      // DONE is the broker's synchronous request result, not a substitute for
      // the durable DEAL_ADD evidence callback. Keep the intent unresolved until
      // the Deal ledger is appended and cumulative fill volume is reconciled.
      if(!mgxOrderLifecycle.Transition(lifecycleIntentId,"ACCEPTED_WORKING",
                                       trade.ResultOrder(),trade.ResultDeal(),retcode))
        {
         stateHealthy=false;
         AuditEvent("ORDER_JOURNAL_TRANSITION_FAILED",
                    "Broker reports DONE but awaiting durable Deal evidence could not be persisted");
        }
      StoreInitialRiskForDeal(trade.ResultDeal());
     }
   else if(ok && (retcode==TRADE_RETCODE_DONE_PARTIAL ||
                  retcode==TRADE_RETCODE_PLACED))
     {
      string lifecycleState=(retcode==TRADE_RETCODE_DONE_PARTIAL ? "PARTIALLY_FILLED" : "ACCEPTED_WORKING");
      if(!mgxOrderLifecycle.Transition(lifecycleIntentId,lifecycleState,trade.ResultOrder(),trade.ResultDeal(),retcode))
         stateHealthy=false;
      // A partial fill or placed order can leave residual broker-side exposure.
      // Keep a durable account/Magic lock until an operator reconciles history.
      bool latchStored=GlobalVariableSet(unknownOrderKey,(double)TimeCurrent())!=0;
      bool intentStored=GlobalVariableSet(StateKey("UNKNOWN_INTENT_BAR"),(double)lastBarTime)!=0;
      if(!latchStored || !intentStored)
         AuditEvent("ORDER_OUTCOME_UNKNOWN_PERSIST_FAILED",
                    "Could not persist unresolved order correlation; manual terminal review required");
      stateHealthy=false;
      AuditEvent("ORDER_OUTCOME_UNKNOWN",StringFormat(
                 "accepted-but-unresolved retcode=%u order=%I64u deal=%I64u; new entries blocked",
                 retcode,trade.ResultOrder(),trade.ResultDeal()));
      return(false);
     }
   else if(!ok && IsDefinitiveOrderRejection(retcode))
     {
      if(!mgxOrderLifecycle.Transition(lifecycleIntentId,"REJECTED_FINAL",trade.ResultOrder(),trade.ResultDeal(),retcode))
        {
         stateHealthy=false;
         AuditEvent("ORDER_JOURNAL_TRANSITION_FAILED","Definitive rejection could not be persisted");
        }
      AuditEvent("ORDER_REJECTED",StringFormat("retcode=%u %s",
                 retcode,trade.ResultRetcodeDescription()));
      PrintFormat("MGX: broker explicitly rejected order. retcode=%u %s",
                  retcode,trade.ResultRetcodeDescription());
      return(false);
     }
   else
     {
      if(!mgxOrderLifecycle.Transition(lifecycleIntentId,"SUBMISSION_UNKNOWN",trade.ResultOrder(),trade.ResultDeal(),retcode))
         stateHealthy=false;
      bool latchStored=GlobalVariableSet(unknownOrderKey,(double)TimeCurrent())!=0;
      bool intentStored=GlobalVariableSet(StateKey("UNKNOWN_INTENT_BAR"),(double)lastBarTime)!=0;
      if(!latchStored || !intentStored)
         AuditEvent("ORDER_OUTCOME_UNKNOWN_PERSIST_FAILED",
                    "Could not persist ambiguous order correlation; manual terminal review required");
      stateHealthy=false;
      AuditEvent("ORDER_OUTCOME_UNKNOWN",StringFormat(
                 "sent=%s retcode=%u order=%I64u deal=%I64u %s; no automatic retry",
                 ok ? "true" : "false",retcode,trade.ResultOrder(),
                 trade.ResultDeal(),trade.ResultRetcodeDescription()));
      return(false);
     }
   AuditEvent("ORDER_ACCEPTED",StringFormat("side=%s lots=%.3f sl=%.*f tp=%.*f",
              isBuy ? "BUY" : "SELL",lots,_Digits,sl,_Digits,tp));
   PrintFormat("MGX: order accepted by terminal. side=%s lots=%.3f SL=%.*f TP=%.*f",
               isBuy ? "BUY" : "SELL",lots,_Digits,sl,_Digits,tp);
   return(true);
  }
//+------------------------------------------------------------------+
bool PlaceEntry(bool isBuy,double atr)
  {
   string lockKey=StateKey("ENTRY_LOCK");
   if(!GlobalVariableCheck(lockKey) && GlobalVariableSet(lockKey,0.0)==0)
     {
      stateHealthy=false;
      AuditEvent("ENTRY_LOCK_STATE_FAILED","Could not initialize shared entry lock");
      return(false);
     }

   // Include chart identity in the lease token. Release is compare-and-swap:
   // an expired owner must never clear a lock acquired by another chart.
   double current=GlobalVariableGet(lockKey);
   if(!MathIsValidNumber(current) || current<0.0)
     {
      stateHealthy=false;
      AuditEvent("ENTRY_LOCK_STATE_INVALID","Shared entry lock contains an invalid value; new entries disabled");
      return(false);
     }
   // Do not reclaim a non-zero lock by timeout: a paused chart could resume
   // after a second chart takes over and submit a duplicate account-wide order.
   // A stale lock is intentionally fail-closed and requires operator review.
   if(current>0.0)
     {
      AuditEvent("ENTRY_LOCK_BUSY","Another chart instance owns the account-wide entry lock");
      return(false);
     }
   double lockToken=(double)TimeLocal()+
                    ((double)(ChartID()%1000000)/1000000.0);
   if(!MathIsValidNumber(lockToken) || lockToken<=0.0 ||
      !GlobalVariableSetOnCondition(lockKey,lockToken,0.0))
      return(false);

   // Re-check shared account limits while holding the cross-chart mutex.
   int tradesToday=CountTodayEntries();
   // Re-check the shared account-wide daily lock under the entry mutex.
   // Another chart may latch it after this instance's previous OnTick refresh.
   bool sharedDailyUnlocked=GlobalVariableCheck(dailyLockKey) &&
                            GlobalVariableGet(dailyLockKey)<0.5;
   bool allowed=stateHealthy && dailyStateHealthy && tradesToday>=0 &&
                GlobalVariableCheck(pauseKey) && GlobalVariableGet(pauseKey)<0.5 &&
                sharedDailyUnlocked &&
                GlobalVariableCheck(drawdownLockKey) &&
                GlobalVariableGet(drawdownLockKey)<0.5 &&
                !equityDrawdownLock && accountProfileAllowsValidation && runtimeEnabled &&
                InpStartEnabled && InpAllowNewEntries &&
                AggregateOpenRiskAllowed(0.0) &&
                CountOwnPositions()<InpMaxPositionsPerSymbol &&
                CountAccountPositions()<InpMaxTotalPositions &&
                tradesToday<InpMaxTradesPerDay;
   bool result=false;
   if(allowed)
      result=PlaceEntryUnderLock(isBuy,atr);
   else
      AuditEvent("ENTRY_RECHECK_BLOCK","Shared account limits changed before order send");

   // Only the instance holding this exact lease token may release it.
   if(!GlobalVariableSetOnCondition(lockKey,0.0,lockToken))
      AuditEvent("ENTRY_LOCK_RELEASE_SKIPPED","Lease ownership changed; refusing to clear another instance's lock");
   return(result);
  }
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
void ManagePositions()
  {
   if(!MGX_EXECUTION_BUILD_ENABLED)
      return; // Stage A must not modify or close broker positions.
   double atr;
   if(!ReadValue(atrHandle,0,1,atr) || atr<=0.0)
      return;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick))
      return;

   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      if(PositionGetString(POSITION_SYMBOL)!=_Symbol)
         continue;
      if(InpManageOnlyThisMagic && (ulong)PositionGetInteger(POSITION_MAGIC)!=InpMagicNumber)
         continue;

      ENUM_POSITION_TYPE type=(ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
      double open=PositionGetDouble(POSITION_PRICE_OPEN);
      double sl=PositionGetDouble(POSITION_SL);
      double tp=PositionGetDouble(POSITION_TP);
      double current=type==POSITION_TYPE_BUY ? tick.bid : tick.ask;
      ulong identifier=(ulong)PositionGetInteger(POSITION_IDENTIFIER);
      string riskKey=PositionRiskKey(identifier);
      double risk=0.0;
      if(GlobalVariableCheck(riskKey))
         risk=GlobalVariableGet(riskKey);
      else
        {
         // The current stop may already be tightened by break-even/trailing.
         // It is not a valid substitute for the original risk distance.
         // An unknown original risk baseline is an account-state integrity
         // failure, not merely a position-management limitation. Latch the
         // EA unhealthy so OnTick and the entry gateway reject new entries.
         if(GlobalVariableSet(riskKey,-1.0)==0)
            AuditEvent("STATE_WRITE_FAILED","Could not persist missing initial-risk sentinel");
         stateHealthy=false;
         AuditEvent("RISK_BASELINE_MISSING",
                    "R-based management skipped and new entries disabled; original stop risk cannot be reconstructed safely");
         continue;
        }
      if(!MathIsValidNumber(risk) || risk<=0.0)
        {
         stateHealthy=false;
         continue;
        }
      double profitDistance=type==POSITION_TYPE_BUY ? current-open : open-current;
      double rMultiple=profitDistance/risk;
      double newSL=sl;

      if(InpUseBreakEven && rMultiple>=InpBreakEvenAtR)
        {
         double be=type==POSITION_TYPE_BUY ?
                   open+InpBreakEvenOffsetPoints*_Point :
                   open-InpBreakEvenOffsetPoints*_Point;
         if(type==POSITION_TYPE_BUY && (sl==0.0 || be>newSL))
            newSL=be;
         if(type==POSITION_TYPE_SELL && (sl==0.0 || be<newSL))
            newSL=be;
        }

      if(InpUseTrailingStop && rMultiple>=InpTrailingStartR)
        {
         double trail=type==POSITION_TYPE_BUY ?
                      current-atr*InpTrailingATRMultiplier :
                      current+atr*InpTrailingATRMultiplier;
         if(type==POSITION_TYPE_BUY && trail>newSL)
            newSL=trail;
         if(type==POSITION_TYPE_SELL && (newSL==0.0 || trail<newSL))
            newSL=trail;
        }

      newSL=NormalizePrice(newSL);
      bool improves=(type==POSITION_TYPE_BUY && newSL>sl+_Point) ||
                    (type==POSITION_TYPE_SELL && (sl==0.0 || newSL<sl-_Point));
      if(improves)
        {
         int stops=(int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL);
         int freeze=(int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_FREEZE_LEVEL);
         double minModifyDistance=(double)MathMax(stops,freeze)*_Point;
         if(type==POSITION_TYPE_BUY && (tick.bid-newSL)<minModifyDistance)
            continue;
         if(type==POSITION_TYPE_SELL && (newSL-tick.ask)<minModifyDistance)
            continue;
         bool modifySent=trade.PositionModify(ticket,newSL,tp);
         uint modifyRetcode=trade.ResultRetcode();
         if(!modifySent || modifyRetcode!=TRADE_RETCODE_DONE)
           {
            AuditEvent("SL_MODIFY_NOT_CONFIRMED",StringFormat(
                       "ticket=%I64u sent=%s retcode=%u %s",
                       ticket,modifySent ? "true" : "false",
                       modifyRetcode,trade.ResultRetcodeDescription()));
            PrintFormat("MGX: position modify not confirmed ticket=%I64u ret=%u",
                        ticket,modifyRetcode);
           }
         else
            AuditEvent("SL_MODIFIED",StringFormat("ticket=%I64u new_sl=%.*f",
                       ticket,_Digits,newSL));
        }
     }
  }
//+------------------------------------------------------------------+
void CreateButton(string name,string label,int y,color background)
  {
   if(ObjectFind(0,name)>=0)
      ObjectDelete(0,name);
   ObjectCreate(0,name,OBJ_BUTTON,0,0,0);
   ObjectSetInteger(0,name,OBJPROP_CORNER,CORNER_LEFT_UPPER);
   ObjectSetInteger(0,name,OBJPROP_XDISTANCE,12);
   ObjectSetInteger(0,name,OBJPROP_YDISTANCE,y);
   ObjectSetInteger(0,name,OBJPROP_XSIZE,180);
   ObjectSetInteger(0,name,OBJPROP_YSIZE,26);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,background);
   ObjectSetInteger(0,name,OBJPROP_COLOR,clrWhite);
   ObjectSetInteger(0,name,OBJPROP_BORDER_COLOR,clrDimGray);
   ObjectSetString(0,name,OBJPROP_TEXT,label);
  }
//+------------------------------------------------------------------+
void CreatePanelNavButton(const int index)
  {
   int column=index%2;
   int row=index/2;
   string name=mgxPageButtons[index];
   if(ObjectFind(0,name)>=0)
      ObjectDelete(0,name);
   if(!ObjectCreate(0,name,OBJ_BUTTON,0,0,0))
      return;
   ObjectSetInteger(0,name,OBJPROP_CORNER,CORNER_LEFT_UPPER);
   ObjectSetInteger(0,name,OBJPROP_XDISTANCE,12+column*112);
   ObjectSetInteger(0,name,OBJPROP_YDISTANCE,82+row*30);
   ObjectSetInteger(0,name,OBJPROP_XSIZE,104);
   ObjectSetInteger(0,name,OBJPROP_YSIZE,24);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,index==mgxPanelPage ? clrTeal : clrDarkSlateGray);
   ObjectSetInteger(0,name,OBJPROP_COLOR,clrWhite);
   ObjectSetInteger(0,name,OBJPROP_BORDER_COLOR,clrDimGray);
   ObjectSetString(0,name,OBJPROP_TEXT,mgxPageLabels[index]);
  }
//+------------------------------------------------------------------+
string MGXAccountMarginModeText()
  {
   long mode=AccountInfoInteger(ACCOUNT_MARGIN_MODE);
   if(mode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING) return("HEDGING");
   if(mode==ACCOUNT_MARGIN_MODE_RETAIL_NETTING) return("NETTING");
   if(mode==ACCOUNT_MARGIN_MODE_EXCHANGE) return("EXCHANGE");
   return("UNKNOWN / UNVERIFIED");
  }
//+------------------------------------------------------------------+
void UpdatePanel()
  {
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   double dailyLoss=dayStartEquity>0.0 ? (dayStartEquity-equity)/dayStartEquity*100.0 : 0.0;
   double drawdown=equityPeak>0.0 ? (equityPeak-equity)/equityPeak*100.0 : 0.0;
   bool sharedPaused=(!GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5);
   bool sharedDailyUnlocked=GlobalVariableCheck(dailyLockKey) &&
                            GlobalVariableGet(dailyLockKey)<0.5;
   bool sharedDrawdownUnlocked=GlobalVariableCheck(drawdownLockKey) &&
                               GlobalVariableGet(drawdownLockKey)<0.5;
   string mode=MGX_EXECUTION_BUILD_ENABLED && stateHealthy && dailyStateHealthy &&
               runtimeEnabled && InpStartEnabled && InpAllowNewEntries &&
               !sharedPaused && sharedDailyUnlocked &&
               sharedDrawdownUnlocked && !equityDrawdownLock ? "ARMED" : "SAFE / PAUSED";
   string pageText="MGX EA CONTROL CENTER\n";
   pageText+="Page: "+mgxPageLabels[mgxPanelPage]+"\n";
   pageText+="MGX CORE LINK: DISCONNECTED / NOT IMPLEMENTED\n";
   pageText+="Research data: NOT CONNECTED | Commands: BLOCKED\n";
   if(mgxPanelPage==0)
     {
      pageText+="Mode: "+mode+" | Symbol: "+_Symbol+" | TF: "+EnumToString(InpSignalTimeframe)+"\n";
      pageText+="Balance: "+DoubleToString(balance,2)+" | Equity: "+DoubleToString(equity,2)+"\n";
      pageText+="Daily loss: "+DoubleToString(dailyLoss,2)+"% | Peak DD: "+DoubleToString(drawdown,2)+"%\n";
      pageText+="Positions: "+(string)CountOwnPositions()+" | Trades today: "+(string)CountTodayEntries()+"\n";
      pageText+="Spread: "+DoubleToString((double)SymbolInfoInteger(_Symbol,SYMBOL_SPREAD),1)+" points";
     }
   else if(mgxPanelPage==1)
      pageText+="Technical engines: NOT CONNECTED\nTrendlines / structure / indicators / OB / FVG: DATA UNAVAILABLE\nNo local BUY/SELL signal generation.";
   else if(mgxPanelPage==2)
      pageText+="Fundamental & news engines: NOT CONNECTED\nCalendar / macro / central banks / sentiment: DATA UNAVAILABLE\nNo live news or calendar is claimed.";
   else if(mgxPanelPage==3)
      pageText+="GFIMAC / MIEDS scanner: NOT CONNECTED\nOpportunity candidates: UNAVAILABLE\nNo invented market data or candidate ranking.";
   else if(mgxPanelPage==4)
      pageText+="Decision councils and agents: NOT CONNECTED\nCouncil evidence / disagreements / vetoes: UNAVAILABLE\nMGX Core remains the only decision authority.";
   else if(mgxPanelPage==5)
     {
      pageText+="Account profile: "+EnumToString(InpAccountProfile)+"\n";
      pageText+="Detected margin model: "+MGXAccountMarginModeText()+"\n";
      pageText+="Daily lock: "+(dailyLock ? "YES" : "NO")+" | Lifetime DD lock: "+(equityDrawdownLock ? "YES" : "NO")+"\n";
      pageText+="Risk state: "+(stateHealthy && dailyStateHealthy ? "HEALTHY" : "BLOCKED")+
                " | Account profile validation: "+(accountProfileAllowsValidation ? "PASS" : "BLOCKED")+"\n";
      pageText+="Account model adapters: HEDGING ONLY CURRENTLY VALIDATED; NETTING / EXCHANGE BLOCKED.";
     }
   else if(mgxPanelPage==6)
     {
      pageText+="Position inventory: "+(string)CountOwnPositions()+" own positions\n";
      pageText+="Position actions: LOCKED | No close / modify / entry action is exposed.";
     }
   else
     {
      pageText+="Audit log: "+(InpEnableAuditLog ? "LOCAL CSV ENABLED" : "DISABLED")+"\n";
      pageText+="Execution build: DISABLED | Start: "+(InpStartEnabled ? "INPUT TRUE (STILL BLOCKED)" : "FALSE")+
                " | New entries: "+(InpAllowNewEntries ? "INPUT TRUE (STILL BLOCKED)" : "FALSE")+"\n";
      pageText+="EA / MGX synchronization: NOT IMPLEMENTED\n";
      pageText+="This panel is navigation and local telemetry only; it does not activate MGX services.";
     }
   Comment(pageText);
   ObjectSetString(0,buttonToggle,OBJPROP_TEXT,"EXECUTION LOCKED");
   ObjectSetString(0,buttonClose,OBJPROP_TEXT,"POSITION ACTIONS LOCKED");
   for(int i=0;i<8;i++)
      ObjectSetInteger(0,mgxPageButtons[i],OBJPROP_BGCOLOR,
                       i==mgxPanelPage ? clrTeal : clrDarkSlateGray);
  }
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
int OnInit()
  {
   // Account identity is mandatory: never create unscoped risk state.
   if(AccountInfoInteger(ACCOUNT_LOGIN)<=0 || InpMagicNumber==0 ||
      StringLen(AccountInfoString(ACCOUNT_SERVER))==0 ||
      StringLen(AccountInfoString(ACCOUNT_CURRENCY))==0)
     {
      Print("MGX: account identity is unavailable or Magic Number is zero; initialization refused.");
      return(INIT_FAILED);
     }

   // Read only local MT5 broker metadata. ACCOUNT_COMPANY/ACCOUNT_SERVER
   // do not prove the identity of a prop-firm brand or the account phase.
   string terminalCompany=AccountInfoString(ACCOUNT_COMPANY);
   string terminalServer=AccountInfoString(ACCOUNT_SERVER);
   if(StringLen(terminalCompany)>0)
      Print("MGX: MT5 broker metadata only (not verified prop-firm identity). company=",
            terminalCompany," server=",terminalServer);
   else
      Print("MGX: broker company metadata unavailable; prop-firm identity remains unverified. server=",
            terminalServer);

   // Detect the margin model for read-only telemetry on every supported MT5
   // account type. Only Hedging currently has an audited ownership model.
   // Netting and Exchange remain initialization/read-only compatible, but
   // execution validation is denied until dedicated adapters pass.
   long marginMode=AccountInfoInteger(ACCOUNT_MARGIN_MODE);
   accountMarginModelValidated=(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
   if(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      Print("MGX: Hedging margin model detected; model-specific validation available (execution remains build-locked).");
   else if(marginMode==ACCOUNT_MARGIN_MODE_RETAIL_NETTING)
      Print("MGX: Netting margin model detected; read-only account telemetry only. Execution adapter not validated.");
   else if(marginMode==ACCOUNT_MARGIN_MODE_EXCHANGE)
      Print("MGX: Exchange margin model detected; read-only account telemetry only. Execution adapter not validated.");
   else
      Print("MGX: Unknown margin model; read-only telemetry only and all validation blocked.");

   // Classify the MT5 trade mode. A valid DEMO value is zero, so inspect the
   // terminal API error separately instead of treating zero as an API failure.
   ResetLastError();
   long accountTradeMode=AccountInfoInteger(ACCOUNT_TRADE_MODE);
   int accountTradeModeError=GetLastError();
   accountProfileAllowsValidation=false;
   if(accountTradeModeError!=0 ||
      (accountTradeMode!=ACCOUNT_TRADE_MODE_DEMO &&
       accountTradeMode!=ACCOUNT_TRADE_MODE_CONTEST &&
       accountTradeMode!=ACCOUNT_TRADE_MODE_REAL))
     {
      Print("MGX: ACCOUNT_TRADE_MODE unavailable or unknown; account profile blocked. Error=",
            accountTradeModeError," mode=",accountTradeMode);
     }
   else if(!accountMarginModelValidated)
     {
      Print("MGX: account margin model is read-only; dedicated ownership/reconciliation adapter is not validated. New entries blocked. margin_mode=",marginMode);
     }
   else if(InpAccountProfile!=MGX_PROFILE_DEMO)
     {
      Print("MGX: selected non-DEMO account profile is BLOCKED in this build; no new entries allowed. Profile=",
            EnumToString(InpAccountProfile)," mode=",accountTradeMode);
     }
   else if(accountTradeMode!=ACCOUNT_TRADE_MODE_DEMO)
     {
      Print("MGX: DEMO profile requires ACCOUNT_TRADE_MODE_DEMO; observed mode mismatch. New entries blocked. mode=",
            accountTradeMode);
     }
   else
     {
      accountProfileAllowsValidation=true;
      Print("MGX: DEMO profile and MT5 demo trade mode detected; validation-only. Execution remains locked.");
     }

   // Reject NaN/Inf and impossible bounds before creating indicators or state.
   // Invalid inputs must never be allowed to flow into lot sizing or stop math.
   if(!MathIsValidNumber(InpRiskPercent) ||
      !MathIsValidNumber(InpFixedLots) ||
      !MathIsValidNumber(InpMaxLots) ||
      !MathIsValidNumber(InpMinFreeMarginPercent) ||
      !MathIsValidNumber(InpRoundTurnCostPerLotAccountCurrency) ||
      !MathIsValidNumber(InpSwapReservePerLotAccountCurrency) ||
      InpRoundTurnCostPerLotAccountCurrency<0.0 ||
      InpSwapReservePerLotAccountCurrency<0.0 ||
      InpSlippagePointsPerSide<0 ||
      !MathIsValidNumber(InpMaxDailyLossPercent) ||
      !MathIsValidNumber(InpMaxEquityDrawdownPercent) ||
      !MathIsValidNumber(InpMaxAggregateOpenRiskPercent) ||
      !MathIsValidNumber(InpRSIBuyMin) || !MathIsValidNumber(InpRSIBuyMax) ||
      !MathIsValidNumber(InpRSISellMin) || !MathIsValidNumber(InpRSISellMax) ||
      !MathIsValidNumber(InpATRStopMultiplier) ||
      !MathIsValidNumber(InpRewardRiskRatio) ||
      !MathIsValidNumber(InpBreakEvenAtR) ||
      !MathIsValidNumber(InpTrailingStartR) ||
      !MathIsValidNumber(InpTrailingATRMultiplier) ||
      (InpLotMode!=MGX_LOT_FIXED && InpLotMode!=MGX_LOT_RISK_PERCENT) ||
      PeriodSeconds(InpSignalTimeframe)<=0 ||
      InpFastEMA<2 || InpSlowEMA<=InpFastEMA || InpRSIPeriod<2 ||
      InpATRPeriod<2 || InpRiskPercent<=0.0 || InpRiskPercent>100.0 ||
      InpMaxLots<=0.0 ||
      (InpLotMode==MGX_LOT_FIXED && (InpFixedLots<=0.0 || InpFixedLots>InpMaxLots)) ||
      (InpLotMode==MGX_LOT_RISK_PERCENT && InpRiskPercent<=0.0) ||
      InpMaxDailyLossPercent<=0.0 || InpMaxDailyLossPercent>100.0 ||
      InpMaxEquityDrawdownPercent<=0.0 || InpMaxEquityDrawdownPercent>100.0 ||
      InpMaxAggregateOpenRiskPercent<=0.0 || InpMaxAggregateOpenRiskPercent>100.0 ||
      InpMaxSpreadPoints<=0 || InpDeviationPoints<0 || InpMinStopPoints<1 ||
      InpMinFreeMarginPercent<0.0 || InpMinFreeMarginPercent>100.0 ||
      InpRewardRiskRatio<=0.0 || InpATRStopMultiplier<=0.0 ||
      InpMaxPositionsPerSymbol<1 || InpMaxTradesPerDay<1 || InpMaxTotalPositions<1 ||
      InpRSIBuyMin<0.0 || InpRSIBuyMax>100.0 ||
      InpRSISellMin<0.0 || InpRSISellMax>100.0 ||
      InpRSIBuyMin>InpRSIBuyMax || InpRSISellMin>InpRSISellMax ||
      InpBreakEvenOffsetPoints<0 ||
      (InpUseBreakEven && InpBreakEvenAtR<=0.0) ||
      (InpUseTrailingStop && (InpTrailingStartR<=0.0 || InpTrailingATRMultiplier<=0.0)) ||
      InpSessionStartHour<0 || InpSessionStartHour>23 ||
      InpSessionEndHour<0 || InpSessionEndHour>23)
     {
      Print("MGX: invalid input configuration.");
      return(INIT_PARAMETERS_INCORRECT);
     }

   fastHandle=iMA(_Symbol,InpSignalTimeframe,InpFastEMA,0,MODE_EMA,PRICE_CLOSE);
   slowHandle=iMA(_Symbol,InpSignalTimeframe,InpSlowEMA,0,MODE_EMA,PRICE_CLOSE);
   rsiHandle=iRSI(_Symbol,InpSignalTimeframe,InpRSIPeriod,PRICE_CLOSE);
   atrHandle=iATR(_Symbol,InpSignalTimeframe,InpATRPeriod);
   if(fastHandle==INVALID_HANDLE || slowHandle==INVALID_HANDLE ||
      rsiHandle==INVALID_HANDLE || atrHandle==INVALID_HANDLE)
     {
      Print("MGX: indicator initialization failed.");
      return(INIT_FAILED);
     }

   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(_Symbol);
   string lifecycleAccount=StringFormat("%I64d",(long)AccountInfoInteger(ACCOUNT_LOGIN));
   if(!mgxOrderLifecycle.Open(lifecycleAccount,AccountInfoString(ACCOUNT_SERVER),
                              _Symbol,InpSignalTimeframe,InpMagicNumber))
     {
      stateHealthy=false;
      Print("MGX: durable order lifecycle journal unavailable or corrupt; initialization refused.");
      return(INIT_FAILED);
     }
   if(mgxOrderLifecycle.Locked())
     {
      stateHealthy=false;
      AuditEvent("ORDER_JOURNAL_UNRESOLVED_RECOVERED","Unresolved durable order lifecycle record found; entries blocked");
     }
   runtimeEnabled=MGX_EXECUTION_BUILD_ENABLED && InpStartEnabled && InpAllowNewEntries &&
                  accountProfileAllowsValidation;
   LoadRiskState();
   string unknownOrderKey=UnknownOrderOutcomeKey();
   if(mgxOrderLifecycle.Locked() && !GlobalVariableCheck(unknownOrderKey))
     {
      string recoveredCorrelation=mgxOrderLifecycle.UnresolvedCorrelation();
      datetime recoveredBar=(datetime)StringToInteger(StringSubstr(recoveredCorrelation,3));
      if(StringFind(recoveredCorrelation,"MGX")!=0 || recoveredBar<=0 ||
         GlobalVariableSet(StateKey("UNKNOWN_INTENT_BAR"),(double)recoveredBar)==0 ||
         GlobalVariableSet(unknownOrderKey,(double)TimeCurrent())==0)
        {
         stateHealthy=false;
         AuditEvent("ORDER_JOURNAL_RECOVERY_LOCK_FAILED","Unresolved journal record could not be correlated; manual review required");
        }
     }
   if(GlobalVariableCheck(unknownOrderKey))
     {
      double unknownOrderTime=GlobalVariableGet(unknownOrderKey);
      if(!MathIsValidNumber(unknownOrderTime) || unknownOrderTime<=0.0)
         stateHealthy=false;
      else
         stateHealthy=false; // Never auto-resubmit after an unresolved broker outcome.
      AuditEvent("ORDER_OUTCOME_UNKNOWN_RECOVERED",
                 "Persistent unresolved order outcome found; entries remain blocked pending evidence reconciliation");
      ReconcileUnknownOrderEvidence();
     }
   CreateButton(buttonToggle,MGX_EXECUTION_BUILD_ENABLED ? (runtimeEnabled ? "PAUSE NEW ENTRIES" : "ENABLE NEW ENTRIES") : "EXECUTION LOCKED",14,clrDarkSlateGray);
   CreateButton(buttonClose,"POSITION ACTIONS LOCKED",46,clrFireBrick);
   for(int page=0;page<8;page++)
      CreatePanelNavButton(page);
   UpdatePanel();
   Print("MGX EA initialized. New entries default to disabled unless explicitly enabled.");
   return(INIT_SUCCEEDED);
  }
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(fastHandle!=INVALID_HANDLE) IndicatorRelease(fastHandle);
   if(slowHandle!=INVALID_HANDLE) IndicatorRelease(slowHandle);
   if(rsiHandle!=INVALID_HANDLE) IndicatorRelease(rsiHandle);
   if(atrHandle!=INVALID_HANDLE) IndicatorRelease(atrHandle);
   ObjectDelete(0,buttonToggle);
   ObjectDelete(0,buttonClose);
   for(int page=0;page<8;page++)
      ObjectDelete(0,mgxPageButtons[page]);
   Comment("");
  }
//+------------------------------------------------------------------+
void OnTick()
  {
   RefreshRiskState();
   if(closeConfirmUntil>0 && TimeLocal()>closeConfirmUntil)
     {
      closeConfirmUntil=0;
      ObjectSetString(0,buttonClose,OBJPROP_TEXT,"CLOSE MGX POSITIONS");
     }
   UpdatePanel();

   // Report the missing authority channel independently of execution locks.
   // Stage A is deliberately locked, so this diagnostic must not sit behind
   // runtimeEnabled or account-trading permission checks.
   if(!mgxCommandChannelWarningReported)
     {
      AuditEvent("MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED",
                 "No authenticated MGX command channel is available; EA will not originate entries or manage positions");
      mgxCommandChannelWarningReported=true;
     }

   if(!stateHealthy || !dailyStateHealthy || !accountProfileAllowsValidation ||
      !runtimeEnabled || !InpStartEnabled || !InpAllowNewEntries ||
      !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5 ||
      dailyLock || equityDrawdownLock)
      return;
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) ||
      !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ||
      !MQLInfoInteger(MQL_TRADE_ALLOWED) ||
      !AccountInfoInteger(ACCOUNT_TRADE_ALLOWED))
      return;
   // Fail closed: no EA-local signal generation, entry, break-even,
   // trailing-stop or discretionary position-management path is invoked.
   return;
  }
//+------------------------------------------------------------------+
//| Persist idempotent raw deal evidence before risk-state handling. |
//| This is an evidence ledger, not proof that a position is closed. |
//+------------------------------------------------------------------+
bool PersistDealEvidence(const ulong dealTicket,const ulong orderTicket,
                         const ulong positionIdentifier,const long entryType,
                         const double volume,const string symbol,
                         const string dealComment,const string intentId)
  {
   if(dealTicket==0 || orderTicket==0 || positionIdentifier==0 ||
      !MathIsValidNumber(volume) || volume<=0.0 || symbol=="")
      return(false);
   string safeSymbol=symbol;
   StringReplace(safeSymbol,"/","_");
   StringReplace(safeSymbol,"\\","_");
   string fileName=StringFormat("MGX_DEAL_EVIDENCE_%I64d_%I64u_%s.csv",
      (long)AccountInfoInteger(ACCOUNT_LOGIN),InpMagicNumber,safeSymbol);
   int handle=FileOpen(fileName,FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI,',');
   if(handle==INVALID_HANDLE)
      return(false);

   int sequence=0;
   string previousHash="GENESIS";
   if(FileSize(handle)>0)
     {
      FileSeek(handle,0,SEEK_SET);
      while(!FileIsEnding(handle))
        {
         string savedSequence=FileReadString(handle);
         if(savedSequence=="")
            break;
         string savedDeal=FileReadString(handle);
         string savedOrder=FileReadString(handle);
         string savedPosition=FileReadString(handle);
         string savedEntry=FileReadString(handle);
         string savedVolume=FileReadString(handle);
         string savedSymbol=FileReadString(handle);
         string savedMagic=FileReadString(handle);
         string savedComment=FileReadString(handle);
         string savedIntent=FileReadString(handle);
         string savedTime=FileReadString(handle);
         string savedPreviousHash=FileReadString(handle);
         string savedHash=FileReadString(handle);
         int expectedSequence=sequence+1;
         string payload=savedSequence+"|"+savedDeal+"|"+savedOrder+"|"+
            savedPosition+"|"+savedEntry+"|"+savedVolume+"|"+savedSymbol+"|"+
            savedMagic+"|"+savedComment+"|"+savedIntent+"|"+savedTime+"|"+
            savedPreviousHash;
         string calculatedHash=RiskStateChecksum(payload);
         if((int)StringToInteger(savedSequence)!=expectedSequence ||
            savedDeal=="" || savedOrder=="" || savedPosition=="" ||
            savedEntry=="" || savedVolume=="" || savedSymbol=="" ||
            savedMagic=="" || savedPreviousHash!=previousHash ||
            calculatedHash=="" || calculatedHash!=savedHash)
           {
            FileClose(handle);
            return(false); // Broken sequence, chain or partial/corrupt record.
           }
         sequence=expectedSequence;
         previousHash=savedHash;
         if((ulong)StringToInteger(savedDeal)==dealTicket)
           {
            bool identical=(ulong)StringToInteger(savedOrder)==orderTicket &&
               (ulong)StringToInteger(savedPosition)==positionIdentifier &&
               (long)StringToInteger(savedEntry)==entryType &&
               MathAbs(StringToDouble(savedVolume)-volume)<=0.00000001 &&
               savedSymbol==symbol &&
               (ulong)StringToInteger(savedMagic)==InpMagicNumber &&
               savedComment==dealComment && savedIntent==intentId;
            FileClose(handle);
            return(identical); // Exact replay is idempotent; conflicting replay is not.
           }
        }
     }

   int nextSequence=sequence+1;
   string sequenceText=(string)nextSequence;
   string dealText=(string)dealTicket;
   string orderText=(string)orderTicket;
   string positionText=(string)positionIdentifier;
   string entryText=(string)entryType;
   string volumeText=DoubleToString(volume,8);
   string magicText=(string)InpMagicNumber;
   string timeText=(string)TimeCurrent();
   string payload=sequenceText+"|"+dealText+"|"+orderText+"|"+
      positionText+"|"+entryText+"|"+volumeText+"|"+symbol+"|"+
      magicText+"|"+dealComment+"|"+intentId+"|"+timeText+"|"+previousHash;
   string recordHash=RiskStateChecksum(payload);
   if(recordHash=="")
     {
      FileClose(handle);
      return(false);
     }
   FileSeek(handle,0,SEEK_END);
   ResetLastError();
   uint written=FileWrite(handle,sequenceText,dealText,orderText,positionText,
      entryText,volumeText,symbol,magicText,dealComment,intentId,timeText,
      previousHash,recordHash);
   FileFlush(handle);
   int error=GetLastError();
   FileClose(handle);
   return(written>0 && error==0);
  }
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
//| Resolve manual/external close Deals through a unique position ID. |
//| Ambiguous, unmapped, or corrupt evidence never releases the lock. |
//+------------------------------------------------------------------+
string FindIntentByPositionIdentifier(const ulong positionIdentifier,
                                      bool &ambiguous)
  {
   ambiguous=false;
   if(positionIdentifier==0)
     {
      ambiguous=true;
      return("");
     }
   string safeSymbol=_Symbol;
   StringReplace(safeSymbol,"/","_");
   StringReplace(safeSymbol,"\\\\","_");
   string fileName=StringFormat("MGX_DEAL_EVIDENCE_%I64d_%I64u_%s.csv",
      (long)AccountInfoInteger(ACCOUNT_LOGIN),InpMagicNumber,safeSymbol);
   int handle=FileOpen(fileName,FILE_READ|FILE_CSV|FILE_ANSI,',');
   if(handle==INVALID_HANDLE)
     {
      ambiguous=true;
      return("");
     }
   int sequence=0;
   string previousHash="GENESIS";
   string candidate="";
   bool valid=true;
   while(!FileIsEnding(handle))
     {
      string savedSequence=FileReadString(handle);
      if(savedSequence=="")
         break;
      string savedDeal=FileReadString(handle);
      string savedOrder=FileReadString(handle);
      string savedPosition=FileReadString(handle);
      string savedEntry=FileReadString(handle);
      string savedVolume=FileReadString(handle);
      string savedSymbol=FileReadString(handle);
      string savedMagic=FileReadString(handle);
      string savedComment=FileReadString(handle);
      string savedIntent=FileReadString(handle);
      string savedTime=FileReadString(handle);
      string savedPreviousHash=FileReadString(handle);
      string savedHash=FileReadString(handle);
      int expected=sequence+1;
      string payload=savedSequence+"|"+savedDeal+"|"+savedOrder+"|"+
         savedPosition+"|"+savedEntry+"|"+savedVolume+"|"+savedSymbol+"|"+
         savedMagic+"|"+savedComment+"|"+savedIntent+"|"+savedTime+"|"+
         savedPreviousHash;
      string calculatedHash=RiskStateChecksum(payload);
      if(savedSequence!=(string)expected || savedDeal=="" || savedOrder=="" ||
         savedPosition=="" || savedEntry=="" || savedVolume=="" ||
         savedSymbol!=_Symbol || savedMagic!=(string)InpMagicNumber ||
         savedTime=="" || savedPreviousHash!=previousHash ||
         calculatedHash=="" || calculatedHash!=savedHash)
        {
         valid=false;
         break;
        }
      if((ulong)StringToInteger(savedPosition)==positionIdentifier)
        {
         if(savedIntent=="")
           {
            ambiguous=true;
            valid=false;
            break;
           }
         if(candidate!="" && candidate!=savedIntent)
           {
            ambiguous=true;
            valid=false;
            break;
           }
         candidate=savedIntent;
        }
      sequence=expected;
      previousHash=savedHash;
     }
   FileClose(handle);
   if(!valid || candidate=="")
     {
      if(!valid)
         ambiguous=true;
      return("");
     }
   return(candidate);
  }
//+------------------------------------------------------------------+

//+------------------------------------------------------------------+
//| Rebuild cumulative opening fill volume from the validated ledger.|
//| INOUT is deliberately ambiguous (netting reversal) and fails closed.|
//+------------------------------------------------------------------+
bool ReadCumulativeIntentFill(const string intentId,double &cumulative)
  {
   cumulative=0.0;
   if(intentId=="")
      return(false);
   string safeSymbol=_Symbol;
   StringReplace(safeSymbol,"/","_");
   StringReplace(safeSymbol,"\\","_");
   string fileName=StringFormat("MGX_DEAL_EVIDENCE_%I64d_%I64u_%s.csv",
      (long)AccountInfoInteger(ACCOUNT_LOGIN),InpMagicNumber,safeSymbol);
   int handle=FileOpen(fileName,FILE_READ|FILE_CSV|FILE_ANSI,',');
   if(handle==INVALID_HANDLE)
      return(false);
   int sequence=0;
   string previousHash="GENESIS";
   bool found=false;
   while(!FileIsEnding(handle))
     {
      string savedSequence=FileReadString(handle);
      if(savedSequence=="")
         break;
      string savedDeal=FileReadString(handle);
      string savedOrder=FileReadString(handle);
      string savedPosition=FileReadString(handle);
      string savedEntry=FileReadString(handle);
      string savedVolume=FileReadString(handle);
      string savedSymbol=FileReadString(handle);
      string savedMagic=FileReadString(handle);
      string savedComment=FileReadString(handle);
      string savedIntent=FileReadString(handle);
      string savedTime=FileReadString(handle);
      string savedPreviousHash=FileReadString(handle);
      string savedHash=FileReadString(handle);
      int expected=sequence+1;
      string payload=savedSequence+"|"+savedDeal+"|"+savedOrder+"|"+
         savedPosition+"|"+savedEntry+"|"+savedVolume+"|"+savedSymbol+"|"+
         savedMagic+"|"+savedComment+"|"+savedIntent+"|"+savedTime+"|"+
         savedPreviousHash;
      string calculatedHash=RiskStateChecksum(payload);
      double dealVolume=StringToDouble(savedVolume);
      long entry=(long)StringToInteger(savedEntry);
      if((int)StringToInteger(savedSequence)!=expected || savedDeal=="" ||
         savedOrder=="" || savedPosition=="" || savedEntry=="" ||
         !MathIsValidNumber(dealVolume) || dealVolume<=0.0 ||
         savedSymbol!=_Symbol || savedMagic!=(string)InpMagicNumber ||
         savedPreviousHash!=previousHash || calculatedHash=="" ||
         calculatedHash!=savedHash)
        {
         FileClose(handle);
         return(false);
        }
      if(savedIntent==intentId)
        {
         if(entry==(long)DEAL_ENTRY_IN)
           {
            cumulative+=dealVolume;
            found=true;
           }
         else if(entry==(long)DEAL_ENTRY_INOUT)
           {
            FileClose(handle);
            return(false); // A reversal cannot be treated as a plain opening fill.
           }
        }
      sequence=expected;
      previousHash=savedHash;
     }
   FileClose(handle);
   return(found && MathIsValidNumber(cumulative) && cumulative>0.0);
  }
//+------------------------------------------------------------------+

//+------------------------------------------------------------------+
//| Prove a hedging position is fully closed before releasing intent. |
//| This build rejects netting accounts in OnInit.                    |
//+------------------------------------------------------------------+
bool ProveIntentPositionsClosed(const string intentId)
  {
   if(intentId=="")
      return(false);
   string safeSymbol=_Symbol;
   StringReplace(safeSymbol,"/","_");
   StringReplace(safeSymbol,"\\","_");
   string fileName=StringFormat("MGX_DEAL_EVIDENCE_%I64d_%I64u_%s.csv",
      (long)AccountInfoInteger(ACCOUNT_LOGIN),InpMagicNumber,safeSymbol);
   int handle=FileOpen(fileName,FILE_READ|FILE_CSV|FILE_ANSI,',');
   if(handle==INVALID_HANDLE)
      return(false);
   ulong positionIds[];
   int sequence=0;
   string previousHash="GENESIS";
   bool ledgerValid=true;
   while(!FileIsEnding(handle))
     {
      string savedSequence=FileReadString(handle);
      if(savedSequence=="")
         break;
      string savedDeal=FileReadString(handle);
      string savedOrder=FileReadString(handle);
      string savedPosition=FileReadString(handle);
      string savedEntry=FileReadString(handle);
      string savedVolume=FileReadString(handle);
      string savedSymbol=FileReadString(handle);
      string savedMagic=FileReadString(handle);
      string savedComment=FileReadString(handle);
      string savedIntent=FileReadString(handle);
      string savedTime=FileReadString(handle);
      string savedPreviousHash=FileReadString(handle);
      string savedHash=FileReadString(handle);
      int expected=sequence+1;
      string payload=savedSequence+"|"+savedDeal+"|"+savedOrder+"|"+
         savedPosition+"|"+savedEntry+"|"+savedVolume+"|"+savedSymbol+"|"+
         savedMagic+"|"+savedComment+"|"+savedIntent+"|"+savedTime+"|"+
         savedPreviousHash;
      string calculatedHash=RiskStateChecksum(payload);
      ulong positionId=(ulong)StringToInteger(savedPosition);
      if((int)StringToInteger(savedSequence)!=expected || savedDeal=="" ||
         savedOrder=="" || positionId==0 || savedEntry=="" ||
         !MathIsValidNumber(StringToDouble(savedVolume)) ||
         StringToDouble(savedVolume)<=0.0 || savedSymbol!=_Symbol ||
         savedMagic!=(string)InpMagicNumber ||
         savedPreviousHash!=previousHash || calculatedHash=="" ||
         calculatedHash!=savedHash)
        {
         ledgerValid=false;
         break;
        }
      if(savedIntent==intentId)
        {
         bool exists=false;
         for(int p=0;p<ArraySize(positionIds);p++)
            if(positionIds[p]==positionId)
               exists=true;
         if(!exists)
           {
            int n=ArraySize(positionIds);
            if(ArrayResize(positionIds,n+1)!=n+1)
              {
               ledgerValid=false;
               break;
              }
            positionIds[n]=positionId;
           }
        }
      sequence=expected;
      previousHash=savedHash;
     }
   FileClose(handle);
   if(!ledgerValid || ArraySize(positionIds)==0)
      return(false);

   // A pending order on this EA's symbol/Magic could refill a closed
   // partial position. Conservatively block closure while any exists.
   for(int o=OrdersTotal()-1;o>=0;o--)
     {
      ulong orderTicket=OrderGetTicket(o);
      if(orderTicket==0)
         return(false);
      if(OrderGetString(ORDER_SYMBOL)==_Symbol &&
         (ulong)OrderGetInteger(ORDER_MAGIC)==InpMagicNumber)
         return(false);
     }

   double volumeStep=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   if(!MathIsValidNumber(volumeStep) || volumeStep<=0.0)
      return(false);
   double tolerance=MathMax(0.00000001,volumeStep*0.25);
   for(int p=0;p<ArraySize(positionIds);p++)
     {
      ulong positionId=positionIds[p];
      for(int i=PositionsTotal()-1;i>=0;i--)
        {
         ulong ticket=PositionGetTicket(i);
         if(ticket==0 || !PositionSelectByTicket(ticket))
            return(false);
         if((ulong)PositionGetInteger(POSITION_IDENTIFIER)==positionId)
            return(false);
        }
      if(!HistorySelectByPosition(positionId))
         return(false);
      double opened=0.0;
      double closed=0.0;
      int deals=HistoryDealsTotal();
      if(deals<=0)
         return(false);
      for(int d=0;d<deals;d++)
        {
         ulong deal=HistoryDealGetTicket(d);
         if(deal==0)
            return(false);
         long entry=HistoryDealGetInteger(deal,DEAL_ENTRY);
         double dealVolume=HistoryDealGetDouble(deal,DEAL_VOLUME);
         if(!MathIsValidNumber(dealVolume) || dealVolume<=0.0)
            return(false);
         if(entry==(long)DEAL_ENTRY_IN)
            opened+=dealVolume;
         else if(entry==(long)DEAL_ENTRY_OUT ||
                 entry==(long)DEAL_ENTRY_OUT_BY)
            closed+=dealVolume;
         else if(entry==(long)DEAL_ENTRY_INOUT)
            return(false); // Netting reversal is never accepted in this build.
        }
      if(!MathIsValidNumber(opened) || !MathIsValidNumber(closed) ||
         opened<=0.0 || closed<=0.0 || MathAbs(opened-closed)>tolerance)
         return(false);
     }
   return(true);
  }
//+------------------------------------------------------------------+

//+------------------------------------------------------------------+
//| Cancel only a broker-confirmed residual of a partial market fill. |
//| This path is unreachable while the compile-time execution lock is false. |
//+------------------------------------------------------------------+
void RequestPartialFillResidualCancel(const string intentId,
                                      const ulong orderTicket,
                                      const ulong lastDealTicket)
  {
   // Defense in depth: no broker cancellation path is callable in Stage A,
   // even if a future caller or state mutation bypasses the normal event-loop lock.
   if(!MGX_EXECUTION_BUILD_ENABLED || !runtimeEnabled)
      return;
   if(intentId=="" || orderTicket==0 ||
      mgxOrderLifecycle.FindByOrderTicket(orderTicket)!=intentId)
      return;
   if(!OrderSelect(orderTicket))
     {
      // The order may already have left the active pool. Only broker history
      // can confirm cancellation; otherwise retain the unresolved state.
      if(HistoryOrderSelect(orderTicket) &&
         HistoryOrderGetInteger(orderTicket,ORDER_STATE)==ORDER_STATE_CANCELED)
         mgxOrderLifecycle.Transition(intentId,"CANCELLED_PARTIAL",
                                      orderTicket,lastDealTicket,0);
      return;
     }
   if(OrderGetString(ORDER_SYMBOL)!=_Symbol ||
      (ulong)OrderGetInteger(ORDER_MAGIC)!=InpMagicNumber)
     {
      stateHealthy=false;
      AuditEvent("RESIDUAL_ORDER_SCOPE_CONFLICT",
                 StringFormat("intent=%s order=%I64u; symbol/Magic mismatch; cancellation refused",
                              intentId,orderTicket));
      return;
     }
   ENUM_ORDER_STATE orderState=(ENUM_ORDER_STATE)OrderGetInteger(ORDER_STATE);
   if(orderState!=ORDER_STATE_PARTIAL && orderState!=ORDER_STATE_PLACED)
      return;
   if(!mgxOrderLifecycle.Transition(intentId,"CANCEL_PENDING",
                                    orderTicket,lastDealTicket,0))
     {
      stateHealthy=false;
      AuditEvent("RESIDUAL_CANCEL_JOURNAL_FAILED",
                 StringFormat("intent=%s order=%I64u; durable CANCEL_PENDING failed; broker cancel not sent",
                              intentId,orderTicket));
      return;
     }
   bool cancelSent=trade.OrderDelete(orderTicket);
   uint retcode=trade.ResultRetcode();
   if(!cancelSent || retcode!=TRADE_RETCODE_DONE)
     {
      stateHealthy=false;
      AuditEvent("RESIDUAL_CANCEL_NOT_CONFIRMED",
                 StringFormat("intent=%s order=%I64u retcode=%u; remains CANCEL_PENDING",
                              intentId,orderTicket,retcode));
      return;
     }
   AuditEvent("RESIDUAL_CANCEL_REQUESTED",
              StringFormat("intent=%s order=%I64u; waiting for broker ORDER_DELETE history confirmation",
                           intentId,orderTicket));
  }
//+------------------------------------------------------------------+
void ProcessResidualOrderDelete(const ulong orderTicket)
  {
   if(orderTicket==0 || !HistoryOrderSelect(orderTicket))
      return;
   string intentId=mgxOrderLifecycle.FindByOrderTicket(orderTicket);
   if(intentId=="")
      return;
   ENUM_ORDER_STATE state=(ENUM_ORDER_STATE)HistoryOrderGetInteger(orderTicket,ORDER_STATE);
   if(state!=ORDER_STATE_CANCELED)
      return;
   if(!mgxOrderLifecycle.Transition(intentId,"CANCELLED_PARTIAL",
                                    orderTicket,0,TRADE_RETCODE_DONE))
     {
      stateHealthy=false;
      AuditEvent("RESIDUAL_CANCEL_CONFIRMATION_FAILED",
                 StringFormat("intent=%s order=%I64u; canceled broker order could not be durably reconciled",
                              intentId,orderTicket));
      return;
     }
   AuditEvent("RESIDUAL_CANCEL_CONFIRMED",
              StringFormat("intent=%s order=%I64u; broker history confirms canceled residual; filled position remains unresolved",
                           intentId,orderTicket));
  }
//+------------------------------------------------------------------+

//+------------------------------------------------------------------+
//| Apply close proof outside the generic transaction/risk callback. |
//+------------------------------------------------------------------+
void ProcessIntentCloseEvidence(const string intentId,const long entryType,
                                const ulong orderTicket,const ulong dealTicket,
                                const ulong positionIdentifier)
  {
   if(entryType!=(long)DEAL_ENTRY_OUT &&
      entryType!=(long)DEAL_ENTRY_OUT_BY)
      return;
   if(intentId=="")
      return;
   if(ProveIntentPositionsClosed(intentId))
     {
      if(!mgxOrderLifecycle.Transition(intentId,"CLOSED",
                                       orderTicket,dealTicket,0))
        {
         stateHealthy=false;
         AuditEvent("POSITION_CLOSED_JOURNAL_TRANSITION_FAILED",
                    StringFormat("intent=%s position_id=%I64u; proof succeeded but durable close event failed",
                                 intentId,positionIdentifier));
         return;
        }
      AuditEvent("POSITION_CLOSED_PROVEN",
                 StringFormat("intent=%s position_id=%I64u; no matching live position or EA pending order and history volume reconciled",
                              intentId,positionIdentifier));
     }
   else
      AuditEvent("POSITION_CLOSE_NOT_PROVEN",
                 StringFormat("intent=%s position_id=%I64u; position, residual order, history or ledger still unresolved; lock retained",
                              intentId,positionIdentifier));
  }
//+------------------------------------------------------------------+

void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
  {
   if(trans.type==TRADE_TRANSACTION_ORDER_DELETE)
     {
      ProcessResidualOrderDelete(trans.order);
      return;
     }
   if(trans.type!=TRADE_TRANSACTION_DEAL_ADD || trans.deal==0 ||
      trans.symbol!=_Symbol)
      return;
   if(!HistoryDealSelect(trans.deal))
     {
      stateHealthy=false;
      AuditEvent("DEAL_HISTORY_UNAVAILABLE","Trade event deal history is not selectable; R-based management remains fail-closed");
      return;
     }
   long dealMagic=HistoryDealGetInteger(trans.deal,DEAL_MAGIC);
   string dealSymbol=HistoryDealGetString(trans.deal,DEAL_SYMBOL);
   if(dealSymbol!=_Symbol)
      return;

   long entryType=HistoryDealGetInteger(trans.deal,DEAL_ENTRY);
   double volume=HistoryDealGetDouble(trans.deal,DEAL_VOLUME);
   ulong positionIdentifier=(ulong)HistoryDealGetInteger(trans.deal,DEAL_POSITION_ID);
   string dealComment=HistoryDealGetString(trans.deal,DEAL_COMMENT);
   bool isExitDeal=(entryType==(long)DEAL_ENTRY_OUT ||
                    entryType==(long)DEAL_ENTRY_OUT_BY);
   if(dealMagic!=(long)InpMagicNumber && !isExitDeal)
      return;
   string lifecycleIntentId=mgxOrderLifecycle.FindByCorrelation(dealComment);
   if(lifecycleIntentId=="" && isExitDeal)
     {
      bool ambiguousPositionLink=false;
      lifecycleIntentId=FindIntentByPositionIdentifier(positionIdentifier,
                                                        ambiguousPositionLink);
      if(lifecycleIntentId!="")
         AuditEvent("DEAL_CORRELATED_BY_POSITION",
                    StringFormat("deal=%I64u position_id=%I64u; resolved through unique persisted position identifier",
                                 trans.deal,positionIdentifier));
      else if(dealMagic!=(long)InpMagicNumber && !ambiguousPositionLink)
         return; // Unrelated manual close; not an MGX intent.
      else if(ambiguousPositionLink)
        {
         stateHealthy=false;
         AuditEvent("DEAL_POSITION_CORRELATION_AMBIGUOUS",
                    StringFormat("deal=%I64u position_id=%I64u; journal evidence is ambiguous/corrupt; lock retained",
                                 trans.deal,positionIdentifier));
         return;
        }
     }
   if(lifecycleIntentId=="" && trans.order>0 && HistoryOrderSelect(trans.order))
     {
      string orderComment=HistoryOrderGetString(trans.order,ORDER_COMMENT);
      lifecycleIntentId=mgxOrderLifecycle.FindByCorrelation(orderComment);
      if(lifecycleIntentId!="")
         AuditEvent("DEAL_CORRELATED_BY_ORDER",
                    StringFormat("deal=%I64u order=%I64u; resolved using historical order comment",
                                 trans.deal,trans.order));
     }
   if(!PersistDealEvidence(trans.deal,trans.order,positionIdentifier,entryType,
                           volume,dealSymbol,dealComment,lifecycleIntentId))
     {
      stateHealthy=false;
      AuditEvent("DEAL_EVIDENCE_PERSIST_FAILED",
                 StringFormat("deal=%I64u order=%I64u position_id=%I64u; duplicate conflict, corrupt ledger or write failure",
                              trans.deal,trans.order,positionIdentifier));
      return;
     }
   if(lifecycleIntentId=="")
     {
      stateHealthy=false;
      AuditEvent("DEAL_INTENT_UNMAPPED",
                 StringFormat("deal=%I64u order=%I64u position_id=%I64u; comment did not resolve to an open intent; no automatic close/release",
                              trans.deal,trans.order,positionIdentifier));
     }
       else if(entryType==(long)DEAL_ENTRY_IN)
      {
       double cumulativeFill=0.0;
       if(!ReadCumulativeIntentFill(lifecycleIntentId,cumulativeFill) ||
          !mgxOrderLifecycle.RecordFillProgress(lifecycleIntentId,cumulativeFill,
                                                 trans.order,trans.deal))
         {
          stateHealthy=false;
          AuditEvent("CUMULATIVE_FILL_RECONCILIATION_FAILED",
                     StringFormat("intent=%s deal=%I64u order=%I64u; fill ledger could not be reconciled; lock retained",
                                  lifecycleIntentId,trans.deal,trans.order));
          return;
         }
       double requestedVolume=mgxOrderLifecycle.RequestedVolume(lifecycleIntentId);
       if(cumulativeFill>0.0 && cumulativeFill<requestedVolume-0.00000001)
          RequestPartialFillResidualCancel(lifecycleIntentId,trans.order,trans.deal);
      }
    else if(entryType==(long)DEAL_ENTRY_INOUT)
      {
       stateHealthy=false;
       AuditEvent("DEAL_ENTRY_INOUT_REQUIRES_RECONCILIATION",
                  StringFormat("intent=%s deal=%I64u order=%I64u; netting reversal is not aggregated as an opening fill",
                               lifecycleIntentId,trans.deal,trans.order));
       return;
      }
   ProcessIntentCloseEvidence(lifecycleIntentId,entryType,trans.order,
                              trans.deal,positionIdentifier);
   double price=HistoryDealGetDouble(trans.deal,DEAL_PRICE);
   double commission=HistoryDealGetDouble(trans.deal,DEAL_COMMISSION);
   double swap=HistoryDealGetDouble(trans.deal,DEAL_SWAP);
   double profit=HistoryDealGetDouble(trans.deal,DEAL_PROFIT);
   AuditEvent("DEAL_EVENT",StringFormat("deal=%I64u order=%I64u entry=%d volume=%.3f price=%.*f commission=%.2f swap=%.2f profit=%.2f",
              trans.deal,trans.order,(int)entryType,volume,_Digits,price,commission,swap,profit));

   // Only an opening/in-out deal may establish a missing initial-risk baseline.
   // Exit/partial-close deals must never reconstruct R from a potentially tightened SL.
   if((entryType==DEAL_ENTRY_IN || entryType==DEAL_ENTRY_INOUT) &&
      trans.position>0 && PositionSelectByTicket(trans.position))
     {
      ulong identifier=(ulong)PositionGetInteger(POSITION_IDENTIFIER);
      string riskKey=PositionRiskKey(identifier);
      if(!GlobalVariableCheck(riskKey))
        {
         double openPrice=PositionGetDouble(POSITION_PRICE_OPEN);
         double stopPrice=PositionGetDouble(POSITION_SL);
         if(stopPrice>0.0)
           {
            double initialRisk=MathAbs(openPrice-stopPrice);
            if(!MathIsValidNumber(initialRisk) || initialRisk<=0.0 ||
               GlobalVariableSet(riskKey,initialRisk)==0)
              {
               stateHealthy=false;
               AuditEvent("STATE_WRITE_FAILED","Could not persist initial risk from trade event");
              }
           }
         else
           {
            stateHealthy=false;
            if(GlobalVariableSet(riskKey,-1.0)==0)
               AuditEvent("STATE_WRITE_FAILED","Could not persist missing initial-risk sentinel");
            AuditEvent("INITIAL_RISK_UNAVAILABLE","Trade event position has no stop loss; R-based management disabled");
           }
        }
     }
  }
//+------------------------------------------------------------------+
void OnChartEvent(const int id,const long &lparam,const double &dparam,const string &sparam)
  {
   if(id==CHARTEVENT_OBJECT_CLICK)
     {
      for(int page=0;page<8;page++)
        {
         if(sparam==mgxPageButtons[page])
           {
            mgxPanelPage=page;
            ObjectSetInteger(0,sparam,OBJPROP_STATE,false);
            UpdatePanel();
            return;
           }
        }
     }
   // Chart controls are display-only in the MGX-central-authority stage.
   // No manual toggle, close request, or broker action is accepted here.
   if(id==CHARTEVENT_OBJECT_CLICK &&
      (sparam==buttonToggle || sparam==buttonClose))
      {
       runtimeEnabled=false;
       if(GlobalVariableCheck(pauseKey))
          GlobalVariableSet(pauseKey,1.0);
       AuditEvent("MGX_CHART_ACTION_BLOCKED",
                  "Manual chart actions are disabled; all terminal actions require a future authenticated MGX command");
       ObjectSetInteger(0,sparam,OBJPROP_STATE,false);
       UpdatePanel();
      }
  }
//+------------------------------------------------------------------+

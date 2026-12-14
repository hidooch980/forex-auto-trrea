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
// Versioned MGX -> EA inbound command contract (mgx/contracts/mgx_ea_command_v1.schema.json).
#define MGX_CONTRACT_VERSION "1.0"
// MGX release version (SemVer); must equal MGX_VERSION in mgx/versioning.py (parity-tested).
#define MGX_EA_VERSION "1.0.0-demo.1"

#include <Trade/Trade.mqh>
#include <Canvas\Canvas.mqh>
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

// Optional prop-firm rule overlays. Selecting one only adds restrictions.
enum ENUM_MGX_PROP_RULESET
  {
   MGX_PROP_NONE=0,
   MGX_PROP_SGB_PLAN_A=1,
   MGX_PROP_SGB_PLAN_B=2
  };

enum ENUM_MGX_SGB_PHASE
  {
   MGX_SGB_PHASE_1=1,
   MGX_SGB_PHASE_2=2,
   MGX_SGB_FUNDED=3
  };

enum ENUM_MGX_DB_LANG
  {
   MGX_DB_LANG_EN=0,
   MGX_DB_LANG_FA=1
  };

// REVERSE: the EA reorders right-to-left text itself (MT5 draws text left to right).
// NATIVE: pass shaped logical text, for a terminal that already applies bidi.
enum ENUM_MGX_DB_RTL
  {
   MGX_DB_RTL_REVERSE=0,
   MGX_DB_RTL_NATIVE=1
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

input group "08 - Strategy Tester only (opt-in; refused outside a single tester run)"
input bool               InpTesterAutoInitRiskState=false; // Seeds a fresh, tester-isolated durable risk snapshot. Ignored, audited and fail-closed on any chart.

input group "09 - Dashboard"
input bool               InpShowDashboard=true;        // Dark on-chart dashboard (display + guarded controls). Forced off in non-visual tester and optimization.
input ENUM_BASE_CORNER   InpDashboardCorner=CORNER_LEFT_UPPER; // Start corner when no saved position (drag the header to move)
input ENUM_MGX_DB_LANG   InpDashboardLanguage=MGX_DB_LANG_FA; // FA (Persian, right-to-left) or EN; the FA/EN chip toggles
input bool               InpDashboardPersianDigits=true; // FA: show Persian digits
input ENUM_MGX_DB_RTL    InpDashboardRtlMode=MGX_DB_RTL_REVERSE; // Keep REVERSE unless Persian text shows mirrored
input string             InpDashboardFontFa="Vazirmatn Medium"; // Body font (Vazirmatn, SIL OFL); falls back to Vazirmatn, then Tahoma
input string             InpDashboardFontFaBold="Vazirmatn SemiBold"; // Value/header font; falls back to Vazirmatn Bold, then Tahoma Bold
input string             InpDashboardFontEn="Segoe UI Semibold";
input double             InpDashboardScale=0.0; // 0 = auto (screen DPI, fit chart); 0.75 - 2.5

input group "10 - Prop rules: Sarmayegozar Bartar (SGB), stricter-only overlay"
input ENUM_MGX_PROP_RULESET InpPropRuleSet=MGX_PROP_NONE; // NONE, SGB Plan A or Plan B. Never unblocks PROP profiles
input ENUM_MGX_SGB_PHASE InpSgbPhase=MGX_SGB_PHASE_1;     // Phase 1, phase 2 or SGB (simulated-real) account
input double             InpPropInitialBalance=0.0;      // SGB account size (1000..200000); 0 = N/A (entries blocked)
input double             InpSgbDailyStopPercent=4.0;     // Buffer below SGB 5% daily limit (of 00:00 server balance)
input double             InpSgbTotalStopPercent=10.0;    // Buffer below SGB 12% static max drawdown (of initial balance)
input double             InpSgbOpenRiskCapPercent=2.5;   // Buffer below SGB 3% open-risk rule (1k-50k)
input double             InpSgbOpenRiskCapLargePercent=1.7; // Buffer below SGB 2% open-risk rule (100k/200k)
input bool               InpSgbAbusePenaltyActive=false; // SGB cut risk to 1% (50k/100k/200k misuse rule)
input double             InpSgbOpenRiskCapPenaltyPercent=0.8; // Buffer below the 1% penalty limit
input datetime           InpSgbPhaseFirstTradeTime=0;    // Plan A: phase deadline starts at first trade; 0 = N/A
input bool               InpSgbFridayWeekendWarning=true; // Audit a weekend-hold warning (execution is locked)
input int                InpSgbFridayWarnHour=20;        // Broker server hour on Friday
input int                InpSgbFxCloseHourFriday=22;     // Broker hour the global FX market closes (SGB example: 22)
input int                InpSgbFxOpenHourSunday=22;      // Broker hour the global FX market reopens
input string             InpSgbCryptoSymbolHints="BTC,ETH,LTC,XRP,BCH,SOL,ADA,DOGE,DOT,BNB,TRX,LINK,AVAX,XLM"; // Symbol prefixes treated as crypto (also SYMBOL_PATH containing "Crypto")

input group "11 - Device identity"
input string             InpExpectedDeviceId="";         // Empty = off. If set and different, new entries stay blocked (DEVICE_ID_MISMATCH)

CTrade trade;
CMGXOrderLifecycle mgxOrderLifecycle;
int fastHandle=INVALID_HANDLE;
int slowHandle=INVALID_HANDLE;
int rsiHandle=INVALID_HANDLE;
int atrHandle=INVALID_HANDLE;
bool runtimeEnabled=false;
bool mgxCommandChannelWarningReported=false;
// Audit-only de-duplication for repeated DURABLE_RISK_STATE_RELOAD_FAILED.
// This never changes the fail-closed decision: dailyStateHealthy stays false
// and new entries stay blocked on every tick while the snapshot is unavailable.
#define MGX_RELOAD_FAIL_AUDIT_INTERVAL_SEC 60
bool     durableReloadFailAuditActive=false;
datetime durableReloadFailLastAuditAt=0;
long     durableReloadFailSuppressed=0;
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
// Strategy Tester runs use a separate durable-state namespace so a tester run can
// never read, overwrite or create the snapshot that a real/demo chart loads.
// Real/demo charts keep the exact historical name "MGX_RiskState_...".
#define MGX_LIVE_RISK_STATE_PREFIX   "MGX_RiskState_"
#define MGX_TESTER_RISK_STATE_PREFIX "MGX_TesterRiskState_"
//+------------------------------------------------------------------+
bool MGX_IsStrategyTesterRun()
  {
   return(MQLInfoInteger(MQL_TESTER)!=0);
  }
//+------------------------------------------------------------------+
string RiskStatePrefix()
  {
   return(MGX_IsStrategyTesterRun() ? MGX_TESTER_RISK_STATE_PREFIX : MGX_LIVE_RISK_STATE_PREFIX);
  }
//+------------------------------------------------------------------+
string RiskStateFileName()
  {
   return(RiskStatePrefix()+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
          (string)InpMagicNumber+"_"+RiskScopeHash()+".csv");
  }
//+------------------------------------------------------------------+
string RiskStateLockName()
  {
   return(RiskStatePrefix()+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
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
//@@MGX_DB_VIEW_BEGIN
//+------------------------------------------------------------------+
//| MGX dashboard VIEW (display only). Pure drawing + Persian text:  |
//| no account, order or risk-state access lives here; the model     |
//| globals below are filled by MGXDbCollect(). Theme = the          |
//| MGX_DB_C_* ARGB constants. This region is also compiled by the    |
//| Python tests/preview through a small C++ shim, so it sticks to a |
//| C-like MQL5 subset (static arrays, no classes of its own).        |
//+------------------------------------------------------------------+
#define MGX_DB_W           620
#define MGX_DB_PAD         16
#define MGX_DB_GAP         8
#define MGX_DB_RADIUS      10
#define MGX_DB_HEAD_H      66
#define MGX_DB_STATUS_H    66
#define MGX_DB_TAB_H       48
#define MGX_DB_BODY_H      308
#define MGX_DB_VOTE_H      72
#define MGX_DB_CTRL_H      100
#define MGX_DB_FOOT_H      26
// Type scale: em px at 96 dpi (minimum 14). FA uses the same ems; fonts are sized by em.
#define MGX_DB_FS_SM       14
#define MGX_DB_FS_MD       16
#define MGX_DB_FS_LG       20
#define MGX_DB_FS_TITLE    20
#define MGX_DB_FS_XL       24
#define MGX_DB_FS_BIG      28
#define MGX_DB_EVENTS      10
#define MGX_DB_SPARK_N     120
#define MGX_DB_MAX_HITS    32
#define MGX_DB_TAB_OVERVIEW 0
#define MGX_DB_TAB_RISK     1
#define MGX_DB_TAB_PROP     2
#define MGX_DB_TAB_POS      3
#define MGX_DB_TAB_PERF     4
#define MGX_DB_TAB_EVENTS   5
#define MGX_DB_TAB_DEVICE   6
#define MGX_DB_TAB_SESS     7
#define MGX_DB_TAB_VOTE     8
#define MGX_DB_TABS         9
#define MGX_DB_DASH        "\x2014"
// Theme: emerald accent on deep charcoal (ARGB).
#define MGX_DB_C_BG        0xFF121417
#define MGX_DB_C_HEAD_TOP  0xFF1C2227
#define MGX_DB_C_CARD      0xFF1A1D21
#define MGX_DB_C_CARD2     0xFF22262B
#define MGX_DB_C_LINE      0xFF2A2F36
#define MGX_DB_C_TRACK     0xFF2A2F36
#define MGX_DB_C_TEXT      0xFFF2F4F5
#define MGX_DB_C_MUTED     0xFFB8C0C8
#define MGX_DB_C_ACCENT    0xFF10B981
#define MGX_DB_C_ACCENT_BG 0xFF0D3328
#define MGX_DB_C_AMBER     0xFFF59E0B
#define MGX_DB_C_AMBER_BG  0xFF3A2A0A
#define MGX_DB_C_RED       0xFFFF7B7B
#define MGX_DB_C_RED_BG    0xFF3B1517
#define MGX_DB_C_BTN_OFF   0xFF23272D
#define MGX_DB_C_BTN_OFF_T 0xFFA9B2BC
#define MGX_DB_C_BLUE      0xFF60A5FA

//@@MGX_DB_STRINGS_BEGIN
// Generated by mt5/tools/mgx_dashboard_strings.py; do not edit by hand.
enum ENUM_MGX_DB_STR
  {
   MGX_S_TITLE=0,
   MGX_S_PILL_LOCKED=1,
   MGX_S_PILL_SAFE=2,
   MGX_S_PILL_ARMED=3,
   MGX_S_TAB_OVERVIEW=4,
   MGX_S_TAB_RISK=5,
   MGX_S_TAB_PROP=6,
   MGX_S_TAB_POS=7,
   MGX_S_TAB_PERF=8,
   MGX_S_TAB_EVENTS=9,
   MGX_S_TAB_DEVICE=10,
   MGX_S_TAB_SESS=11,
   MGX_S_TAB_VOTE=12,
   MGX_S_BALANCE=13,
   MGX_S_EQUITY=14,
   MGX_S_DAY_PL=15,
   MGX_S_MARGIN_LEVEL=16,
   MGX_S_STATUS=17,
   MGX_S_PROFILE=18,
   MGX_S_ACCOUNT=19,
   MGX_S_HEDGING=20,
   MGX_S_LIVE_SPREAD=21,
   MGX_S_EQUITY_CURVE=22,
   MGX_S_DAILY_DD=23,
   MGX_S_TOTAL_DD=24,
   MGX_S_LIMIT=25,
   MGX_S_OPEN_RISK=26,
   MGX_S_BUDGET=27,
   MGX_S_DURABLE=28,
   MGX_S_EXPOSURE=29,
   MGX_S_NO_POSITIONS=30,
   MGX_S_SYMBOL=31,
   MGX_S_SIDE=32,
   MGX_S_LOTS=33,
   MGX_S_PL=34,
   MGX_S_SL=35,
   MGX_S_TP=36,
   MGX_S_BUY=37,
   MGX_S_SELL=38,
   MGX_S_TODAY=39,
   MGX_S_WEEK=40,
   MGX_S_MONTH=41,
   MGX_S_WINRATE=42,
   MGX_S_PF=43,
   MGX_S_TRADES=44,
   MGX_S_MAXDD=45,
   MGX_S_NO_DEALS=46,
   MGX_S_EVENTS_TITLE=47,
   MGX_S_NO_EVENTS=48,
   MGX_S_DEVICE_ID=49,
   MGX_S_DEVICE_CHECK=50,
   MGX_S_TERMINAL=51,
   MGX_S_BROKER=52,
   MGX_S_BUILD=53,
   MGX_S_MOBILE=54,
   MGX_S_MOBILE_VAL=55,
   MGX_S_NOT_HW=56,
   MGX_S_SESSIONS=57,
   MGX_S_SYDNEY=58,
   MGX_S_TOKYO=59,
   MGX_S_LONDON=60,
   MGX_S_NEWYORK=61,
   MGX_S_OPEN=62,
   MGX_S_CLOSED=63,
   MGX_S_SERVER_TIME=64,
   MGX_S_TEHRAN_TIME=65,
   MGX_S_VOTERS=66,
   MGX_S_SHADOW=67,
   MGX_S_V_TREND=68,
   MGX_S_V_MOM=69,
   MGX_S_V_STRUCT=70,
   MGX_S_V_DXY=71,
   MGX_S_V_VOL=72,
   MGX_S_V_SESS=73,
   MGX_S_V_SPREAD=74,
   MGX_S_V_NEWS=75,
   MGX_S_ST_BUY=76,
   MGX_S_ST_SELL=77,
   MGX_S_ST_NEUTRAL=78,
   MGX_S_ST_OK=79,
   MGX_S_ST_BLOCK=80,
   MGX_S_ST_WAIT=81,
   MGX_S_Q_AGREE=82,
   MGX_S_Q_DIR=83,
   MGX_S_Q_CONF=84,
   MGX_S_Q_RULE=85,
   MGX_S_F_WAIT=86,
   MGX_S_F_NO_TRADE=87,
   MGX_S_F_RISK_VETO=88,
   MGX_S_F_WOULD_BUY=89,
   MGX_S_F_WOULD_SELL=90,
   MGX_S_PAUSE=91,
   MGX_S_PAUSED_BTN=92,
   MGX_S_RESUME=93,
   MGX_S_CLOSE_ALL=94,
   MGX_S_CLOSE_WIN=95,
   MGX_S_CLOSE_LOSS=96,
   MGX_S_LOCKED_TAG=97,
   MGX_S_NO_PATH_TAG=98,
   MGX_S_FOOT=99,
   MGX_S_SGB_TITLE=100,
   MGX_S_SGB_PLAN=101,
   MGX_S_SGB_INIT=102,
   MGX_S_SGB_DAY=103,
   MGX_S_SGB_TOT=104,
   MGX_S_SGB_RISK=105,
   MGX_S_SGB_TGT=106,
   MGX_S_SGB_DAYS=107,
   MGX_S_SGB_WKND=108,
   MGX_S_SGB_AUTO=109,
   MGX_S_SGB_PROHIBITED=110,
   MGX_S_WARNINGS=111,
   MGX_S_NA=112,
   MGX_S_OK=113,
   MGX_S_PAUSED=114,
   MGX_S_RUNNING=115,
   MGX_S_EXEC=116,
   MGX_S_PROFILE_CHIP=117,
   MGX_S_RISK_CHIP=118,
   MGX_S_PAUSE_CHIP=119,
   MGX_S_LOCKED=120,
   MGX_S_BLOCKED=121,
   MGX_S_VERIFIED=122,
   MGX_S_NOT_VERIFIED=123,
   MGX_S_DEGRADED=124,
   MGX_S_UNAVAILABLE=125,
   MGX_S_TESTER_INIT=126,
   MGX_S_MATCH=127,
   MGX_S_MISMATCH=128,
   MGX_S_NOT_SET=129,
   MGX_S_NO_SL=130,
   MGX_S_VOTERS_NOTE=131,
   MGX_S_NONE=132,
   MGX_S_NO_TARGET=133,
   MGX_S_NO_LIMIT=134,
   MGX_S_NO_DEADLINE=135,
   MGX_S_FX_OPEN=136,
   MGX_S_FX_CLOSED=137,
   MGX_S_CRYPTO_BLOCKED=138,
   MGX_S_NO_MARGIN=139,
   MGX_S_NO_QUOTE=140,
   MGX_S_SET_INITIAL=141,
   MGX_S_SET_FIRST=142,
   MGX_S_DAILY_LOCK=143,
   MGX_S_DD_LOCK=144,
   MGX_S_CORE_LINK=145,
   MGX_S_CONFIRM=146,
   MGX_S_DEMO_ONLY=147,
   MGX_S_NO_DATA=148,
   MGX_S_COUNT=149
  };
string mgxDbStrEn[MGX_S_COUNT]=
  {
   "MGX Risk Manager",
   "DEMO-ONLY | EXECUTION LOCKED",
   "SAFE / PAUSED",
   "ARMED",
   "Overview",
   "Risk",
   "Prop",
   "Trades",
   "Stats",
   "Log",
   "Device",
   "Market",
   "Votes",
   "Balance",
   "Equity",
   "Day P/L",
   "Margin level",
   "Status",
   "Active profile",
   "Account / server",
   "Hedging account",
   "Live spread",
   "Equity curve (closed deals)",
   "Daily drawdown",
   "Total drawdown",
   "limit",
   "Open risk (to SL)",
   "Daily risk budget left",
   "Durable risk state",
   "Exposure by symbol",
   "No open positions",
   "Symbol",
   "Side",
   "Lots",
   "P/L",
   "SL",
   "TP",
   "BUY",
   "SELL",
   "Today",
   "This week",
   "This month",
   "Win rate (90d)",
   "Profit factor (90d)",
   "Closed trades (90d)",
   "Max drawdown (90d)",
   "No closed deals yet",
   "Latest audit events",
   "No events in this session",
   "Device ID (terminal hash)",
   "Expected device",
   "Terminal",
   "Broker / company",
   "Terminal build",
   "Mobile pairing",
   "Control Center QR (read-only)",
   "Installation hash, not a hardware ID",
   "Market sessions",
   "Sydney",
   "Tokyo",
   "London",
   "New York",
   "OPEN",
   "CLOSED",
   "Server",
   "Tehran",
   "Consensus voters",
   "SHADOW \x2014 signal only",
   "Trend",
   "Momentum",
   "Structure",
   "DXY",
   "Volatility",
   "Session",
   "Spread",
   "News",
   "BUY",
   "SELL",
   "NEUTRAL",
   "OK",
   "BLOCK",
   "waiting",
   "Agree",
   "Directional",
   "Confidence",
   "Rule: 6/8 agree | 3/4 directional | conf 0.55+",
   "Waiting for bars",
   "NO TRADE",
   "RISK VETO",
   "WOULD BUY",
   "WOULD SELL",
   "PAUSE NEW ENTRIES",
   "ENTRIES PAUSED",
   "RESUME ENTRIES",
   "CLOSE ALL",
   "CLOSE WIN",
   "CLOSE LOSS",
   "[LOCKED]",
   "[NO ORDER PATH]",
   "Order actions are refused and audited while locked.",
   "PROP RULES - SGB (SARMAYEGOZAR BARTAR)",
   "Plan / phase",
   "Initial balance",
   "Daily floor 5% / buffer",
   "Total floor 12% / buffer",
   "Open risk now / cap",
   "Profit target progress",
   "Days used / left",
   "Weekend / crypto",
   "Automated entries",
   "PROHIBITED BY SGB",
   "Warnings",
   "N/A",
   "OK",
   "PAUSED",
   "RUNNING",
   "Execution",
   "Profile",
   "Risk state",
   "Entries",
   "LOCKED",
   "BLOCKED",
   "VERIFIED (HEDGING)",
   "NOT VERIFIED",
   "DEGRADED (entries blocked)",
   "UNAVAILABLE (fail-closed)",
   "OK (TESTER AUTO-INIT)",
   "MATCH",
   "MISMATCH",
   "NOT SET",
   "no SL",
   "Consensus engine not connected - no votes shown",
   "NONE",
   "No target (SGB account)",
   "No time limit (Plan B)",
   "No deadline (SGB account)",
   "FX OPEN",
   "FX CLOSED",
   "CRYPTO BLOCKED",
   "N/A (no margin in use)",
   "N/A (no valid quote)",
   "N/A (set InpPropInitialBalance)",
   "N/A (set first trade)",
   "DAILY LOCK",
   "DRAWDOWN LOCK",
   "MGX CORE LINK: DISCONNECTED / NOT IMPLEMENTED",
   "CONFIRM",
   "DEMO",
   "NO DATA"
  };
string mgxDbStrFa[MGX_S_COUNT]=
  {
   "\x0645\x062f\x06cc\x0631\x06cc\x062a \x0631\x06cc\x0633\x06a9 MGX",
   "\x0641\x0642\x0637 \x062f\x0645\x0648 | \x0627\x062c\x0631\x0627 \x0642\x0641\x0644 \x0627\x0633\x062a",
   "\x0627\x06cc\x0645\x0646 / \x0645\x062a\x0648\x0642\x0641",
   "\x0641\x0639\x0627\x0644",
   "\x0646\x0645\x0627\x06cc \x06a9\x0644\x06cc",
   "\x0631\x06cc\x0633\x06a9",
   "\x067e\x0631\x0627\x067e",
   "\x067e\x0648\x0632\x06cc\x0634\x0646\x200c\x0647\x0627",
   "\x0639\x0645\x0644\x06a9\x0631\x062f",
   "\x0631\x0648\x06cc\x062f\x0627\x062f\x0647\x0627",
   "\x062f\x0633\x062a\x06af\x0627\x0647",
   "\x0633\x0634\x0646\x200c\x0647\x0627",
   "\x0627\x062c\x0645\x0627\x0639",
   "\x0645\x0648\x062c\x0648\x062f\x06cc",
   "\x0627\x06a9\x0648\x06cc\x06cc\x062a\x06cc",
   "\x0633\x0648\x062f/\x0632\x06cc\x0627\x0646 \x0627\x0645\x0631\x0648\x0632",
   "\x0633\x0637\x062d \x0645\x0627\x0631\x062c\x06cc\x0646",
   "\x0648\x0636\x0639\x06cc\x062a",
   "\x067e\x0631\x0648\x0641\x0627\x06cc\x0644 \x0641\x0639\x0627\x0644",
   "\x062d\x0633\x0627\x0628 / \x0633\x0631\x0648\x0631",
   "\x062d\x0633\x0627\x0628 \x0647\x062c\x06cc\x0646\x06af",
   "\x0627\x0633\x067e\x0631\x062f \x0644\x062d\x0638\x0647\x200c\x0627\x06cc",
   "\x0645\x0646\x062d\x0646\x06cc \x0627\x06a9\x0648\x06cc\x06cc\x062a\x06cc (\x0645\x0639\x0627\x0645\x0644\x0627\x062a \x0628\x0633\x062a\x0647)",
   "\x0627\x0641\x062a \x0631\x0648\x0632\x0627\x0646\x0647",
   "\x0627\x0641\x062a \x06a9\x0644",
   "\x062d\x062f",
   "\x0631\x06cc\x0633\x06a9 \x0628\x0627\x0632 (\x062a\x0627 \x062d\x062f \x0636\x0631\x0631)",
   "\x0628\x0648\x062f\x062c\x0647 \x0631\x06cc\x0633\x06a9 \x0628\x0627\x0642\x06cc\x200c\x0645\x0627\x0646\x062f\x0647 \x0627\x0645\x0631\x0648\x0632",
   "\x0648\x0636\x0639\x06cc\x062a \x067e\x0627\x06cc\x062f\x0627\x0631 \x0631\x06cc\x0633\x06a9",
   "\x062d\x062c\x0645 \x0628\x0627\x0632 \x0628\x0647 \x062a\x0641\x06a9\x06cc\x06a9 \x0646\x0645\x0627\x062f",
   "\x067e\x0648\x0632\x06cc\x0634\x0646 \x0628\x0627\x0632\x06cc \x0648\x062c\x0648\x062f \x0646\x062f\x0627\x0631\x062f",
   "\x0646\x0645\x0627\x062f",
   "\x062c\x0647\x062a",
   "\x062d\x062c\x0645",
   "\x0633\x0648\x062f/\x0632\x06cc\x0627\x0646",
   "\x062d\x062f \x0636\x0631\x0631",
   "\x062d\x062f \x0633\x0648\x062f",
   "\x062e\x0631\x06cc\x062f",
   "\x0641\x0631\x0648\x0634",
   "\x0627\x0645\x0631\x0648\x0632",
   "\x0627\x06cc\x0646 \x0647\x0641\x062a\x0647",
   "\x0627\x06cc\x0646 \x0645\x0627\x0647",
   "\x0646\x0631\x062e \x0628\x0631\x062f (90 \x0631\x0648\x0632)",
   "\x0641\x0627\x06a9\x062a\x0648\x0631 \x0633\x0648\x062f (90 \x0631\x0648\x0632)",
   "\x0645\x0639\x0627\x0645\x0644\x0627\x062a \x0628\x0633\x062a\x0647 (90 \x0631\x0648\x0632)",
   "\x0628\x06cc\x0634\x062a\x0631\x06cc\x0646 \x0627\x0641\x062a (90 \x0631\x0648\x0632)",
   "\x0647\x0646\x0648\x0632 \x0645\x0639\x0627\x0645\x0644\x0647 \x0628\x0633\x062a\x0647\x200c\x0627\x06cc \x0646\x06cc\x0633\x062a",
   "\x0622\x062e\x0631\x06cc\x0646 \x0631\x0648\x06cc\x062f\x0627\x062f\x0647\x0627\x06cc \x062b\x0628\x062a\x200c\x0634\x062f\x0647",
   "\x062f\x0631 \x0627\x06cc\x0646 \x0646\x0634\x0633\x062a \x0631\x0648\x06cc\x062f\x0627\x062f\x06cc \x062b\x0628\x062a \x0646\x0634\x062f\x0647",
   "\x0634\x0646\x0627\x0633\x0647 \x062f\x0633\x062a\x06af\x0627\x0647 (\x0647\x0634 \x062a\x0631\x0645\x06cc\x0646\x0627\x0644)",
   "\x062f\x0633\x062a\x06af\x0627\x0647 \x0645\x0648\x0631\x062f \x0627\x0646\x062a\x0638\x0627\x0631",
   "\x062a\x0631\x0645\x06cc\x0646\x0627\x0644",
   "\x0628\x0631\x0648\x06a9\x0631 / \x0634\x0631\x06a9\x062a",
   "\x0646\x0633\x062e\x0647 \x062a\x0631\x0645\x06cc\x0646\x0627\x0644",
   "\x0627\x062a\x0635\x0627\x0644 \x06af\x0648\x0634\x06cc",
   "QR \x062f\x0631 Control Center (\x0641\x0642\x0637 \x062e\x0648\x0627\x0646\x062f\x0646\x06cc)",
   "\x0647\x0634 \x0646\x0635\x0628 MT5\x060c \x0646\x0647 \x0634\x0646\x0627\x0633\x0647 \x0633\x062e\x062a\x200c\x0627\x0641\x0632\x0627\x0631",
   "\x0633\x0634\x0646\x200c\x0647\x0627\x06cc \x0628\x0627\x0632\x0627\x0631",
   "\x0633\x06cc\x062f\x0646\x06cc",
   "\x062a\x0648\x06a9\x06cc\x0648",
   "\x0644\x0646\x062f\x0646",
   "\x0646\x06cc\x0648\x06cc\x0648\x0631\x06a9",
   "\x0628\x0627\x0632",
   "\x0628\x0633\x062a\x0647",
   "\x0633\x0631\x0648\x0631",
   "\x062a\x0647\x0631\x0627\x0646",
   "\x0631\x0623\x06cc\x200c\x062f\x0647\x0646\x062f\x0647\x200c\x0647\x0627\x06cc \x0627\x062c\x0645\x0627\x0639",
   "\x0633\x0627\x06cc\x0647 \x2014 \x0641\x0642\x0637 \x0633\x06cc\x06af\x0646\x0627\x0644",
   "\x0631\x0648\x0646\x062f",
   "\x0645\x0648\x0645\x0646\x062a\x0648\x0645",
   "\x0633\x0627\x062e\x062a\x0627\x0631",
   "DXY",
   "\x0646\x0648\x0633\x0627\x0646",
   "\x0633\x0634\x0646",
   "\x0627\x0633\x067e\x0631\x062f",
   "\x0627\x062e\x0628\x0627\x0631",
   "\x062e\x0631\x06cc\x062f",
   "\x0641\x0631\x0648\x0634",
   "\x062e\x0646\x062b\x06cc",
   "\x062a\x0623\x06cc\x06cc\x062f",
   "\x0645\x0633\x062f\x0648\x062f",
   "\x062f\x0631 \x0627\x0646\x062a\x0638\x0627\x0631",
   "\x0645\x0648\x0627\x0641\x0642",
   "\x062c\x0647\x062a\x200c\x062f\x0627\x0631",
   "\x0627\x0637\x0645\x06cc\x0646\x0627\x0646",
   "\x0642\x0627\x0639\x062f\x0647: \x06f6/\x06f8 \x0645\x0648\x0627\x0641\x0642 | \x06f3/\x06f4 \x062c\x0647\x062a\x200c\x062f\x0627\x0631 | \x0627\x0637\x0645\x06cc\x0646\x0627\x0646 \x06f0\x066b\x06f5\x06f5+",
   "\x062f\x0631 \x0627\x0646\x062a\x0638\x0627\x0631 \x06a9\x0646\x062f\x0644",
   "\x0628\x062f\x0648\x0646 \x0645\x0639\x0627\x0645\x0644\x0647",
   "\x0648\x062a\x0648\x06cc \x0631\x06cc\x0633\x06a9",
   "\x062e\x0631\x06cc\x062f \x0641\x0631\x0636\x06cc",
   "\x0641\x0631\x0648\x0634 \x0641\x0631\x0636\x06cc",
   "\x062a\x0648\x0642\x0641 \x0648\x0631\x0648\x062f\x0647\x0627\x06cc \x062c\x062f\x06cc\x062f",
   "\x0648\x0631\x0648\x062f\x0647\x0627 \x0645\x062a\x0648\x0642\x0641 \x0627\x0633\x062a",
   "\x0627\x062f\x0627\x0645\x0647 \x0648\x0631\x0648\x062f\x0647\x0627",
   "\x0628\x0633\x062a\x0646 \x0647\x0645\x0647",
   "\x0628\x0633\x062a\x0646 \x0633\x0648\x062f\x0647\x0627",
   "\x0628\x0633\x062a\x0646 \x0636\x0631\x0631\x0647\x0627",
   "[\x0642\x0641\x0644]",
   "[\x0628\x062f\x0648\x0646 \x0645\x0633\x06cc\x0631 \x0633\x0641\x0627\x0631\x0634]",
   "\x062f\x0633\x062a\x0648\x0631\x0647\x0627\x06cc \x0645\x0639\x0627\x0645\x0644\x0627\x062a\x06cc \x062f\x0631 \x062d\x0627\x0644\x062a \x0642\x0641\x0644 \x0631\x062f \x0648 \x062b\x0628\x062a \x0645\x06cc\x200c\x0634\x0648\x0646\x062f.",
   "\x0642\x0648\x0627\x0646\x06cc\x0646 \x067e\x0631\x0627\x067e \x0633\x0631\x0645\x0627\x06cc\x0647\x200c\x06af\x0630\x0627\x0631 \x0628\x0631\x062a\x0631 (SGB)",
   "\x067e\x0644\x0646 / \x0641\x0627\x0632",
   "\x0645\x0648\x062c\x0648\x062f\x06cc \x0627\x0648\x0644\x06cc\x0647",
   "\x06a9\x0641 \x0631\x0648\x0632\x0627\x0646\x0647 5% / \x0628\x0627\x0641\x0631",
   "\x06a9\x0641 \x06a9\x0644 12% / \x0628\x0627\x0641\x0631",
   "\x0631\x06cc\x0633\x06a9 \x0628\x0627\x0632 / \x0633\x0642\x0641",
   "\x067e\x06cc\x0634\x0631\x0641\x062a \x062a\x0627\x0631\x06af\x062a \x0633\x0648\x062f",
   "\x0631\x0648\x0632\x0647\x0627\x06cc \x06af\x0630\x0634\x062a\x0647 / \x0628\x0627\x0642\x06cc",
   "\x0622\x062e\x0631 \x0647\x0641\x062a\x0647 / \x06a9\x0631\x06cc\x067e\x062a\x0648",
   "\x0648\x0631\x0648\x062f \x062e\x0648\x062f\x06a9\x0627\x0631",
   "\x0645\x0645\x0646\x0648\x0639 \x0637\x0628\x0642 \x0642\x0648\x0627\x0646\x06cc\x0646 SGB",
   "\x0647\x0634\x062f\x0627\x0631\x0647\x0627",
   "\x0646\x0627\x0645\x0634\x062e\x0635",
   "\x0633\x0627\x0644\x0645",
   "\x0645\x062a\x0648\x0642\x0641",
   "\x062f\x0631 \x062d\x0627\x0644 \x0627\x062c\x0631\x0627",
   "\x0627\x062c\x0631\x0627",
   "\x067e\x0631\x0648\x0641\x0627\x06cc\x0644",
   "\x0648\x0636\x0639\x06cc\x062a \x0631\x06cc\x0633\x06a9",
   "\x0648\x0631\x0648\x062f\x0647\x0627",
   "\x0642\x0641\x0644",
   "\x0645\x0633\x062f\x0648\x062f",
   "\x062a\x0623\x06cc\x06cc\x062f\x0634\x062f\x0647 (\x0647\x062c\x06cc\x0646\x06af)",
   "\x062a\x0623\x06cc\x06cc\x062f \x0646\x0634\x062f\x0647",
   "\x0646\x0627\x0642\x0635 (\x0648\x0631\x0648\x062f \x0645\x0633\x062f\x0648\x062f)",
   "\x062f\x0631 \x062f\x0633\x062a\x0631\x0633 \x0646\x06cc\x0633\x062a (\x0642\x0641\x0644 \x0627\x06cc\x0645\x0646)",
   "\x0633\x0627\x0644\x0645 (\x0631\x0627\x0647\x200c\x0627\x0646\x062f\x0627\x0632\x06cc \x062a\x0633\x062a\x0631)",
   "\x0645\x0637\x0627\x0628\x0642",
   "\x0639\x062f\x0645 \x062a\x0637\x0627\x0628\x0642",
   "\x062a\x0646\x0638\x06cc\x0645 \x0646\x0634\x062f\x0647",
   "\x0628\x062f\x0648\x0646 \x062d\x062f \x0636\x0631\x0631",
   "\x0645\x0648\x062a\x0648\x0631 \x0627\x062c\x0645\x0627\x0639 \x0648\x0635\x0644 \x0646\x06cc\x0633\x062a\x061b \x0631\x0623\x06cc \x0633\x0627\x062e\x062a\x06af\x06cc \x0646\x0645\x0627\x06cc\x0634 \x062f\x0627\x062f\x0647 \x0646\x0645\x06cc\x200c\x0634\x0648\x062f",
   "\x0646\x062f\x0627\x0631\x062f",
   "\x0628\x062f\x0648\x0646 \x062a\x0627\x0631\x06af\x062a (\x062d\x0633\x0627\x0628 SGB)",
   "\x0628\x062f\x0648\x0646 \x0645\x062d\x062f\x0648\x062f\x06cc\x062a \x0632\x0645\x0627\x0646\x06cc (\x067e\x0644\x0646 B)",
   "\x0628\x062f\x0648\x0646 \x0645\x0647\x0644\x062a (\x062d\x0633\x0627\x0628 SGB)",
   "\x0641\x0627\x0631\x06a9\x0633 \x0628\x0627\x0632",
   "\x0641\x0627\x0631\x06a9\x0633 \x0628\x0633\x062a\x0647",
   "\x06a9\x0631\x06cc\x067e\x062a\x0648 \x0645\x0633\x062f\x0648\x062f",
   "\x0646\x0627\x0645\x0634\x062e\x0635 (\x0645\x0627\x0631\x062c\x06cc\x0646 \x062f\x0631\x06af\x06cc\x0631 \x0646\x06cc\x0633\x062a)",
   "\x0646\x0627\x0645\x0634\x062e\x0635 (\x0642\x06cc\x0645\x062a \x0645\x0639\x062a\x0628\x0631 \x0646\x06cc\x0633\x062a)",
   "\x0646\x0627\x0645\x0634\x062e\x0635 (InpPropInitialBalance \x0631\x0627 \x062a\x0646\x0638\x06cc\x0645 \x06a9\x0646\x06cc\x062f)",
   "\x0646\x0627\x0645\x0634\x062e\x0635 (\x0632\x0645\x0627\x0646 \x0627\x0648\x0644\x06cc\x0646 \x0645\x0639\x0627\x0645\x0644\x0647 \x0631\x0627 \x062a\x0646\x0638\x06cc\x0645 \x06a9\x0646\x06cc\x062f)",
   "\x0642\x0641\x0644 \x0631\x0648\x0632\x0627\x0646\x0647",
   "\x0642\x0641\x0644 \x0627\x0641\x062a",
   "\x0627\x062a\x0635\x0627\x0644 MGX Core: \x0642\x0637\x0639 / \x067e\x06cc\x0627\x062f\x0647\x200c\x0633\x0627\x0632\x06cc \x0646\x0634\x062f\x0647",
   "\x062a\x0627\x06cc\x06cc\x062f",
   "\x062f\x0645\x0648",
   "\x0628\x062f\x0648\x0646 \x062f\x0627\x062f\x0647"
  };
//@@MGX_DB_STRINGS_END

CCanvas mgxDbCanvas;
// --- view settings -------------------------------------------------
int    mgxDbLang=1;               // 1 = FA (RTL), 0 = EN
bool   mgxDbPersianDigits=true;
bool   mgxDbRtlReorder=true;      // false = terminal already applies bidi
string mgxDbFontFa="Tahoma";
string mgxDbFontEn="Segoe UI";
int    mgxDbTab=MGX_DB_TAB_OVERVIEW;
bool   mgxDbMinimized=false;
bool   mgxDbPropVisible=false;
int    mgxDbH=0;
string mgxDbVersion="";
string mgxDbSymbol="";
// --- model (display strings; levels 0=ok 1=warning 2=locked 3=muted) ---
int    mgxDbPillStr=0;
int    mgxDbPillLevel=2;
string mgxDbChipVal[4];
int    mgxDbChipLevel[4];
string mgxDbBalance="";
string mgxDbEquity="";
string mgxDbDayPl="";
int    mgxDbDayPlLevel=3;
string mgxDbMargin="";
string mgxDbInfoVal[5];
int    mgxDbInfoLevel[5];
double mgxDbSpark[MGX_DB_SPARK_N];
int    mgxDbSparkN=0;
double mgxDbDdFrac[2];
double mgxDbDdMark[2];
string mgxDbDdMain[2];
string mgxDbDdSub[2];
double mgxDbOpenRiskFrac=-1.0;
string mgxDbOpenRiskTxt="";
int    mgxDbOpenRiskLevel=3;
string mgxDbBudget="";
string mgxDbExpSym[3];
string mgxDbExpTxt[3];
double mgxDbExpFrac[3];
int    mgxDbExpLevel[3];
int    mgxDbExpN=0;
string mgxDbPropVal[9];
int    mgxDbPropLevel[9];
double mgxDbPropFrac[9];
string mgxDbPropWarn="";
string mgxDbPosCell[9][6];
int    mgxDbPosLevel[9];
int    mgxDbPosN=0;
string mgxDbPerfVal[3];
int    mgxDbPerfLevel[3];
string mgxDbPerfStat[4];
bool   mgxDbPerfHasDeals=false;
double mgxDbPerfSpark[MGX_DB_SPARK_N];
int    mgxDbPerfSparkN=0;
string mgxDbEvtTime[MGX_DB_EVENTS];
string mgxDbEvtName[MGX_DB_EVENTS];
string mgxDbEvtDetail[MGX_DB_EVENTS];
int    mgxDbEvtCount=0;
int    mgxDbEvtHead=0;
string mgxDbDevVal[8];
int    mgxDbDevLevel[8];
int    mgxDbSessOpen[4];
string mgxDbSessTime[4];
string mgxDbServerTime="";
string mgxDbTehranTime="";
bool   mgxDbPausedNow=true;
bool   mgxDbLockedNow=true;
// --- hit regions (panel-relative pixels) --------------------------
string mgxDbHitKey[MGX_DB_MAX_HITS];
int    mgxDbHitX1[MGX_DB_MAX_HITS];
int    mgxDbHitY1[MGX_DB_MAX_HITS];
int    mgxDbHitX2[MGX_DB_MAX_HITS];
int    mgxDbHitY2[MGX_DB_MAX_HITS];
int    mgxDbHitN=0;
//+------------------------------------------------------------------+
//| Persian shaping: logical text -> presentation forms -> visual    |
//| order. Forms per letter: isolated, final, initial, medial         |
//| (0 = the letter has no such form, i.e. it does not join that way).|
//+------------------------------------------------------------------+
#define MGX_FA_N 43
ushort MGX_FA_BASE[MGX_FA_N]={0x0621,0x0622,0x0623,0x0624,0x0625,0x0626,0x0627,0x0628,0x0629,0x062A,0x062B,0x062C,0x062D,0x062E,0x062F,0x0630,0x0631,0x0632,0x0633,0x0634,0x0635,0x0636,0x0637,0x0638,0x0639,0x063A,0x0640,0x0641,0x0642,0x0643,0x0644,0x0645,0x0646,0x0647,0x0648,0x0649,0x064A,0x067E,0x0686,0x0698,0x06A9,0x06AF,0x06CC};
ushort MGX_FA_ISO[MGX_FA_N]={0xFE80,0xFE81,0xFE83,0xFE85,0xFE87,0xFE89,0xFE8D,0xFE8F,0xFE93,0xFE95,0xFE99,0xFE9D,0xFEA1,0xFEA5,0xFEA9,0xFEAB,0xFEAD,0xFEAF,0xFEB1,0xFEB5,0xFEB9,0xFEBD,0xFEC1,0xFEC5,0xFEC9,0xFECD,0x0640,0xFED1,0xFED5,0xFED9,0xFEDD,0xFEE1,0xFEE5,0xFEE9,0xFEED,0xFEEF,0xFEF1,0xFB56,0xFB7A,0xFB8A,0xFB8E,0xFB92,0xFBFC};
ushort MGX_FA_FIN[MGX_FA_N]={0x0000,0xFE82,0xFE84,0xFE86,0xFE88,0xFE8A,0xFE8E,0xFE90,0xFE94,0xFE96,0xFE9A,0xFE9E,0xFEA2,0xFEA6,0xFEAA,0xFEAC,0xFEAE,0xFEB0,0xFEB2,0xFEB6,0xFEBA,0xFEBE,0xFEC2,0xFEC6,0xFECA,0xFECE,0x0640,0xFED2,0xFED6,0xFEDA,0xFEDE,0xFEE2,0xFEE6,0xFEEA,0xFEEE,0xFEF0,0xFEF2,0xFB57,0xFB7B,0xFB8B,0xFB8F,0xFB93,0xFBFD};
ushort MGX_FA_INI[MGX_FA_N]={0x0000,0x0000,0x0000,0x0000,0x0000,0xFE8B,0x0000,0xFE91,0x0000,0xFE97,0xFE9B,0xFE9F,0xFEA3,0xFEA7,0x0000,0x0000,0x0000,0x0000,0xFEB3,0xFEB7,0xFEBB,0xFEBF,0xFEC3,0xFEC7,0xFECB,0xFECF,0x0640,0xFED3,0xFED7,0xFEDB,0xFEDF,0xFEE3,0xFEE7,0xFEEB,0x0000,0x0000,0xFEF3,0xFB58,0xFB7C,0x0000,0xFB90,0xFB94,0xFBFE};
ushort MGX_FA_MED[MGX_FA_N]={0x0000,0x0000,0x0000,0x0000,0x0000,0xFE8C,0x0000,0xFE92,0x0000,0xFE98,0xFE9C,0xFEA0,0xFEA4,0xFEA8,0x0000,0x0000,0x0000,0x0000,0xFEB4,0xFEB8,0xFEBC,0xFEC0,0xFEC4,0xFEC8,0xFECC,0xFED0,0x0640,0xFED4,0xFED8,0xFEDC,0xFEE0,0xFEE4,0xFEE8,0xFEEC,0x0000,0x0000,0xFEF4,0xFB59,0xFB7D,0x0000,0xFB91,0xFB95,0xFBFF};
#define MGX_FA_MAX 400
ushort mgxFaIn[MGX_FA_MAX];
ushort mgxFaOut[MGX_FA_MAX];
ushort mgxFaVis[MGX_FA_MAX];
int    mgxFaCls[MGX_FA_MAX];
//+------------------------------------------------------------------+
int MGXFaIndex(const ushort c)
  {
   int lo=0;
   int hi=MGX_FA_N-1;
   while(lo<=hi)
     {
      int mid=(lo+hi)/2;
      if(MGX_FA_BASE[mid]==c)
         return(mid);
      if(MGX_FA_BASE[mid]<c)
         lo=mid+1;
      else
         hi=mid-1;
     }
   return(-1);
  }
//+------------------------------------------------------------------+
bool MGXFaTransparent(const ushort c)
  {
   return((c>=0x064B && c<=0x065F) || c==0x0670);
  }
//+------------------------------------------------------------------+
// The letter can connect to the FOLLOWING letter (dual-joining).
bool MGXFaJoinsNext(const ushort c)
  {
   int i=MGXFaIndex(c);
   return(i>=0 && MGX_FA_INI[i]!=0);
  }
//+------------------------------------------------------------------+
// The letter can connect to the PRECEDING letter.
bool MGXFaJoinsPrev(const ushort c)
  {
   int i=MGXFaIndex(c);
   return(i>=0 && MGX_FA_FIN[i]!=0);
  }
//+------------------------------------------------------------------+
ushort MGXFaLamAlef(const ushort c)
  {
   if(c==0x0622) return(0xFEF5);
   if(c==0x0623) return(0xFEF7);
   if(c==0x0625) return(0xFEF9);
   if(c==0x0627) return(0xFEFB);
   return(0);
  }
//+------------------------------------------------------------------+
// Contextual shaping in logical order. ZWNJ (U+200C) breaks joining and
// is dropped. Returns the number of output code units.
int MGXFaShape(const ushort &src[],const int n,ushort &dst[])
  {
   int m=0;
   for(int i=0;i<n;i++)
     {
      ushort c=src[i];
      if(c==0x200C)
         continue;
      int idx=MGXFaIndex(c);
      if(idx<0)
        {
         dst[m]=c;
         m++;
         continue;
        }
      int p=i-1;
      while(p>=0 && MGXFaTransparent(src[p]))
         p--;
      bool prev=(p>=0 && MGXFaJoinsNext(src[p]));
      int q=i+1;
      while(q<n && MGXFaTransparent(src[q]))
         q++;
      if(c==0x0644 && q<n && MGXFaLamAlef(src[q])!=0)
        {
         ushort lig=MGXFaLamAlef(src[q]);
         dst[m]=(ushort)(prev ? lig+1 : lig);
         m++;
         i=q;
         continue;
        }
      bool next=(q<n && MGXFaJoinsPrev(src[q]));
      ushort form=MGX_FA_ISO[idx];
      if(MGX_FA_INI[idx]!=0)
        {
         if(prev && next)
            form=MGX_FA_MED[idx];
         else if(prev)
            form=MGX_FA_FIN[idx];
         else if(next)
            form=MGX_FA_INI[idx];
        }
      else if(MGX_FA_FIN[idx]!=0 && prev)
         form=MGX_FA_FIN[idx];
      dst[m]=form;
      m++;
     }
   return(m);
  }
//+------------------------------------------------------------------+
bool MGXFaIsDigit(const ushort c)
  {
   return((c>='0' && c<='9') || (c>=0x06F0 && c<=0x06F9) || (c>=0x0660 && c<=0x0669));
  }
//+------------------------------------------------------------------+
// 1 = right-to-left, 2 = left-to-right (Latin letters and all digits), 0 = neutral.
int MGXFaClass(const ushort c)
  {
   if(MGXFaIsDigit(c))
      return(2);
   if((c>=0x0590 && c<=0x08FF) || (c>=0xFB1D && c<=0xFDFF) || (c>=0xFE70 && c<=0xFEFF))
      return(1);
   if((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>=0x00C0 && c<0x0590))
      return(2);
   return(0);
  }
//+------------------------------------------------------------------+
bool MGXFaNumberJoiner(const ushort c)
  {
   return(c=='.' || c==',' || c==':' || c=='/' || c=='%' || c=='+' || c=='-' || c=='$' || c==0x066A || c==0x066B || c==0x066C);
  }
//+------------------------------------------------------------------+
ushort MGXFaMirror(const ushort c)
  {
   if(c=='(') return(')');
   if(c==')') return('(');
   if(c=='[') return(']');
   if(c==']') return('[');
   if(c=='<') return('>');
   if(c=='>') return('<');
   if(c==0x00AB) return(0x00BB);
   if(c==0x00BB) return(0x00AB);
   return(c);
  }
//+------------------------------------------------------------------+
// Simplified bidi for one right-to-left line: Latin/digit runs stay
// left-to-right, everything else is reversed; neutrals between two
// left-to-right runs stay with them, separators touching a digit join it.
void MGXFaReorder(const ushort &src[],const int n,ushort &dst[])
  {
   for(int i=0;i<n;i++)
      mgxFaCls[i]=MGXFaClass(src[i]);
   for(int i=0;i<n;i++)
      if(mgxFaCls[i]==0 && MGXFaNumberJoiner(src[i]) &&
         ((i>0 && MGXFaIsDigit(src[i-1])) || (i+1<n && MGXFaIsDigit(src[i+1]))))
         mgxFaCls[i]=2;
   for(int i=0;i<n;i++)
     {
      if(mgxFaCls[i]!=0)
         continue;
      int left=1;
      for(int j=i-1;j>=0;j--)
         if(mgxFaCls[j]==1 || mgxFaCls[j]==2)
           {
            left=mgxFaCls[j];
            break;
           }
      int right=1;
      for(int j=i+1;j<n;j++)
         if(mgxFaCls[j]==1 || mgxFaCls[j]==2)
           {
            right=mgxFaCls[j];
            break;
           }
      mgxFaCls[i]=(left==2 && right==2) ? 3 : 4; // 3 = neutral resolved LTR, 4 = resolved RTL
     }
   for(int k=0;k<n;k++)
      dst[k]=src[n-1-k];
   int k=0;
   while(k<n)
     {
      int cls=mgxFaCls[n-1-k];
      if(cls==2 || cls==3)
        {
         int e=k;
         while(e+1<n && (mgxFaCls[n-2-e]==2 || mgxFaCls[n-2-e]==3))
            e++;
         int a=k;
         int b=e;
         while(a<b)
           {
            ushort t=dst[a];
            dst[a]=dst[b];
            dst[b]=t;
            a++;
            b--;
           }
         k=e+1;
        }
      else
        {
         dst[k]=MGXFaMirror(dst[k]);
         k++;
        }
     }
  }
//+------------------------------------------------------------------+
// Logical Persian/mixed text -> the string MT5 must draw left to right.
string MGXFaVisual(const string text,const bool persianDigits)
  {
   int n=StringLen(text);
   if(n>MGX_FA_MAX)
      n=MGX_FA_MAX;
   if(n<=0)
      return("");
   for(int i=0;i<n;i++)
     {
      ushort c=StringGetCharacter(text,i);
      if(persianDigits && c>='0' && c<='9')
         c=(ushort)(0x06F0+(c-'0'));
      mgxFaIn[i]=c;
     }
   int m=MGXFaShape(mgxFaIn,n,mgxFaOut);
   if(!mgxDbRtlReorder)
      return(ShortArrayToString(mgxFaOut,0,m));
   MGXFaReorder(mgxFaOut,m,mgxFaVis);
   return(ShortArrayToString(mgxFaVis,0,m));
  }
//+------------------------------------------------------------------+
string MGXDbT(const int id)
  {
   if(id<0 || id>=MGX_S_COUNT)
      return("");
   return(mgxDbLang==1 ? mgxDbStrFa[id] : mgxDbStrEn[id]);
  }
//+------------------------------------------------------------------+
void MGXDbRecordEvent(const string when,const string name,const string details)
  {
   mgxDbEvtTime[mgxDbEvtHead]=when;
   mgxDbEvtName[mgxDbEvtHead]=name;
   mgxDbEvtDetail[mgxDbEvtHead]=details;
   mgxDbEvtHead=(mgxDbEvtHead+1)%MGX_DB_EVENTS;
   if(mgxDbEvtCount<MGX_DB_EVENTS)
      mgxDbEvtCount++;
  }
//@@MGX_CONSENSUS_PURE_BEGIN
//+------------------------------------------------------------------+
//| SHADOW consensus: pure vote and quorum logic (no market access).  |
//| Mirrors docs/MGX_CONSENSUS_VOTING_ENGINE_DESIGN.md (consensus.v1).|
//| Signal only: nothing here can reach an order path.                |
//+------------------------------------------------------------------+
#define MGX_V_ABSTAIN   0
#define MGX_V_LONG      1
#define MGX_V_SHORT     2
#define MGX_V_ENDORSE   3
#define MGX_V_BLOCK     4
#define MGX_K_DIRECTIONAL 0
#define MGX_K_CONTEXT     1
#define MGX_Q_MIN_AGREE           6
#define MGX_Q_MIN_DIRECTIONAL     3
#define MGX_Q_MIN_PARTICIPATION   6
#define MGX_Q_VETO_OPPOSITE       1
#define MGX_Q_MIN_MEAN_CONFIDENCE 0.55
#define MGX_Q_MET                 0
#define MGX_Q_BLOCKED_BY_CONTEXT  1
#define MGX_Q_NO_DIRECTIONAL      2
#define MGX_Q_CONFLICT            3
#define MGX_Q_OPPOSITE_VETO       4
#define MGX_Q_LOW_PARTICIPATION   5
#define MGX_Q_NOT_MET             6
#define MGX_Q_DIR_NOT_MET         7
#define MGX_Q_LOW_CONFIDENCE      8
#define MGX_Q_WAITING             9
#define MGX_F_NO_TRADE     0
#define MGX_F_RISK_VETO    1
#define MGX_F_WOULD_ENTER  2
//+------------------------------------------------------------------+
string MGXConsensusReasonName(const int code)
  {
   if(code==MGX_Q_MET) return("QUORUM_MET");
   if(code==MGX_Q_BLOCKED_BY_CONTEXT) return("BLOCKED_BY_CONTEXT");
   if(code==MGX_Q_NO_DIRECTIONAL) return("NO_DIRECTIONAL_VOTES");
   if(code==MGX_Q_CONFLICT) return("DIRECTIONAL_CONFLICT");
   if(code==MGX_Q_OPPOSITE_VETO) return("OPPOSITE_VETO");
   if(code==MGX_Q_LOW_PARTICIPATION) return("INSUFFICIENT_PARTICIPATION");
   if(code==MGX_Q_NOT_MET) return("QUORUM_NOT_MET");
   if(code==MGX_Q_DIR_NOT_MET) return("DIRECTIONAL_QUORUM_NOT_MET");
   if(code==MGX_Q_LOW_CONFIDENCE) return("LOW_CONFIDENCE");
   return("WAITING_FOR_DATA");
  }
//+------------------------------------------------------------------+
string MGXStanceName(const int stance)
  {
   if(stance==MGX_V_LONG) return("LONG");
   if(stance==MGX_V_SHORT) return("SHORT");
   if(stance==MGX_V_ENDORSE) return("ENDORSE");
   if(stance==MGX_V_BLOCK) return("BLOCK");
   return("ABSTAIN");
  }
//+------------------------------------------------------------------+
double MGXClip01(const double v)
  {
   return(MathMax(0.0,MathMin(1.0,v)));
  }
//+------------------------------------------------------------------+
// Quorum rule; checks run in a fixed order and the first failure is the reason.
int MGXConsensusAggregate(const int &stance[],const int &kind[],const double &conf[],const int n,
                          int &side,int &agree,int &dirAgree,int &opposite,double &meanConf)
  {
   int longs=0;
   int shorts=0;
   int blocked=0;
   for(int i=0;i<n;i++)
     {
      if(kind[i]==MGX_K_DIRECTIONAL && stance[i]==MGX_V_LONG) longs++;
      if(kind[i]==MGX_K_DIRECTIONAL && stance[i]==MGX_V_SHORT) shorts++;
      if(stance[i]==MGX_V_BLOCK) blocked++;
     }
   side=longs>shorts ? MGX_V_LONG : (shorts>longs ? MGX_V_SHORT : 0);
   agree=0;
   dirAgree=0;
   opposite=0;
   double sum=0.0;
   if(side!=0)
     {
      for(int i=0;i<n;i++)
         if((kind[i]==MGX_K_DIRECTIONAL && stance[i]==side) || stance[i]==MGX_V_ENDORSE)
           {
            agree++;
            sum+=conf[i];
           }
      opposite=side==MGX_V_LONG ? shorts : longs;
      dirAgree=side==MGX_V_LONG ? longs : shorts;
     }
   int participation=agree+opposite;
   meanConf=agree>0 ? MathRound(sum/agree*10000.0)/10000.0 : 0.0;
   if(blocked>0) return(MGX_Q_BLOCKED_BY_CONTEXT);
   if(longs==0 && shorts==0) return(MGX_Q_NO_DIRECTIONAL);
   if(side==0) return(MGX_Q_CONFLICT);
   if(opposite>=MGX_Q_VETO_OPPOSITE) return(MGX_Q_OPPOSITE_VETO);
   if(participation<MGX_Q_MIN_PARTICIPATION) return(MGX_Q_LOW_PARTICIPATION);
   if(agree<MGX_Q_MIN_AGREE) return(MGX_Q_NOT_MET);
   if(dirAgree<MGX_Q_MIN_DIRECTIONAL) return(MGX_Q_DIR_NOT_MET);
   if(meanConf<MGX_Q_MIN_MEAN_CONFIDENCE) return(MGX_Q_LOW_CONFIDENCE);
   return(MGX_Q_MET);
  }
//+------------------------------------------------------------------+
// Risk Gate can only tighten: it may veto a passed quorum, never pass a failed one.
int MGXConsensusFinal(const int reason,const bool riskVeto)
  {
   if(reason!=MGX_Q_MET)
      return(MGX_F_NO_TRADE);
   if(riskVeto)
      return(MGX_F_RISK_VETO);
   return(MGX_F_WOULD_ENTER);
  }
//+------------------------------------------------------------------+
// 1 trend_mtf. state[i]: 1 UP, -1 DOWN, 0 FLAT; strength[i]=min(1,|fast-slow|/ATR).
int MGXVoteTrend(const int &state[],const double &strength[],const int n,double &conf,string &reason)
  {
   conf=0.0;
   if(n<2)
     {
      reason="INSUFFICIENT_HISTORY";
      return(MGX_V_ABSTAIN);
     }
   int up=0;
   int down=0;
   double su=0.0;
   double sd=0.0;
   for(int i=0;i<n;i++)
     {
      if(state[i]==1) { up++; su+=strength[i]; }
      if(state[i]==-1) { down++; sd+=strength[i]; }
     }
   if(up>=2 && down==0)
     {
      conf=MGXClip01(0.7*up/n+0.3*su/up);
      reason="TREND_ALIGNED_UP";
      return(MGX_V_LONG);
     }
   if(down>=2 && up==0)
     {
      conf=MGXClip01(0.7*down/n+0.3*sd/down);
      reason="TREND_ALIGNED_DOWN";
      return(MGX_V_SHORT);
     }
   reason="TREND_MIXED";
   return(MGX_V_ABSTAIN);
  }
//+------------------------------------------------------------------+
// 2 momentum. rocAtr = (close - close[10 bars back]) / ATR.
int MGXVoteMomentum(const double rsi,const double rocAtr,double &conf,string &reason)
  {
   conf=0.0;
   if(rsi>75.0) { reason="MOMENTUM_EXHAUSTED_UP"; return(MGX_V_ABSTAIN); }
   if(rsi<25.0) { reason="MOMENTUM_EXHAUSTED_DOWN"; return(MGX_V_ABSTAIN); }
   double c=MGXClip01(0.5*MathAbs(rsi-50.0)/25.0+0.5*MathMin(1.0,MathAbs(rocAtr)/1.5));
   if(rsi>=55.0 && rsi<=75.0 && rocAtr>=0.3) { conf=c; reason="MOMENTUM_UP"; return(MGX_V_LONG); }
   if(rsi>=25.0 && rsi<=45.0 && rocAtr<=-0.3) { conf=c; reason="MOMENTUM_DOWN"; return(MGX_V_SHORT); }
   reason="MOMENTUM_NEUTRAL";
   return(MGX_V_ABSTAIN);
  }
//+------------------------------------------------------------------+
// Confirmed fractal swings (k bars each side) over oldest-first arrays.
// Returns the last two swing highs (h1 latest) and lows; counts in nh/nl.
void MGXSwings(const double &highs[],const double &lows[],const int n,const int k,const int lookback,
               int &nh,double &h1,double &h2,int &nl,double &l1,double &l2)
  {
   nh=0;
   nl=0;
   h1=0.0; h2=0.0; l1=0.0; l2=0.0;
   int start=MathMax(k,n-lookback);
   for(int i=start;i<n-k;i++)
     {
      bool isH=true;
      bool isL=true;
      for(int j=1;j<=k;j++)
        {
         if(!(highs[i]>highs[i-j] && highs[i]>highs[i+j])) isH=false;
         if(!(lows[i]<lows[i-j] && lows[i]<lows[i+j])) isL=false;
        }
      if(isH) { h2=h1; h1=highs[i]; nh++; }
      if(isL) { l2=l1; l1=lows[i]; nl++; }
     }
  }
//+------------------------------------------------------------------+
// 3 market_structure.
int MGXVoteStructure(const int nh,const double h1,const double h2,const int nl,const double l1,const double l2,
                     const double close,double &conf,string &reason)
  {
   conf=0.0;
   if(nh<2 || nl<2) { reason="INSUFFICIENT_SWINGS"; return(MGX_V_ABSTAIN); }
   bool structUp=(h1>h2 && l1>l2);
   bool structDown=(h1<h2 && l1<l2);
   bool bosUp=close>h1;
   bool bosDown=close<l1;
   if(bosUp && !structDown) { conf=structUp ? 0.85 : 0.65; reason="BOS_UP"; return(MGX_V_LONG); }
   if(bosDown && !structUp) { conf=structDown ? 0.85 : 0.65; reason="BOS_DOWN"; return(MGX_V_SHORT); }
   if(structUp && !bosDown) { conf=0.55; reason="STRUCTURE_HH_HL"; return(MGX_V_LONG); }
   if(structDown && !bosUp) { conf=0.55; reason="STRUCTURE_LH_LL"; return(MGX_V_SHORT); }
   reason="STRUCTURE_UNCLEAR";
   return(MGX_V_ABSTAIN);
  }
//+------------------------------------------------------------------+
// EMA over the last period*3 values, seeded by their first-period mean (design ema_last).
double MGXEmaLast(const double &v[],const int n,const int period)
  {
   int window=period*3;
   if(period<1 || n<window)
      return(-1.0);
   double value=0.0;
   for(int i=n-window;i<n-window+period;i++)
      value+=v[i];
   value/=period;
   double alpha=2.0/(period+1.0);
   for(int i=n-window+period;i<n;i++)
      value+=alpha*(v[i]-value);
   return(value);
  }
//+------------------------------------------------------------------+
// Pearson correlation; returns 2.0 when undefined.
double MGXPearson(const double &xs[],const double &ys[],const int n)
  {
   if(n<3)
      return(2.0);
   double mx=0.0;
   double my=0.0;
   for(int i=0;i<n;i++) { mx+=xs[i]; my+=ys[i]; }
   mx/=n;
   my/=n;
   double sxx=0.0, syy=0.0, sxy=0.0;
   for(int i=0;i<n;i++)
     {
      sxx+=(xs[i]-mx)*(xs[i]-mx);
      syy+=(ys[i]-my)*(ys[i]-my);
      sxy+=(xs[i]-mx)*(ys[i]-my);
     }
   if(sxx<=0.0 || syy<=0.0)
      return(2.0);
   return(MathMax(-1.0,MathMin(1.0,sxy/MathSqrt(sxx*syy))));
  }
//+------------------------------------------------------------------+
// 4 dxy_correlation (data checks done by the caller; corr 2.0 = undefined).
int MGXVoteDxy(const double corr,const double fast,const double slow,const double close,double &conf,string &reason)
  {
   conf=0.0;
   if(corr>1.5) { reason="DXY_CORR_UNDEFINED"; return(MGX_V_ABSTAIN); }
   if(corr>-0.3) { reason="DXY_CORR_WEAK"; return(MGX_V_ABSTAIN); }
   if(fast<0.0 || slow<0.0) { reason="DXY_INSUFFICIENT_HISTORY"; return(MGX_V_ABSTAIN); }
   if(fast>slow && close>slow) { conf=MGXClip01(MathAbs(corr)); reason="DXY_UP_GOLD_HEADWIND"; return(MGX_V_SHORT); }
   if(fast<slow && close<slow) { conf=MGXClip01(MathAbs(corr)); reason="DXY_DOWN_GOLD_TAILWIND"; return(MGX_V_LONG); }
   reason="DXY_FLAT";
   return(MGX_V_ABSTAIN);
  }
//+------------------------------------------------------------------+
double MGXMedian(const double &v[],const int n)
  {
   if(n<=0)
      return(0.0);
   double t[256];
   int m=MathMin(n,256);
   for(int i=0;i<m;i++)
     {
      double x=v[n-m+i];
      int j=i-1;
      while(j>=0 && t[j]>x) { t[j+1]=t[j]; j--; }
      t[j+1]=x;
     }
   if(m%2==1)
      return(t[m/2]);
   return((t[m/2-1]+t[m/2])/2.0);
  }
//+------------------------------------------------------------------+
// 5 volatility_regime. ratio = latest ATR / median of the last 96 ATR values.
int MGXVoteVolatility(const double ratio,double &conf,string &reason)
  {
   conf=0.0;
   if(!(ratio>0.0)) { reason="INSUFFICIENT_HISTORY"; return(MGX_V_ABSTAIN); }
   if(ratio>=2.5) { conf=1.0; reason="VOL_SHOCK"; return(MGX_V_BLOCK); }
   if(ratio>1.8) { reason="VOL_ELEVATED"; return(MGX_V_ABSTAIN); }
   if(ratio<0.7) { reason="VOL_COMPRESSED"; return(MGX_V_ABSTAIN); }
   conf=MGXClip01(1.0-MathAbs(ratio-1.0)/0.8);
   reason="VOL_NORMAL";
   return(MGX_V_ENDORSE);
  }
//+------------------------------------------------------------------+
// 6 session. nyWeekday: 0=Mon..6=Sun (New York local); nyMinutes since local midnight.
int MGXVoteSession(const int nyWeekday,const int nyMinutes,const bool londonOpen,const bool nyOpen,
                   double &conf,string &reason)
  {
   conf=1.0;
   if(nyWeekday==5 || (nyWeekday==6 && nyMinutes<18*60) || (nyWeekday==4 && nyMinutes>=16*60+30))
     {
      reason="SESSION_WEEKEND";
      return(MGX_V_BLOCK);
     }
   if(nyMinutes>=16*60+45 && nyMinutes<18*60+15)
     {
      reason="SESSION_ROLLOVER";
      return(MGX_V_BLOCK);
     }
   if(londonOpen && nyOpen) { reason="SESSION_OVERLAP"; return(MGX_V_ENDORSE); }
   conf=0.7;
   if(londonOpen) { reason="SESSION_LONDON"; return(MGX_V_ENDORSE); }
   if(nyOpen) { reason="SESSION_NEW_YORK"; return(MGX_V_ENDORSE); }
   conf=0.0;
   reason="SESSION_OFF_HOURS";
   return(MGX_V_ABSTAIN);
  }
//+------------------------------------------------------------------+
// 7 spread_liquidity. median<=0 means fewer than 10 history samples.
int MGXVoteSpread(const double points,const double pointSize,const double atr,const double median,
                  double &conf,string &reason)
  {
   conf=1.0;
   if(!(points>0.0) || !(pointSize>0.0)) { reason="SPREAD_INVALID"; return(MGX_V_BLOCK); }
   if(!(atr>0.0)) { reason="SPREAD_NO_ATR_REFERENCE"; return(MGX_V_BLOCK); }
   double frac=points*pointSize/atr;
   if(points>60.0) { reason="SPREAD_WIDE"; return(MGX_V_BLOCK); }
   if(frac>0.10) { reason="SPREAD_VS_ATR"; return(MGX_V_BLOCK); }
   if(median>0.0 && points>2.5*median) { reason="SPREAD_SPIKE"; return(MGX_V_BLOCK); }
   conf=MGXClip01(1.0-MathMax(points/60.0,frac/0.10));
   reason="SPREAD_OK";
   return(MGX_V_ENDORSE);
  }
//+------------------------------------------------------------------+
// 8 news_window. dataOk=false means neither the terminal calendar nor the
// local news_calendar.csv gave usable data: NEUTRAL (warning chip), never a
// fake "clear". A real high-impact window is BLOCK.
int MGXVoteNews(const bool dataOk,const bool highHit,const bool mediumHit,double &conf,string &reason)
  {
   conf=0.0;
   if(!dataOk) { reason="NEWS_NO_DATA"; return(MGX_V_ABSTAIN); }
   conf=1.0;
   if(highHit) { reason="NEWS_HIGH_IMPACT_WINDOW"; return(MGX_V_BLOCK); }
   conf=0.0;
   if(mediumHit) { reason="NEWS_MEDIUM_IMPACT_WINDOW"; return(MGX_V_ABSTAIN); }
   conf=0.8;
   reason="NEWS_CLEAR";
   return(MGX_V_ENDORSE);
  }
//+------------------------------------------------------------------+
// Synthetic US Dollar Index, ICE USDX formula. -1.0 when any leg is invalid.
double MGXSyntheticDxy(const double eurusd,const double usdjpy,const double gbpusd,
                       const double usdcad,const double usdsek,const double usdchf)
  {
   if(!(eurusd>0.0) || !(usdjpy>0.0) || !(gbpusd>0.0) || !(usdcad>0.0) || !(usdsek>0.0) || !(usdchf>0.0))
      return(-1.0);
   double v=50.14348112*MathPow(eurusd,-0.576)*MathPow(usdjpy,0.136)*MathPow(gbpusd,-0.119)*
            MathPow(usdcad,0.091)*MathPow(usdsek,0.042)*MathPow(usdchf,0.036);
   if(!(v>0.0) || v>1.0e6)   // also rejects NaN/Inf
      return(-1.0);
   return(v);
  }
//@@MGX_CONSENSUS_PURE_END
//+------------------------------------------------------------------+
//| Scale (DPI-aware) and drawing primitives                          |
//| All painter coordinates are logical units; the primitives scale   |
//| them by mgxDbScale into whole canvas pixels. Text sizes are em px.|
//+------------------------------------------------------------------+
double mgxDbScale=1.0;
int    mgxDbPxW=MGX_DB_W;
int    mgxDbPxH=0;
// Shadow consensus model (filled by the controller; never drives orders).
int    mgxDbVStance[8];
double mgxDbVConf[8];
string mgxDbVReason[8];
bool   mgxDbVReady=false;
int    mgxDbQSide=0;
int    mgxDbQReason=MGX_Q_WAITING;
int    mgxDbQAgree=0;
int    mgxDbQDir=0;
int    mgxDbQOpp=0;
double mgxDbQConf=0.0;
int    mgxDbQFinal=0;
bool   mgxDbVWarn[8];             // voter has no data: NEUTRAL with a warning chip
// Demo-only close controls (model filled by MGXDemoCloseRefreshModel).
bool   mgxDbCloseEnabled=false;   // DEMO account + DEMO profile + hedging only
int    mgxDbClosePending=0;       // 1..3 = button waiting for its confirm click
int    mgxDbCloseSecsLeft=0;
string mgxDbFontFaStrong="Tahoma";
string mgxDbFontEnStrong="Tahoma";
bool   mgxDbFaStrongFlag=true;
bool   mgxDbEnStrongFlag=true;
int    mgxDbEmPx=14;
double mgxDbCapOff=0.27;
//+------------------------------------------------------------------+
int MGXDbS(const double v)
  {
   return((int)MathRound(v*mgxDbScale));
  }
//+------------------------------------------------------------------+
bool MGXDbRtl()
  {
   return(mgxDbLang==1);
  }
//+------------------------------------------------------------------+
// Mirror a box's x for right-to-left layout.
int MGXDbMx(const int x,const int w)
  {
   return(MGXDbRtl() ? MGX_DB_W-x-w : x);
  }
//+------------------------------------------------------------------+
uint MGXDbMix(const uint a,const uint b,const double t)
  {
   double u=MathMax(0.0,MathMin(1.0,t));
   double aa=(double)((a>>24)&0xFF), ar=(double)((a>>16)&0xFF), ag=(double)((a>>8)&0xFF), ab=(double)(a&0xFF);
   double ba=(double)((b>>24)&0xFF), br=(double)((b>>16)&0xFF), bg=(double)((b>>8)&0xFF), bb=(double)(b&0xFF);
   uint oa=(uint)MathRound(aa+(ba-aa)*u);
   uint orr=(uint)MathRound(ar+(br-ar)*u);
   uint og=(uint)MathRound(ag+(bg-ag)*u);
   uint ob=(uint)MathRound(ab+(bb-ab)*u);
   return((oa<<24)|(orr<<16)|(og<<8)|ob);
  }
//+------------------------------------------------------------------+
// Pixel-space blend (canvas pixels, not logical units).
void MGXDbBlendPixel(const int x,const int y,const uint clr,const double cov)
  {
   if(cov<=0.0 || x<0 || y<0 || x>=mgxDbPxW || y>=mgxDbPxH)
      return;
   if(cov>=1.0)
     {
      mgxDbCanvas.PixelSet(x,y,clr);
      return;
     }
   uint dst=mgxDbCanvas.PixelGet(x,y);
   if(((dst>>24)&0xFF)==0)
     {
      uint alpha=(uint)MathRound(255.0*cov);
      mgxDbCanvas.PixelSet(x,y,(alpha<<24)|(clr&0x00FFFFFF));
      return;
     }
   mgxDbCanvas.PixelSet(x,y,MGXDbMix(dst,clr,cov));
  }
//+------------------------------------------------------------------+
void MGXDbFillPx(const int x,const int y,const int w,const int h,const uint clr)
  {
   if(w<=0 || h<=0)
      return;
   mgxDbCanvas.FillRectangle(x,y,x+w-1,y+h-1,clr);
  }
//+------------------------------------------------------------------+
void MGXDbFill(const int x,const int y,const int w,const int h,const uint clr)
  {
   int x1=MGXDbS(x);
   int y1=MGXDbS(y);
   MGXDbFillPx(x1,y1,MathMax(1,MGXDbS(x+w)-x1),MathMax(1,MGXDbS(y+h)-y1),clr);
  }
//+------------------------------------------------------------------+
// Anti-aliased rounded rectangle in canvas pixels.
void MGXDbRoundPx(const int x,const int y,const int w,const int h,const int radius,const uint clr)
  {
   if(w<=0 || h<=0)
      return;
   int r=radius;
   if(r*2>h)
      r=h/2;
   if(r*2>w)
      r=w/2;
   if(r<=0)
     {
      MGXDbFillPx(x,y,w,h,clr);
      return;
     }
   MGXDbFillPx(x+r,y,w-2*r,h,clr);
   MGXDbFillPx(x,y+r,r,h-2*r,clr);
   MGXDbFillPx(x+w-r,y+r,r,h-2*r,clr);
   for(int j=0;j<r;j++)
      for(int i=0;i<r;i++)
        {
         double dx=r-i-0.5;
         double dy=r-j-0.5;
         double cov=MathMax(0.0,MathMin(1.0,r-MathSqrt(dx*dx+dy*dy)+0.5));
         if(cov<=0.0)
            continue;
         MGXDbBlendPixel(x+i,y+j,clr,cov);
         MGXDbBlendPixel(x+w-1-i,y+j,clr,cov);
         MGXDbBlendPixel(x+i,y+h-1-j,clr,cov);
         MGXDbBlendPixel(x+w-1-i,y+h-1-j,clr,cov);
        }
  }
//+------------------------------------------------------------------+
// Rounded rectangle at absolute logical coordinates.
void MGXDbRound(const int x,const int y,const int w,const int h,const int radius,const uint clr)
  {
   int x1=MGXDbS(x);
   int y1=MGXDbS(y);
   MGXDbRoundPx(x1,y1,MGXDbS(x+w)-x1,MGXDbS(y+h)-y1,MGXDbS(radius),clr);
  }
//+------------------------------------------------------------------+
// Card with a 1 px border, logical x (mirrored in RTL).
void MGXDbCard(const int x,const int y,const int w,const int h,const uint fill)
  {
   int bx=MGXDbS(MGXDbMx(x,w));
   int by=MGXDbS(y);
   int pw=MGXDbS(MGXDbMx(x,w)+w)-bx;
   int ph=MGXDbS(y+h)-by;
   int r=MGXDbS(MGX_DB_RADIUS);
   MGXDbRoundPx(bx,by,pw,ph,r,MGX_DB_C_LINE);
   MGXDbRoundPx(bx+1,by+1,pw-2,ph-2,r-1,fill);
  }
//+------------------------------------------------------------------+
uint MGXDbLevelColor(const int level)
  {
   if(level==0) return(MGX_DB_C_ACCENT);
   if(level==1) return(MGX_DB_C_AMBER);
   if(level==2) return(MGX_DB_C_RED);
   return(MGX_DB_C_MUTED);
  }
//+------------------------------------------------------------------+
uint MGXDbLevelBg(const int level)
  {
   if(level==0) return(MGX_DB_C_ACCENT_BG);
   if(level==1) return(MGX_DB_C_AMBER_BG);
   if(level==2) return(MGX_DB_C_RED_BG);
   return(MGX_DB_C_CARD2);
  }
//+------------------------------------------------------------------+
void MGXDbDot(const int x,const int cy,const int r,const uint clr)
  {
   double cx=(MGXDbRtl() ? MGX_DB_W-x : x)*mgxDbScale;
   double cyp=cy*mgxDbScale;
   double rp=r*mgxDbScale;
   int x0=(int)MathFloor(cx-rp-1.0);
   int x1=(int)MathCeil(cx+rp+1.0);
   int y0=(int)MathFloor(cyp-rp-1.0);
   int y1=(int)MathCeil(cyp+rp+1.0);
   for(int y=y0;y<=y1;y++)
      for(int xx=x0;xx<=x1;xx++)
        {
         double dx=xx+0.5-cx;
         double dy=y+0.5-cyp;
         double cov=MathMax(0.0,MathMin(1.0,rp-MathSqrt(dx*dx+dy*dy)+0.5));
         MGXDbBlendPixel(xx,y,clr,cov);
        }
  }
//+------------------------------------------------------------------+
void MGXDbHit(const string key,const int x,const int y,const int w,const int h)
  {
   if(mgxDbHitN>=MGX_DB_MAX_HITS)
      return;
   mgxDbHitKey[mgxDbHitN]=key;
   mgxDbHitX1[mgxDbHitN]=x;
   mgxDbHitY1[mgxDbHitN]=y;
   mgxDbHitX2[mgxDbHitN]=x+w;
   mgxDbHitY2[mgxDbHitN]=y+h;
   mgxDbHitN++;
  }
//+------------------------------------------------------------------+
// x, y in logical units (the controller divides click pixels by mgxDbScale).
string MGXDbHitAt(const int x,const int y)
  {
   for(int i=mgxDbHitN-1;i>=0;i--)
      if(x>=mgxDbHitX1[i] && x<mgxDbHitX2[i] && y>=mgxDbHitY1[i] && y<mgxDbHitY2[i])
         return(mgxDbHitKey[i]);
   return("");
  }
//+------------------------------------------------------------------+
// Progress bar; frac<0 = N/A (track only). Fills from the leading edge.
void MGXDbBar(const int x,const int y,const int w,const int h,const double frac,const uint clr)
  {
   int bx=MGXDbMx(x,w);
   MGXDbRound(bx,y,w,h,h/2,MGX_DB_C_TRACK);
   if(!(frac>=0.0))
      return;
   int fw=(int)MathRound((double)w*MathMin(frac,1.0));
   if(frac>0.0 && fw<h)
      fw=h;
   if(fw<=0)
      return;
   int fx=MGXDbRtl() ? bx+w-fw : bx;
   MGXDbRound(fx,y,fw,h,h/2,clr);
  }
//+------------------------------------------------------------------+
// Donut gauge, clockwise from 12 o'clock. frac<0 = N/A. mark = buffer tick.
void MGXDbDonut(const int x,const int cy,const int ro,const int th,const double frac,const uint clr,const double mark)
  {
   double cx=(MGXDbRtl() ? MGX_DB_W-x : x)*mgxDbScale;
   double cyp=cy*mgxDbScale;
   double rop=ro*mgxDbScale;
   double thp=th*mgxDbScale;
   double sweep=frac>=0.0 ? MathMin(frac,1.0)*2.0*M_PI : -1.0;
   double markAng=(mark>0.0 && mark<=1.0) ? mark*2.0*M_PI : -1.0;
   int x0=(int)MathFloor(cx-rop-1.0);
   int x1=(int)MathCeil(cx+rop+1.0);
   int y0=(int)MathFloor(cyp-rop-1.0);
   int y1=(int)MathCeil(cyp+rop+1.0);
   for(int y=y0;y<=y1;y++)
      for(int xx=x0;xx<=x1;xx++)
        {
         double dx=xx+0.5-cx;
         double dy=y+0.5-cyp;
         double d=MathSqrt(dx*dx+dy*dy);
         double cov=MathMax(0.0,MathMin(1.0,MathMin(d-(rop-thp),rop-d)+0.5));
         if(cov<=0.0)
            continue;
         double ang=MathArctan2(dx,-dy);
         if(ang<0.0)
            ang+=2.0*M_PI;
         uint c=(sweep>0.0 && ang<=sweep) ? clr : MGX_DB_C_TRACK;
         if(markAng>=0.0 && MathAbs(ang-markAng)*d<1.6*mgxDbScale)
            c=MGX_DB_C_TEXT;
         MGXDbBlendPixel(xx,y,c,cov);
        }
  }
//+------------------------------------------------------------------+
// Sparkline with a soft area fill; series is drawn left to right in both languages.
void MGXDbSpark(const int x,const int y,const int w,const int h,const double &v[],const int n,const uint clr)
  {
   if(n<2)
      return;
   int bx=MGXDbS(MGXDbMx(x,w));
   int pw=MGXDbS(MGXDbMx(x,w)+w)-bx;
   int py0=MGXDbS(y);
   int ph=MGXDbS(y+h)-py0;
   if(pw<2 || ph<4)
      return;
   double lo=v[0];
   double hi=v[0];
   for(int i=1;i<n;i++)
     {
      lo=MathMin(lo,v[i]);
      hi=MathMax(hi,v[i]);
     }
   if(hi-lo<1e-9)
     {
      hi+=1.0;
      lo-=1.0;
     }
   int lw=MathMax(1,MGXDbS(1.5));
   int prevY=-1;
   for(int c=0;c<pw;c++)
     {
      double pos=(double)c*(double)(n-1)/(double)(pw-1);
      int i0=(int)MathFloor(pos);
      if(i0>=n-1)
         i0=n-2;
      double t=pos-i0;
      double val=v[i0]+(v[i0+1]-v[i0])*t;
      int py=py0+ph-1-(int)MathRound((val-lo)/(hi-lo)*(double)(ph-3))-1;
      for(int yy=py;yy<py0+ph;yy++)
         MGXDbBlendPixel(bx+c,yy,clr,0.22*(1.0-(double)(yy-py)/(double)MathMax(1,py0+ph-py)));
      int a=prevY<0 ? py : prevY;
      int top=MathMin(a,py);
      int bot=MathMax(a,py);
      for(int yy=top;yy<=bot+lw;yy++)
         MGXDbBlendPixel(bx+c,yy,clr,1.0);
      prevY=py;
     }
  }
//+------------------------------------------------------------------+
// Font metrics: positive FontSet size is the CELL height (ascent+descent), not the em.
// Vazirmatn has a 1.709 cell/em ratio, so a "12" cell drew only ~7 px of em.
double MGXDbCellRatio(const string font)
  {
   if(StringFind(font,"Vazirmatn")>=0) return(1.709);
   if(StringFind(font,"Segoe")>=0) return(1.331);
   return(1.207);
  }
//+------------------------------------------------------------------+
// Distance from the top of the font cell to the top of capital letters, in em.
double MGXDbCapOffset(const string font)
  {
   if(StringFind(font,"Vazirmatn")>=0) return(0.274);
   if(StringFind(font,"Segoe")>=0) return(0.379);
   return(0.273);
  }
//+------------------------------------------------------------------+
// Selects the font for an em size given in logical px (whole pixels after scaling).
void MGXDbSetFont(const int em,const bool strong,const bool latin)
  {
   string name;
   uint weight=(uint)FW_NORMAL;
   if(mgxDbLang==1 && !latin)
     {
      name=strong ? mgxDbFontFaStrong : mgxDbFontFa;
      if(strong && mgxDbFaStrongFlag)
         weight=(uint)FW_BOLD;
     }
   else
     {
      name=strong ? mgxDbFontEnStrong : mgxDbFontEn;
      if(strong && mgxDbEnStrongFlag)
         weight=(uint)FW_BOLD;
     }
   int emPx=MathMax(8,MGXDbS(em));
   mgxDbEmPx=emPx;
   mgxDbCapOff=MGXDbCapOffset(name);
   mgxDbCanvas.FontSet(name,(int)MathRound(emPx*MGXDbCellRatio(name)),weight,0);
  }
//+------------------------------------------------------------------+
string MGXDbVis(const string text,const bool digits)
  {
   if(mgxDbLang!=1)
      return(text);
   bool persianDigits=(digits && mgxDbPersianDigits);
   if(!persianDigits)
     {
      // Pure Latin text (audit tokens, ids) is never shaped or reordered.
      bool arabic=false;
      int n=StringLen(text);
      for(int i=0;i<n && !arabic;i++)
         if(MGXFaClass(StringGetCharacter(text,i))==1)
            arabic=true;
      if(!arabic)
         return(text);
     }
   return(MGXFaVisual(text,persianDigits));
  }
//+------------------------------------------------------------------+
// Rendered width in logical units.
int MGXDbTextWidth(const string text,const int em,const bool strong,const bool digits)
  {
   MGXDbSetFont(em,strong,false);
   int px=mgxDbCanvas.TextWidth(MGXDbVis(text,digits));
   return((int)MathCeil((double)px/mgxDbScale));
  }
//+------------------------------------------------------------------+
// Shortens text with an ellipsis so it never overflows maxw (logical).
string MGXDbFit(const string text,const int maxw,const int em,const bool strong,const bool digits)
  {
   if(maxw<=0 || MGXDbTextWidth(text,em,strong,digits)<=maxw)
      return(text);
   int n=StringLen(text);
   while(n>1)
     {
      n--;
      string cut=StringSubstr(text,0,n)+"\x2026";
      if(MGXDbTextWidth(cut,em,strong,digits)<=maxw)
         return(cut);
     }
   return("\x2026");
  }
//+------------------------------------------------------------------+
// y is the logical top of capital letters. align: 0 = left, 1 = right, 2 = centre.
void MGXDbText(const int x,const int y,const string text,const uint clr,const int em,
               const int align,const bool strong,const bool digits)
  {
   MGXDbSetFont(em,strong,false);
   uint a=TA_LEFT;
   if(align==1)
      a=TA_RIGHT;
   else if(align==2)
      a=TA_CENTER;
   int top=MGXDbS(y)-(int)MathRound(mgxDbCapOff*mgxDbEmPx);
   mgxDbCanvas.TextOut(MGXDbS(x),top,MGXDbVis(text,digits),clr,a|TA_TOP);
  }
//+------------------------------------------------------------------+
// Latin-only label (logo, language chip); never shaped.
void MGXDbLatin(const int x,const int y,const string text,const uint clr,const int em,const bool strong)
  {
   MGXDbSetFont(em,strong,true);
   int top=MGXDbS(y)-(int)MathRound(mgxDbCapOff*mgxDbEmPx);
   mgxDbCanvas.TextOut(MGXDbS(x),top,text,clr,TA_CENTER|TA_TOP);
  }
//+------------------------------------------------------------------+
// Text anchored at a logical leading edge x (left in EN, right in FA); maxw>0 truncates.
void MGXDbTextStart(const int x,const int y,const string text,const uint clr,const int em,
                    const bool strong,const bool digits,const int maxw=0)
  {
   string t=MGXDbFit(text,maxw,em,strong,digits);
   if(MGXDbRtl())
      MGXDbText(MGX_DB_W-x,y,t,clr,em,1,strong,digits);
   else
      MGXDbText(x,y,t,clr,em,0,strong,digits);
  }
//+------------------------------------------------------------------+
// Text anchored at a logical trailing edge x.
void MGXDbTextEnd(const int x,const int y,const string text,const uint clr,const int em,
                  const bool strong,const bool digits,const int maxw=0)
  {
   string t=MGXDbFit(text,maxw,em,strong,digits);
   if(MGXDbRtl())
      MGXDbText(MGX_DB_W-x,y,t,clr,em,0,strong,digits);
   else
      MGXDbText(x,y,t,clr,em,1,strong,digits);
  }
//+------------------------------------------------------------------+
void MGXDbTextCenter(const int x,const int w,const int y,const string text,const uint clr,
                     const int em,const bool strong,const bool digits)
  {
   int bx=MGXDbMx(x,w);
   MGXDbText(bx+w/2,y,MGXDbFit(text,w-8,em,strong,digits),clr,em,2,strong,digits);
  }
//+------------------------------------------------------------------+
// Caption at the leading edge (muted), value at the trailing edge (strong); never overlap.
// y is the cap-top of the value.
void MGXDbRow(const int x,const int w,const int y,const string caption,const string value,const uint vclr,const bool digits)
  {
   int cw=MGXDbTextWidth(caption,MGX_DB_FS_SM,false,true);
   int vw=MGXDbTextWidth(value,MGX_DB_FS_MD,true,digits);
   int vmax=MathMax(w/2,w-cw-MGX_DB_GAP);
   int cmax=w-MathMin(vw,vmax)-MGX_DB_GAP;
   MGXDbTextStart(x,y+1,caption,MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,cmax);
   MGXDbTextEnd(x+w,y,value,vclr,MGX_DB_FS_MD,true,digits,vmax);
  }
//+------------------------------------------------------------------+
int MGXDbFullHeight()
  {
   return(MGX_DB_HEAD_H+MGX_DB_STATUS_H+MGX_DB_TAB_H+MGX_DB_BODY_H+MGX_DB_GAP+MGX_DB_VOTE_H+MGX_DB_GAP+
          MGX_DB_CTRL_H+MGX_DB_FOOT_H);
  }
//+------------------------------------------------------------------+
int MGXDbMiniHeight()
  {
   return(MGX_DB_HEAD_H+MGX_DB_STATUS_H);
  }
//+------------------------------------------------------------------+
//| Sections (all coordinates logical; text y = top of capital letters)|
//+------------------------------------------------------------------+
void MGXDbPaintHeader()
  {
   const int W=MGX_DB_W;
   const int P=MGX_DB_PAD;
   int hp=MGXDbS(MGX_DB_HEAD_H);
   int wp=mgxDbPxW;
   double rr=MGXDbS(13);
   for(int j=0;j<hp-1;j++)
     {
      int inset=0;
      if(j<rr)
        {
         double dy=rr-j-0.5;
         inset=(int)MathCeil(rr-MathSqrt(MathMax(0.0,rr*rr-dy*dy)));
        }
      uint c=MGXDbMix(MGX_DB_C_HEAD_TOP,MGX_DB_C_BG,(double)j/(double)hp);
      MGXDbFillPx(1+inset,1+j,wp-2-2*inset,1,c);
     }
   int lx0=MGXDbS(P);
   int lw=MGXDbS(W-P)-lx0;
   for(int i=0;i<lw;i++)
     {
      double t=(double)i/(double)lw;
      double fade=MGXDbRtl() ? t : 1.0-t;
      MGXDbBlendPixel(lx0+i,hp-1,MGX_DB_C_ACCENT,0.15+0.75*fade);
     }
   int lx=MGXDbMx(P,44);
   MGXDbRound(lx,11,44,44,10,MGX_DB_C_ACCENT);
   MGXDbLatin(lx+22,27,"MGX",MGX_DB_C_BG,16,true);
   int mx=MGXDbMx(W-P-40,40);
   MGXDbRound(mx,13,40,40,10,MGX_DB_C_CARD2);
   MGXDbLatin(mx+20,mgxDbMinimized ? 26 : 25,mgxDbMinimized ? "+" : "-",MGX_DB_C_ACCENT,22,true);
   MGXDbHit("H_MIN",mx,13,40,40);
   int gx=MGXDbMx(W-P-40-MGX_DB_GAP-88,88);
   MGXDbRound(gx,13,88,40,20,MGX_DB_C_CARD2);
   MGXDbRound(mgxDbLang==1 ? gx+3 : gx+45,16,40,34,17,MGX_DB_C_ACCENT_BG);
   MGXDbLatin(gx+23,28,"FA",mgxDbLang==1 ? MGX_DB_C_ACCENT : MGX_DB_C_MUTED,MGX_DB_FS_SM,true);
   MGXDbLatin(gx+65,28,"EN",mgxDbLang==0 ? MGX_DB_C_ACCENT : MGX_DB_C_MUTED,MGX_DB_FS_SM,true);
   MGXDbHit("H_LANG",gx,13,88,40);
   int room=W-P-40-MGX_DB_GAP-88-MGX_DB_GAP-(P+56);
   MGXDbTextStart(P+56,11,MGXDbT(MGX_S_TITLE),MGX_DB_C_TEXT,MGX_DB_FS_TITLE,true,true,room);
   string pill=MGXDbFit(MGXDbT(mgxDbPillStr),room-24,MGX_DB_FS_SM,true,true);
   int pw=MGXDbTextWidth(pill,MGX_DB_FS_SM,true,true)+24;
   int px=MGXDbMx(P+56,pw);
   MGXDbRound(px,35,pw,24,12,MGXDbLevelBg(mgxDbPillLevel));
   MGXDbText(px+pw/2,41,pill,MGXDbLevelColor(mgxDbPillLevel),MGX_DB_FS_SM,2,true,true);
  }
//+------------------------------------------------------------------+
void MGXDbPaintStatus()
  {
   const int P=MGX_DB_PAD;
   int y=MGX_DB_HEAD_H+4;
   int w=(MGX_DB_W-2*P-3*MGX_DB_GAP)/4;
   int labels[4]={MGX_S_EXEC,MGX_S_PROFILE_CHIP,MGX_S_RISK_CHIP,MGX_S_PAUSE_CHIP};
   for(int i=0;i<4;i++)
     {
      int x=P+i*(w+MGX_DB_GAP);
      MGXDbCard(x,y,w,58,MGX_DB_C_CARD);
      MGXDbTextStart(x+12,y+9,MGXDbT(labels[i]),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,w-20);
      MGXDbDot(x+17,y+39,5,MGXDbLevelColor(mgxDbChipLevel[i]));
      MGXDbTextStart(x+30,y+32,mgxDbChipVal[i],MGXDbLevelColor(mgxDbChipLevel[i]),MGX_DB_FS_MD,true,true,w-38);
     }
  }
//+------------------------------------------------------------------+
// Tabs get widths proportional to their label, so no label is cut.
void MGXDbPaintTabs(const int y)
  {
   const int P=MGX_DB_PAD;
   int ids[MGX_DB_TABS]={MGX_S_TAB_OVERVIEW,MGX_S_TAB_RISK,MGX_S_TAB_PROP,MGX_S_TAB_POS,
                         MGX_S_TAB_PERF,MGX_S_TAB_EVENTS,MGX_S_TAB_DEVICE,MGX_S_TAB_SESS,MGX_S_TAB_VOTE};
   int tw[MGX_DB_TABS];
   int total=0;
   int count=0;
   for(int t=0;t<MGX_DB_TABS;t++)
     {
      tw[t]=0;
      if(t==MGX_DB_TAB_PROP && !mgxDbPropVisible)
         continue;
      tw[t]=MGXDbTextWidth(MGXDbT(ids[t]),MGX_DB_FS_SM,true,true);
      total+=tw[t];
      count++;
     }
   int inner=MGX_DB_W-2*P-4;
   int extra=count>0 ? (inner-total)/count : 0;
   MGXDbCard(P,y,MGX_DB_W-2*P,40,MGX_DB_C_CARD);
   int x=P+2;
   for(int t=0;t<MGX_DB_TABS;t++)
     {
      if(t==MGX_DB_TAB_PROP && !mgxDbPropVisible)
         continue;
      int w=MathMax(24,tw[t]+extra);
      int bx=MGXDbMx(x,w);
      bool active=(t==mgxDbTab);
      if(active)
        {
         MGXDbRound(bx+2,y+4,w-4,32,8,MGX_DB_C_ACCENT_BG);
         MGXDbFill(bx+8,y+34,w-16,2,MGX_DB_C_ACCENT);
        }
      MGXDbText(bx+w/2,y+14,MGXDbFit(MGXDbT(ids[t]),w-4,MGX_DB_FS_SM,true,true),
                active ? MGX_DB_C_ACCENT : MGX_DB_C_MUTED,MGX_DB_FS_SM,2,true,true);
      MGXDbHit("TAB_"+IntegerToString(t),bx,y,w,40);
      x+=w;
     }
  }
//+------------------------------------------------------------------+
void MGXDbPaintOverview(const int y0)
  {
   const int P=MGX_DB_PAD;
   int cw=(MGX_DB_W-2*P-MGX_DB_GAP)/2;
   int kpiLabel[4]={MGX_S_BALANCE,MGX_S_EQUITY,MGX_S_DAY_PL,MGX_S_MARGIN_LEVEL};
   for(int i=0;i<4;i++)
     {
      int x=P+(i%2)*(cw+MGX_DB_GAP);
      int y=y0+(i/2)*66;
      MGXDbCard(x,y,cw,58,MGX_DB_C_CARD);
      MGXDbTextStart(x+14,y+8,MGXDbT(kpiLabel[i]),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,cw-28);
      string v=mgxDbBalance;
      uint c=MGX_DB_C_TEXT;
      if(i==1) v=mgxDbEquity;
      if(i==2)
        {
         v=mgxDbDayPl;
         c=MGXDbLevelColor(mgxDbDayPlLevel);
         if(mgxDbDayPlLevel==3)
            c=MGX_DB_C_TEXT;
        }
      if(i==3) v=mgxDbMargin;
      MGXDbTextStart(x+14,y+29,v,c,MGX_DB_FS_XL,true,true,cw-28);
     }
   int w=MGX_DB_W-2*P;
   int y=y0+136;
   MGXDbCard(P,y,w,5*27+16,MGX_DB_C_CARD);
   int caps[5]={MGX_S_PROFILE,MGX_S_ACCOUNT,MGX_S_HEDGING,MGX_S_LIVE_SPREAD,MGX_S_DURABLE};
   for(int i=0;i<5;i++)
      MGXDbRow(P+14,w-28,y+11+i*27,MGXDbT(caps[i]),mgxDbInfoVal[i],MGXDbLevelColor(mgxDbInfoLevel[i]),i!=1);
  }
//+------------------------------------------------------------------+
void MGXDbPaintRisk(const int y0)
  {
   const int P=MGX_DB_PAD;
   int cw=(MGX_DB_W-2*P-MGX_DB_GAP)/2;
   int titles[2]={MGX_S_DAILY_DD,MGX_S_TOTAL_DD};
   for(int i=0;i<2;i++)
     {
      int x=P+i*(cw+MGX_DB_GAP);
      MGXDbCard(x,y0,cw,140,MGX_DB_C_CARD);
      double f=mgxDbDdFrac[i];
      uint c=MGX_DB_C_ACCENT;
      if(f>=0.8) c=MGX_DB_C_RED;
      else if(f>=0.5) c=MGX_DB_C_AMBER;
      int cy=y0+62;
      MGXDbDonut(x+cw/2,cy,54,9,f,c,mgxDbDdMark[i]);
      MGXDbTextCenter(x+cw/2-40,80,cy-20,mgxDbDdMain[i],f>=0.0 ? MGX_DB_C_TEXT : MGX_DB_C_MUTED,MGX_DB_FS_LG,true,true);
      MGXDbTextCenter(x+cw/2-44,88,cy+4,mgxDbDdSub[i],MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true);
      MGXDbTextCenter(x,cw,y0+121,MGXDbT(titles[i]),MGX_DB_C_TEXT,MGX_DB_FS_MD,true,true);
     }
   int w=MGX_DB_W-2*P;
   int y=y0+148;
   MGXDbCard(P,y,w,76,MGX_DB_C_CARD);
   MGXDbRow(P+14,w-28,y+11,MGXDbT(MGX_S_OPEN_RISK),mgxDbOpenRiskTxt,MGXDbLevelColor(mgxDbOpenRiskLevel),true);
   MGXDbBar(P+14,y+36,w-28,6,mgxDbOpenRiskFrac,MGXDbLevelColor(mgxDbOpenRiskLevel));
   MGXDbRow(P+14,w-28,y+49,MGXDbT(MGX_S_BUDGET),mgxDbBudget,MGX_DB_C_TEXT,true);
   y=y0+232;
   MGXDbCard(P,y,w,MGX_DB_BODY_H-232,MGX_DB_C_CARD);
   MGXDbTextStart(P+14,y+9,MGXDbT(MGX_S_EXPOSURE),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,w-28);
   if(mgxDbExpN==0)
      MGXDbTextCenter(P,w,y+36,MGXDbT(MGX_S_NO_POSITIONS),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true);
   for(int i=0;i<mgxDbExpN && i<2;i++)
     {
      int ry=y+31+i*22;
      MGXDbTextStart(P+14,ry,mgxDbExpSym[i],MGX_DB_C_TEXT,MGX_DB_FS_SM,true,false,90);
      MGXDbBar(P+116,ry+3,w-330,5,mgxDbExpFrac[i],MGXDbLevelColor(mgxDbExpLevel[i]));
      MGXDbTextEnd(P+w-14,ry,mgxDbExpTxt[i],MGXDbLevelColor(mgxDbExpLevel[i]),MGX_DB_FS_SM,false,true,200);
     }
  }
//+------------------------------------------------------------------+
void MGXDbPaintProp(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbCard(P,y0,w,MGX_DB_BODY_H,MGX_DB_C_CARD);
   MGXDbTextStart(P+14,y0+10,MGXDbT(MGX_S_SGB_TITLE),MGX_DB_C_ACCENT,MGX_DB_FS_SM,true,true,w-28);
   int caps[9]={MGX_S_SGB_PLAN,MGX_S_SGB_INIT,MGX_S_SGB_DAY,MGX_S_SGB_TOT,MGX_S_SGB_RISK,
                MGX_S_SGB_TGT,MGX_S_SGB_DAYS,MGX_S_SGB_WKND,MGX_S_SGB_AUTO};
   int y=y0+34;
   for(int i=0;i<9;i++)
     {
      MGXDbRow(P+14,w-28,y,MGXDbT(caps[i]),mgxDbPropVal[i],MGXDbLevelColor(mgxDbPropLevel[i]),true);
      y+=24;
      if(mgxDbPropFrac[i]>=-0.5)
        {
         MGXDbBar(P+14,y-3,w-28,i==5 ? 7 : 4,mgxDbPropFrac[i],i==5 ? MGX_DB_C_ACCENT : MGXDbLevelColor(mgxDbPropLevel[i]));
         y+=i==5 ? 9 : 6;
        }
     }
   MGXDbTextStart(P+14,y0+MGX_DB_BODY_H-22,MGXDbT(MGX_S_WARNINGS)+": "+mgxDbPropWarn,MGX_DB_C_AMBER,MGX_DB_FS_SM,false,true,w-28);
  }
//+------------------------------------------------------------------+
void MGXDbPaintPositions(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbCard(P,y0,w,MGX_DB_BODY_H,MGX_DB_C_CARD);
   int colX[7]={14,130,202,278,398,488,w-6};
   int heads[6]={MGX_S_SYMBOL,MGX_S_SIDE,MGX_S_LOTS,MGX_S_PL,MGX_S_SL,MGX_S_TP};
   for(int c=0;c<6;c++)
      MGXDbTextStart(P+colX[c],y0+13,MGXDbT(heads[c]),MGX_DB_C_MUTED,MGX_DB_FS_SM,true,true,colX[c+1]-colX[c]-6);
   MGXDbFill(MGXDbMx(P+12,w-24),y0+36,w-24,1,MGX_DB_C_LINE);
   if(mgxDbPosN==0)
      MGXDbTextCenter(P,w,y0+140,MGXDbT(MGX_S_NO_POSITIONS),MGX_DB_C_MUTED,MGX_DB_FS_MD,false,true);
   for(int r=0;r<mgxDbPosN && r<9;r++)
     {
      int ry=y0+49+r*28;
      if(r%2==1)
         MGXDbRound(MGXDbMx(P+8,w-16),ry-7,w-16,26,6,MGX_DB_C_CARD2);
      for(int c=0;c<6;c++)
        {
         uint clr=MGX_DB_C_TEXT;
         if(c==1) clr=mgxDbPosCell[r][1]==MGXDbT(MGX_S_BUY) ? MGX_DB_C_ACCENT : MGX_DB_C_RED;
         if(c==3) clr=MGXDbLevelColor(mgxDbPosLevel[r]);
         MGXDbTextStart(P+colX[c],ry,mgxDbPosCell[r][c],clr,MGX_DB_FS_MD,c==0 || c==3,c!=0,colX[c+1]-colX[c]-6);
        }
     }
  }
//+------------------------------------------------------------------+
void MGXDbPaintPerformance(const int y0)
  {
   const int P=MGX_DB_PAD;
   int cw=(MGX_DB_W-2*P-2*MGX_DB_GAP)/3;
   int labels[3]={MGX_S_TODAY,MGX_S_WEEK,MGX_S_MONTH};
   for(int i=0;i<3;i++)
     {
      int x=P+i*(cw+MGX_DB_GAP);
      MGXDbCard(x,y0,cw,64,MGX_DB_C_CARD);
      MGXDbTextStart(x+12,y0+9,MGXDbT(labels[i]),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,cw-24);
      uint c=mgxDbPerfLevel[i]==3 ? MGX_DB_C_TEXT : MGXDbLevelColor(mgxDbPerfLevel[i]);
      MGXDbTextStart(x+12,y0+33,mgxDbPerfVal[i],c,MGX_DB_FS_LG,true,true,cw-24);
     }
   int w=MGX_DB_W-2*P;
   int y=y0+72;
   MGXDbCard(P,y,w,4*28+14,MGX_DB_C_CARD);
   int caps[4]={MGX_S_WINRATE,MGX_S_PF,MGX_S_TRADES,MGX_S_MAXDD};
   for(int i=0;i<4;i++)
      MGXDbRow(P+14,w-28,y+11+i*28,MGXDbT(caps[i]),mgxDbPerfStat[i],MGX_DB_C_TEXT,true);
   y=y0+72+4*28+14+8;
   int h=MGX_DB_BODY_H-(y-y0);
   MGXDbCard(P,y,w,h,MGX_DB_C_CARD);
   MGXDbTextStart(P+14,y+9,MGXDbT(MGX_S_EQUITY_CURVE),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,w-28);
   if(mgxDbPerfHasDeals && mgxDbPerfSparkN>=2)
      MGXDbSpark(P+14,y+30,w-28,h-40,mgxDbPerfSpark,mgxDbPerfSparkN,MGX_DB_C_ACCENT);
   else
      MGXDbTextCenter(P,w,y+h/2,MGXDbT(MGX_S_NO_DEALS),MGX_DB_C_MUTED,MGX_DB_FS_MD,false,true);
  }
//+------------------------------------------------------------------+
void MGXDbPaintEvents(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbCard(P,y0,w,MGX_DB_BODY_H,MGX_DB_C_CARD);
   MGXDbTextStart(P+14,y0+10,MGXDbT(MGX_S_EVENTS_TITLE),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,w-28);
   if(mgxDbEvtCount==0)
      MGXDbTextCenter(P,w,y0+140,MGXDbT(MGX_S_NO_EVENTS),MGX_DB_C_MUTED,MGX_DB_FS_MD,false,true);
   for(int i=0;i<mgxDbEvtCount && i<6;i++)
     {
      int slot=(mgxDbEvtHead-1-i+MGX_DB_EVENTS*2)%MGX_DB_EVENTS;
      int ry=y0+38+i*45;
      string name=mgxDbEvtName[slot];
      uint c=MGX_DB_C_TEXT;
      if(StringFind(name,"REFUSED")>=0 || StringFind(name,"FAIL")>=0 || StringFind(name,"MISMATCH")>=0 || StringFind(name,"LOCK")>=0)
         c=MGX_DB_C_AMBER;
      // Event names and details are English audit tokens; draw them LTR at the leading edge.
      MGXDbTextStart(P+14,ry,name,c,MGX_DB_FS_SM,true,false,w-120);
      MGXDbTextEnd(P+w-14,ry,mgxDbEvtTime[slot],MGX_DB_C_MUTED,MGX_DB_FS_SM,false,false);
      MGXDbTextStart(P+14,ry+21,mgxDbEvtDetail[slot],MGX_DB_C_MUTED,MGX_DB_FS_SM,false,false,w-28);
     }
  }
//+------------------------------------------------------------------+
void MGXDbPaintDevice(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbCard(P,y0,w,MGX_DB_BODY_H,MGX_DB_C_CARD);
   int caps[8]={MGX_S_DEVICE_ID,MGX_S_STATUS,MGX_S_DEVICE_CHECK,MGX_S_TERMINAL,MGX_S_BROKER,
                MGX_S_BUILD,MGX_S_ACCOUNT,MGX_S_MOBILE};
   for(int i=0;i<8;i++)
     {
      int ry=y0+14+i*31;
      if(i==1)
         MGXDbDot(P+w-20,ry+6,6,MGXDbLevelColor(mgxDbDevLevel[i]));
      MGXDbRow(P+14,i==1 ? w-46 : w-28,ry,MGXDbT(caps[i]),mgxDbDevVal[i],
               mgxDbDevLevel[i]==3 ? MGX_DB_C_TEXT : MGXDbLevelColor(mgxDbDevLevel[i]),i==1 || i==7);
      if(i<7)
         MGXDbFill(MGXDbMx(P+14,w-28),ry+24,w-28,1,MGX_DB_C_LINE);
     }
   MGXDbTextCenter(P,w,y0+MGX_DB_BODY_H-24,MGXDbT(MGX_S_NOT_HW),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true);
  }
//+------------------------------------------------------------------+
void MGXDbPaintSessions(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   int cw=(w-MGX_DB_GAP)/2;
   int names[4]={MGX_S_SYDNEY,MGX_S_TOKYO,MGX_S_LONDON,MGX_S_NEWYORK};
   for(int i=0;i<4;i++)
     {
      int x=P+(i%2)*(cw+MGX_DB_GAP);
      int y=y0+(i/2)*90;
      uint c=mgxDbSessOpen[i]==1 ? MGX_DB_C_ACCENT : MGX_DB_C_MUTED;
      MGXDbCard(x,y,cw,82,MGX_DB_C_CARD);
      MGXDbDot(x+20,y+16,5,c);
      MGXDbTextStart(x+32,y+11,MGXDbT(names[i]),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,cw-44);
      MGXDbTextStart(x+14,y+34,mgxDbSessTime[i],MGX_DB_C_TEXT,MGX_DB_FS_XL,true,true,cw-28);
      MGXDbTextStart(x+14,y+62,MGXDbT(mgxDbSessOpen[i]==1 ? MGX_S_OPEN : MGX_S_CLOSED),c,MGX_DB_FS_SM,true,true,cw-28);
     }
   int y=y0+184;
   MGXDbCard(P,y,w,76,MGX_DB_C_CARD);
   MGXDbRow(P+14,w-28,y+14,MGXDbT(MGX_S_SERVER_TIME),mgxDbServerTime,MGX_DB_C_TEXT,true);
   MGXDbRow(P+14,w-28,y+44,MGXDbT(MGX_S_TEHRAN_TIME),mgxDbTehranTime,MGX_DB_C_ACCENT,true);
  }
//+------------------------------------------------------------------+
uint MGXDbStanceColor(const int stance)
  {
   if(stance==MGX_V_LONG) return(MGX_DB_C_ACCENT);
   if(stance==MGX_V_SHORT) return(MGX_DB_C_RED);
   if(stance==MGX_V_ENDORSE) return(MGX_DB_C_BLUE);
   if(stance==MGX_V_BLOCK) return(MGX_DB_C_AMBER);
   return(MGX_DB_C_MUTED);
  }
//+------------------------------------------------------------------+
int MGXDbStanceStr(const int stance)
  {
   if(stance==MGX_V_LONG) return(MGX_S_ST_BUY);
   if(stance==MGX_V_SHORT) return(MGX_S_ST_SELL);
   if(stance==MGX_V_ENDORSE) return(MGX_S_ST_OK);
   if(stance==MGX_V_BLOCK) return(MGX_S_ST_BLOCK);
   return(MGX_S_ST_NEUTRAL);
  }
//+------------------------------------------------------------------+
int MGXDbFinalStr()
  {
   if(!mgxDbVReady) return(MGX_S_F_WAIT);
   if(mgxDbQFinal==MGX_F_RISK_VETO) return(MGX_S_F_RISK_VETO);
   if(mgxDbQFinal==MGX_F_WOULD_ENTER) return(mgxDbQSide==MGX_V_LONG ? MGX_S_F_WOULD_BUY : MGX_S_F_WOULD_SELL);
   return(MGX_S_F_NO_TRADE);
  }
//+------------------------------------------------------------------+
uint MGXDbFinalColor()
  {
   if(!mgxDbVReady) return(MGX_DB_C_MUTED);
   if(mgxDbQFinal==MGX_F_RISK_VETO) return(MGX_DB_C_AMBER);
   if(mgxDbQFinal==MGX_F_WOULD_ENTER) return(mgxDbQSide==MGX_V_LONG ? MGX_DB_C_ACCENT : MGX_DB_C_RED);
   return(MGX_DB_C_TEXT);
  }
//+------------------------------------------------------------------+
void MGXDbShadowBadge(const int xEdge,const int y)
  {
   string badge=MGXDbT(MGX_S_SHADOW);
   int bw=MGXDbTextWidth(badge,MGX_DB_FS_SM,true,true)+24;
   int bx=MGXDbMx(xEdge-bw,bw);
   MGXDbRound(bx,y,bw,26,13,MGX_DB_C_AMBER_BG);
   MGXDbText(bx+bw/2,y+8,badge,MGX_DB_C_AMBER,MGX_DB_FS_SM,2,true,true);
  }
//+------------------------------------------------------------------+
// Consensus tab: all 8 voters with stance and confidence, plus the quorum.
void MGXDbPaintVoters(const int y0)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbShadowBadge(P+w,y0);
   MGXDbTextStart(P+2,y0+6,MGXDbT(MGX_S_VOTERS),MGX_DB_C_TEXT,MGX_DB_FS_MD,true,true,w-250);
   int voters[8]={MGX_S_V_TREND,MGX_S_V_MOM,MGX_S_V_STRUCT,MGX_S_V_DXY,
                  MGX_S_V_VOL,MGX_S_V_SESS,MGX_S_V_SPREAD,MGX_S_V_NEWS};
   int cw=(w-3*MGX_DB_GAP)/4;
   for(int i=0;i<8;i++)
     {
      int x=P+(i%4)*(cw+MGX_DB_GAP);
      int vy=y0+38+(i/4)*76;
      MGXDbCard(x,vy,cw,68,MGX_DB_C_CARD);
      int st=mgxDbVReady ? mgxDbVStance[i] : MGX_V_ABSTAIN;
      uint sc=mgxDbVReady ? MGXDbStanceColor(st) : MGX_DB_C_MUTED;
      bool warn=(mgxDbVReady && mgxDbVWarn[i]);
      if(warn)
         sc=MGX_DB_C_AMBER;
      MGXDbDot(x+16,vy+17,5,sc);
      MGXDbTextStart(x+28,vy+11,MGXDbT(voters[i]),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,cw-36);
      string vote=MGXDbT(MGX_S_ST_WAIT);
      if(mgxDbVReady)
        {
         vote=MGXDbT(MGXDbStanceStr(st));
         if(st!=MGX_V_ABSTAIN)
            vote=vote+" "+DoubleToString(mgxDbVConf[i],2);
        }
      if(warn)
         vote=MGXDbT(MGX_S_NO_DATA);
      MGXDbTextStart(x+12,vy+39,vote,sc,MGX_DB_FS_MD,true,true,cw-20);
     }
   int qy=y0+38+2*76;
   int qh=MGX_DB_BODY_H-(qy-y0);
   MGXDbCard(P,qy,w,qh,MGX_DB_C_CARD);
   string reason=MGXConsensusReasonName(mgxDbQReason);
   int rw=MGXDbTextWidth(reason,MGX_DB_FS_SM,false,false);
   MGXDbTextStart(P+14,qy+11,MGXDbT(MGXDbFinalStr()),MGXDbFinalColor(),MGX_DB_FS_LG,true,true,w-28-MathMin(rw,230)-MGX_DB_GAP);
   if(mgxDbVReady)
      MGXDbTextEnd(P+w-14,qy+16,reason,MGX_DB_C_MUTED,MGX_DB_FS_SM,false,false,230);
   MGXDbFill(MGXDbMx(P+14,w-28),qy+42,w-28,1,MGX_DB_C_LINE);
   if(mgxDbVReady)
     {
      int sw=(w-28)/3;
      MGXDbTextStart(P+14,qy+54,MGXDbT(MGX_S_Q_AGREE)+" "+IntegerToString(mgxDbQAgree)+"/8",MGX_DB_C_TEXT,MGX_DB_FS_SM,true,true,sw-6);
      MGXDbTextStart(P+14+sw,qy+54,MGXDbT(MGX_S_Q_DIR)+" "+IntegerToString(mgxDbQDir)+"/4",MGX_DB_C_TEXT,MGX_DB_FS_SM,true,true,sw-6);
      MGXDbTextStart(P+14+2*sw,qy+54,MGXDbT(MGX_S_Q_CONF)+" "+DoubleToString(mgxDbQConf,2),MGX_DB_C_TEXT,MGX_DB_FS_SM,true,true,sw-6);
     }
   MGXDbTextStart(P+14,qy+78,MGXDbT(MGX_S_Q_RULE),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,w-28);
  }
//+------------------------------------------------------------------+
// Always-visible consensus summary: result, 8 stance dots, shadow label. Click opens the tab.
void MGXDbPaintVoteStrip(const int y)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   MGXDbCard(P,y,w,MGX_DB_VOTE_H,MGX_DB_C_CARD);
   MGXDbShadowBadge(P+w-12,y+8);
   MGXDbTextStart(P+14,y+13,MGXDbT(MGXDbFinalStr()),MGXDbFinalColor(),MGX_DB_FS_MD,true,true,w-24-12-220);
   for(int i=0;i<8;i++)
     {
      uint sc=mgxDbVReady ? MGXDbStanceColor(mgxDbVStance[i]) : MGX_DB_C_BTN_OFF_T;
      MGXDbDot(P+22+i*24,y+53,7,sc);
     }
   string stat="";
   if(mgxDbVReady)
      stat=MGXDbT(MGX_S_Q_AGREE)+" "+IntegerToString(mgxDbQAgree)+"/8  "+DoubleToString(mgxDbQConf,2);
   MGXDbTextEnd(P+w-14,y+46,stat,MGX_DB_C_TEXT,MGX_DB_FS_SM,true,true,w-14-210);
   MGXDbHit("TAB_"+IntegerToString(MGX_DB_TAB_VOTE),MGXDbMx(P,w),y,w,MGX_DB_VOTE_H);
  }
//+------------------------------------------------------------------+
void MGXDbPaintControls(const int y)
  {
   const int P=MGX_DB_PAD;
   int w=MGX_DB_W-2*P;
   int bx=MGXDbMx(P,w);
   if(mgxDbPausedNow)
     {
      MGXDbRound(bx,y,w,40,10,MGX_DB_C_ACCENT);
      MGXDbRound(bx+1,y+1,w-2,38,9,MGX_DB_C_ACCENT_BG);
      MGXDbText(bx+w/2,y+14,MGXDbT(MGX_S_PAUSED_BTN),MGX_DB_C_ACCENT,MGX_DB_FS_MD,2,true,true);
     }
   else
     {
      MGXDbRound(bx,y,w,40,10,MGX_DB_C_AMBER);
      MGXDbRound(bx+1,y+1,w-2,38,9,MGX_DB_C_AMBER_BG);
      MGXDbText(bx+w/2,y+14,MGXDbT(MGX_S_PAUSE),MGX_DB_C_AMBER,MGX_DB_FS_MD,2,true,true);
     }
   MGXDbHit("B_PAUSE",bx,y,w,40);
   string keys[4]={"B_RESUME","B_CALL","B_CWIN","B_CLOS"};
   int labels[4]={MGX_S_RESUME,MGX_S_CLOSE_ALL,MGX_S_CLOSE_WIN,MGX_S_CLOSE_LOSS};
   string tag=MGXDbT(mgxDbLockedNow ? MGX_S_LOCKED_TAG : MGX_S_NO_PATH_TAG);
   int cw=(w-3*6)/4;
   for(int i=0;i<4;i++)
     {
      int x=MGXDbMx(P+i*(cw+6),cw);
      // RESUME (i==0) is never live. Close buttons are live only on a demo account.
      bool live=(i>0 && mgxDbCloseEnabled);
      bool confirm=(live && mgxDbClosePending==i);
      if(!live)
        {
         MGXDbRound(x,y+48,cw,52,8,MGX_DB_C_BTN_OFF);
         MGXDbText(x+cw/2,y+58,MGXDbFit(MGXDbT(labels[i]),cw-6,MGX_DB_FS_SM,true,true),MGX_DB_C_BTN_OFF_T,MGX_DB_FS_SM,2,true,true);
         MGXDbText(x+cw/2,y+79,MGXDbFit(tag,cw-6,MGX_DB_FS_SM,false,true),MGX_DB_C_BTN_OFF_T,MGX_DB_FS_SM,2,false,true);
         MGXDbHit(keys[i],x,y+48,cw,52);
         continue;
        }
      uint fg=confirm ? MGX_DB_C_RED : MGX_DB_C_AMBER;
      MGXDbRound(x,y+48,cw,52,8,fg);
      MGXDbRound(x+1,y+49,cw-2,50,7,confirm ? MGX_DB_C_RED_BG : MGX_DB_C_AMBER_BG);
      string label=confirm ? MGXDbT(MGX_S_CONFIRM)+" "+IntegerToString(mgxDbCloseSecsLeft) : MGXDbT(labels[i]);
      MGXDbText(x+cw/2,y+58,MGXDbFit(label,cw-6,MGX_DB_FS_SM,true,true),fg,MGX_DB_FS_SM,2,true,true);
      MGXDbText(x+cw/2,y+79,MGXDbFit(MGXDbT(MGX_S_DEMO_ONLY),cw-6,MGX_DB_FS_SM,false,true),fg,MGX_DB_FS_SM,2,false,true);
      MGXDbHit(confirm ? "B_CONFIRM" : keys[i],x,y+48,cw,52);
     }
  }
//+------------------------------------------------------------------+
// Paints the whole panel into mgxDbCanvas (logical MGX_DB_W x mgxDbH, scaled).
void MGXDbPaint()
  {
   mgxDbHitN=0;
   mgxDbPxW=MGXDbS(MGX_DB_W);
   mgxDbPxH=MGXDbS(mgxDbH);
   mgxDbCanvas.Erase(0);
   MGXDbRoundPx(0,0,mgxDbPxW,mgxDbPxH,MGXDbS(14),MGX_DB_C_LINE);
   MGXDbRoundPx(1,1,mgxDbPxW-2,mgxDbPxH-2,MGXDbS(14)-1,MGX_DB_C_BG);
   MGXDbPaintHeader();
   MGXDbPaintStatus();
   if(mgxDbMinimized)
      return;
   int y=MGX_DB_HEAD_H+MGX_DB_STATUS_H;
   MGXDbPaintTabs(y);
   y+=MGX_DB_TAB_H;
   if(mgxDbTab==MGX_DB_TAB_RISK)
      MGXDbPaintRisk(y);
   else if(mgxDbTab==MGX_DB_TAB_PROP && mgxDbPropVisible)
      MGXDbPaintProp(y);
   else if(mgxDbTab==MGX_DB_TAB_POS)
      MGXDbPaintPositions(y);
   else if(mgxDbTab==MGX_DB_TAB_PERF)
      MGXDbPaintPerformance(y);
   else if(mgxDbTab==MGX_DB_TAB_EVENTS)
      MGXDbPaintEvents(y);
   else if(mgxDbTab==MGX_DB_TAB_DEVICE)
      MGXDbPaintDevice(y);
   else if(mgxDbTab==MGX_DB_TAB_SESS)
      MGXDbPaintSessions(y);
   else if(mgxDbTab==MGX_DB_TAB_VOTE)
      MGXDbPaintVoters(y);
   else
      MGXDbPaintOverview(y);
   y+=MGX_DB_BODY_H+MGX_DB_GAP;
   MGXDbPaintVoteStrip(y);
   y+=MGX_DB_VOTE_H+MGX_DB_GAP;
   MGXDbPaintControls(y);
   y+=MGX_DB_CTRL_H;
   string ver="v"+mgxDbVersion;
   int vw=MGXDbTextWidth(ver,MGX_DB_FS_SM,false,false);
   MGXDbTextStart(MGX_DB_PAD,y+7,MGXDbT(MGX_S_FOOT),MGX_DB_C_MUTED,MGX_DB_FS_SM,false,true,MGX_DB_W-2*MGX_DB_PAD-vw-MGX_DB_GAP);
   MGXDbTextEnd(MGX_DB_W-MGX_DB_PAD,y+7,ver,MGX_DB_C_MUTED,MGX_DB_FS_SM,false,false);
  }
//@@MGX_DB_VIEW_END
//+------------------------------------------------------------------+
void AuditEvent(string eventName,string details)
  {
   MGXDbRecordEvent(TimeToString(TimeCurrent(),TIME_SECONDS),eventName,details);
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
// Strategy Tester only, opt-in (InpTesterAutoInitRiskState, default false).
// Seeds a FRESH durable snapshot in the tester-only namespace from the tester
// deposit, using this EA's own V3 writer (WriteRiskSnapshotUnlocked), so the
// schema/checksum cannot drift from MGX_Initialize_Risk_State.mq5. It never
// runs on a real/demo chart or in an optimization, never touches the
// "MGX_RiskState_" namespace, and never changes any execution lock: the
// normal LoadRiskState() reload (checksum, scope, merge rules) still runs
// afterwards. Any failure leaves the EA fail-closed.
//+------------------------------------------------------------------+
void TesterAutoInitRiskState()
  {
   if(!InpTesterAutoInitRiskState)
      return;
   if(!MGX_IsStrategyTesterRun() || MQLInfoInteger(MQL_OPTIMIZATION)!=0)
     {
      Print("MGX: InpTesterAutoInitRiskState rejected outside a single Strategy Tester run; durable risk state NOT initialized (fail-closed).");
      AuditEvent("TESTER_RISK_STATE_AUTOINIT_REJECTED",
                 "InpTesterAutoInitRiskState=true outside a single Strategy Tester run; durable risk state not initialized; new entries remain disabled");
      return;
     }
   double testerEquity=AccountInfoDouble(ACCOUNT_EQUITY);
   datetime testerNow=TimeCurrent();
   if(!MathIsValidNumber(testerEquity) || testerEquity<=0.0 || testerNow<=0 ||
      StringFind(RiskStateFileName(),MGX_TESTER_RISK_STATE_PREFIX)!=0)
     {
      AuditEvent("TESTER_RISK_STATE_AUTOINIT_FAILED",
                 "Invalid tester equity, tester time or file namespace; durable risk state not initialized; new entries remain disabled");
      return;
     }
   dailyLockKey=StateKey("DAILY_LOCK");
   drawdownLockKey=StateKey("DD_LOCK");
   int lockHandle=FileOpen(RiskStateLockName(),FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(lockHandle==INVALID_HANDLE)
     {
      AuditEvent("TESTER_RISK_STATE_AUTOINIT_FAILED",
                 "Tester risk-state lock is busy or unavailable; durable risk state not initialized; new entries remain disabled");
      return;
     }
   // Every tester run starts from a clean slate: replace only the tester-namespace files.
   FileDelete(RiskStateFileName(),FILE_COMMON);
   FileDelete(RiskStateFileName()+".tmp",FILE_COMMON);
   int testerDay=DayKey(testerNow);
   bool seeded=GlobalVariableSet(StateKey("DAY"),(double)testerDay)!=0 &&
               GlobalVariableSet(StateKey("DAY_EQ"),testerEquity)!=0 &&
               GlobalVariableSet(StateKey("PEAK_EQ"),testerEquity)!=0 &&
               GlobalVariableSet(dailyLockKey,0.0)!=0 &&
               GlobalVariableSet(drawdownLockKey,0.0)!=0;
   bool written=seeded && WriteRiskSnapshotUnlocked();
   FileClose(lockHandle);
   if(!written)
     {
      GlobalVariableDel(StateKey("DAY"));
      GlobalVariableDel(StateKey("DAY_EQ"));
      GlobalVariableDel(StateKey("PEAK_EQ"));
      GlobalVariableDel(dailyLockKey);
      GlobalVariableDel(drawdownLockKey);
      durableSnapshotCacheValid=false;
      AuditEvent("TESTER_RISK_STATE_AUTOINIT_FAILED",
                 "Tester durable snapshot write failed; durable risk state not initialized; new entries remain disabled");
      return;
     }
   AuditEvent("TESTER_RISK_STATE_AUTOINIT",
              StringFormat("tester-only fresh durable risk state V3 seeded: file=%s day=%d equity=%s peak=%s daily_lock=0 drawdown_lock=0 execution=LOCKED",
                           RiskStateFileName(),testerDay,DoubleToString(testerEquity,2),DoubleToString(testerEquity,2)));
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
         // Fail closed on every tick; only the audit CSV write is rate-limited.
         dailyStateHealthy=false;
         datetime reloadFailNow=TimeCurrent();
         if(reloadFailNow<=0)
            reloadFailNow=TimeLocal();
         if(!durableReloadFailAuditActive ||
            reloadFailNow<durableReloadFailLastAuditAt ||
            reloadFailNow-durableReloadFailLastAuditAt>=MGX_RELOAD_FAIL_AUDIT_INTERVAL_SEC)
           {
            string reloadFailDetails="Durable risk snapshot unavailable; new entries remain disabled";
            if(durableReloadFailSuppressed>0)
               reloadFailDetails+="; suppressed_repeats="+(string)durableReloadFailSuppressed;
            AuditEvent("DURABLE_RISK_STATE_RELOAD_FAILED",reloadFailDetails);
            durableReloadFailAuditActive=true;
            durableReloadFailLastAuditAt=reloadFailNow;
            durableReloadFailSuppressed=0;
           }
         else
            durableReloadFailSuppressed++;
         return;
        }
      if(durableReloadFailAuditActive)
        {
         AuditEvent("DURABLE_RISK_STATE_RELOAD_RECOVERED",
                    "Durable risk snapshot reloaded; suppressed_repeats="+(string)durableReloadFailSuppressed);
         durableReloadFailAuditActive=false;
         durableReloadFailLastAuditAt=0;
         durableReloadFailSuppressed=0;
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
   // Per-profile cap plus dynamic daily-DD and spread throttles (fail closed).
   double effectiveRiskPct=MGX_EffectiveRiskPercent();
   if(!MathIsValidNumber(effectiveRiskPct) || effectiveRiskPct<=0.0)
      return(0.0);
   riskCash=MathMin(riskCash,equity*effectiveRiskPct/100.0);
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
   if(mgxDeviceIdMismatch || MGXSgbBlocksEntries())
     {
      AuditEvent("PROP_OR_DEVICE_ENTRY_BLOCK",
                 StringFormat("device_status=%s sgb=%s",MGXDeviceIdStatus(),MGXSgbBlockReason()));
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
//+------------------------------------------------------------------+
//| MGX inbound command contract v1 (read-only shadow, NO_TRADE).    |
//| MGX Core proposes; this EA only re-runs its own local vetoes and |
//| logs WOULD_ACCEPT / WOULD_VETO. Nothing here calls PlaceEntry or |
//| any CTrade method; the three execution locks remain false.       |
//+------------------------------------------------------------------+
#define MGX_COMMAND_COLUMNS 15
#define MGX_DD_THROTTLE_REDUCE_AT 0.50
#define MGX_DD_THROTTLE_BLOCK_AT 0.80
#define MGX_DD_THROTTLE_REDUCED_MULTIPLIER 0.50
#define MGX_SPREAD_THROTTLE_START_RATIO 0.50
#define MGX_SPREAD_THROTTLE_FLOOR_MULTIPLIER 0.50

long mgxLastCommandSeq=0;
bool mgxCommandInvalidReported=false;

string MGXCommandColumn(const int index)
  {
   switch(index)
     {
      case 0: return("contract_version");
      case 1: return("record_type");
      case 2: return("seq");
      case 3: return("nonce");
      case 4: return("expires_at_utc");
      case 5: return("profile_id");
      case 6: return("symbol");
      case 7: return("side");
      case 8: return("proposed_risk_percent");
      case 9: return("regime_verdict");
      case 10: return("regime_risk_multiplier");
      case 11: return("exit_proposal");
      case 12: return("trade_signal");
      case 13: return("execution_allowed");
      case 14: return("sha256");
     }
   return("");
  }
//+------------------------------------------------------------------+
string MGXProfileId(const ENUM_MGX_ACCOUNT_PROFILE profile)
  {
   switch(profile)
     {
      case MGX_PROFILE_DEMO: return("DEMO");
      case MGX_PROFILE_PROP_CHALLENGE: return("PROP_CHALLENGE");
      case MGX_PROFILE_PROP_FUNDED: return("PROP_FUNDED");
      case MGX_PROFILE_PERSONAL_REAL: return("PERSONAL_REAL");
     }
   return("UNKNOWN");
  }
//+------------------------------------------------------------------+
//| Per-profile limits table. Only DEMO is validation-eligible. The   |
//| non-DEMO rows are inert placeholder ceilings: they stay BLOCKED   |
//| until a versioned PropRuleSet / AccountLimitPolicy is reviewed.   |
//| Mirrored by mgx.account_survival.EA_PROFILE_LIMITS.               |
//+------------------------------------------------------------------+
bool MGX_ProfileLimits(const ENUM_MGX_ACCOUNT_PROFILE profile,bool &eligible,
                       double &maxRiskPct,double &dailyLossPct,
                       double &maxDdPct,int &maxPositions)
  {
   eligible=false;
   maxRiskPct=0.0;
   dailyLossPct=0.0;
   maxDdPct=0.0;
   maxPositions=0;
   switch(profile)
     {
      case MGX_PROFILE_DEMO:
         eligible=true; maxRiskPct=0.50; dailyLossPct=1.0; maxDdPct=5.0; maxPositions=3;
         return(true);
      case MGX_PROFILE_PROP_CHALLENGE:
         eligible=false; maxRiskPct=0.25; dailyLossPct=2.0; maxDdPct=4.0; maxPositions=2;
         return(true);
      case MGX_PROFILE_PROP_FUNDED:
         eligible=false; maxRiskPct=0.25; dailyLossPct=2.0; maxDdPct=4.0; maxPositions=2;
         return(true);
      case MGX_PROFILE_PERSONAL_REAL:
         eligible=false; maxRiskPct=0.25; dailyLossPct=1.0; maxDdPct=5.0; maxPositions=2;
         return(true);
     }
   return(false);
  }
//+------------------------------------------------------------------+
//| Dynamic daily-DD throttle: 1.0 below 50% of the daily-loss limit, |
//| 0.5 from 50% to <80%, 0.0 at >=80%. Invalid inputs fail closed.   |
//+------------------------------------------------------------------+
double MGX_DailyDrawdownThrottle(const double dailyLossUsedPct,const double dailyLossLimitPct)
  {
   if(!MathIsValidNumber(dailyLossUsedPct) || !MathIsValidNumber(dailyLossLimitPct) ||
      dailyLossLimitPct<=0.0)
      return(0.0);
   double ratio=MathMax(0.0,dailyLossUsedPct)/dailyLossLimitPct;
   if(ratio>=MGX_DD_THROTTLE_BLOCK_AT)
      return(0.0);
   if(ratio>=MGX_DD_THROTTLE_REDUCE_AT)
      return(MGX_DD_THROTTLE_REDUCED_MULTIPLIER);
   return(1.0);
  }
//+------------------------------------------------------------------+
//| Spread-scaled risk: 1.0 up to 50% of max spread, linear down to   |
//| 0.5 at max spread, 0.0 above max spread or on invalid inputs.     |
//+------------------------------------------------------------------+
double MGX_SpreadRiskMultiplier(const double spreadPoints,const double maxSpreadPoints)
  {
   if(!MathIsValidNumber(spreadPoints) || !MathIsValidNumber(maxSpreadPoints) ||
      maxSpreadPoints<=0.0 || spreadPoints<0.0)
      return(0.0);
   double ratio=spreadPoints/maxSpreadPoints;
   if(ratio>1.0)
      return(0.0);
   if(ratio<=MGX_SPREAD_THROTTLE_START_RATIO)
      return(1.0);
   double span=1.0-MGX_SPREAD_THROTTLE_START_RATIO;
   return(1.0-(ratio-MGX_SPREAD_THROTTLE_START_RATIO)/span*(1.0-MGX_SPREAD_THROTTLE_FLOOR_MULTIPLIER));
  }
//+------------------------------------------------------------------+
//| Effective local risk cap (percent of equity) for the selected     |
//| profile after the daily-DD and spread throttles. Non-eligible     |
//| profiles always return 0.0.                                       |
//+------------------------------------------------------------------+
double MGX_EffectiveRiskPercent()
  {
   bool eligible=false;
   double maxRiskPct=0.0,dailyLossPct=0.0,maxDdPct=0.0;
   int maxPositions=0;
   if(!MGX_ProfileLimits(InpAccountProfile,eligible,maxRiskPct,dailyLossPct,maxDdPct,maxPositions) ||
      !eligible)
      return(0.0);
   double dailyLimit=MathMin(InpMaxDailyLossPercent,dailyLossPct);
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(equity) || equity<=0.0 ||
      !MathIsValidNumber(dayStartEquity) || dayStartEquity<=0.0)
      return(0.0);
   double dailyLossUsedPct=(dayStartEquity-equity)/dayStartEquity*100.0;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.ask<=0.0 || tick.bid<=0.0 || tick.ask<tick.bid)
      return(0.0);
   double spreadPoints=(tick.ask-tick.bid)/_Point;
   double riskPct=MathMin(InpRiskPercent,maxRiskPct)*
                  MGX_DailyDrawdownThrottle(dailyLossUsedPct,dailyLimit)*
                  MGX_SpreadRiskMultiplier(spreadPoints,(double)InpMaxSpreadPoints);
   if(!MathIsValidNumber(riskPct) || riskPct<0.0)
      return(0.0);
   return(riskPct);
  }
//+------------------------------------------------------------------+
void MGXAppendReason(string &reasons,const string reason)
  {
   if(StringLen(reasons)>0)
      reasons+="+";
   reasons+=reason;
  }
//+------------------------------------------------------------------+
datetime MGXParseUtcSeconds(const string value)
  {
   // Contract format: YYYY-MM-DDTHH:MM:SSZ. Anything else returns 0.
   if(StringLen(value)!=20 || StringSubstr(value,19,1)!="Z" || StringSubstr(value,10,1)!="T")
      return(0);
   string text=StringSubstr(value,0,19);
   StringReplace(text,"-",".");
   StringReplace(text,"T"," ");
   return(StringToTime(text));
  }
//+------------------------------------------------------------------+
//| Read-only command reader: header row + exactly one record.        |
//+------------------------------------------------------------------+
string MGXCommandFileName()
  {
   return("MGX_EA_Command_"+(string)InpMagicNumber+"_"+_Symbol+".csv");
  }
//+------------------------------------------------------------------+
bool MGX_ReadCommandRecord(string &fields[])
  {
   ArrayResize(fields,0);
   string fileName=MGXCommandFileName();
   if(!FileIsExist(fileName))
      return(false);
   int handle=FileOpen(fileName,FILE_READ|FILE_CSV|FILE_ANSI|FILE_SHARE_READ|FILE_SHARE_WRITE,',');
   if(handle==INVALID_HANDLE)
      return(false);
   string values[];
   ArrayResize(values,2*MGX_COMMAND_COLUMNS);
   int count=0;
   while(!FileIsEnding(handle) && count<2*MGX_COMMAND_COLUMNS)
     {
      values[count]=FileReadString(handle);
      count++;
     }
   bool trailingData=!FileIsEnding(handle);
   FileClose(handle);
   if(count!=2*MGX_COMMAND_COLUMNS || trailingData)
      return(false);
   for(int i=0;i<MGX_COMMAND_COLUMNS;i++)
     {
      if(values[i]!=MGXCommandColumn(i))
         return(false);
     }
   ArrayResize(fields,MGX_COMMAND_COLUMNS);
   for(int i=0;i<MGX_COMMAND_COLUMNS;i++)
      fields[i]=values[MGX_COMMAND_COLUMNS+i];
   return(true);
  }
//+------------------------------------------------------------------+
//| MGX_VETO_CHECK: re-run every local EA veto on an inbound proposal |
//| and return WOULD_ACCEPT or WOULD_VETO with '+'-joined reasons.    |
//| Pure decision/logging helper: never submits, modifies or closes.  |
//+------------------------------------------------------------------+
string MGX_VETO_CHECK(const string &fields[],string &reasons)
  {
   reasons="";
   if(ArraySize(fields)!=MGX_COMMAND_COLUMNS)
     {
      MGXAppendReason(reasons,"contract_invalid");
      return("WOULD_VETO");
     }
   string payload=fields[0];
   for(int i=1;i<MGX_COMMAND_COLUMNS-1;i++)
      payload+="|"+fields[i];
   if(fields[0]!=MGX_CONTRACT_VERSION || fields[1]!="MGX_EA_COMMAND" ||
      fields[12]!="NO_TRADE" || fields[13]!="false" ||
      RiskStateChecksum(payload)!=fields[14])
     {
      MGXAppendReason(reasons,"contract_invalid");
      return("WOULD_VETO");
     }
   long seq=StringToInteger(fields[2]);
   if(seq<=mgxLastCommandSeq)
      MGXAppendReason(reasons,"seq_replay_or_stale");
   datetime expires=MGXParseUtcSeconds(fields[4]);
   if(expires<=0 || expires<=TimeGMT())
      MGXAppendReason(reasons,"command_expired");
   if(fields[6]!=_Symbol)
      MGXAppendReason(reasons,"symbol_mismatch");
   if(fields[5]!=MGXProfileId(InpAccountProfile))
      MGXAppendReason(reasons,"profile_mismatch");
   bool eligible=false;
   double maxRiskPct=0.0,dailyLossPct=0.0,maxDdPct=0.0;
   int maxPositions=0;
   bool limitsKnown=MGX_ProfileLimits(InpAccountProfile,eligible,maxRiskPct,dailyLossPct,maxDdPct,maxPositions);
   if(fields[5]!="DEMO" || !limitsKnown || !eligible || !accountProfileAllowsValidation)
      MGXAppendReason(reasons,"profile_blocked");
   if(fields[9]=="BLOCK")
      MGXAppendReason(reasons,"regime_block");
   bool isBuy=(fields[7]=="BUY");
   if(fields[7]=="NONE")
      MGXAppendReason(reasons,"no_entry_side");
   else if((fields[7]=="BUY" && !InpAllowLong) || (fields[7]=="SELL" && !InpAllowShort))
      MGXAppendReason(reasons,"side_disabled");
   double proposedRisk=StringToDouble(fields[8]);
   double localCap=MGX_EffectiveRiskPercent();
   if(!MathIsValidNumber(proposedRisk) || proposedRisk<=0.0)
      MGXAppendReason(reasons,"proposed_risk_invalid");
   else if(proposedRisk>localCap)
      MGXAppendReason(reasons,"proposed_risk_above_local_cap");
   if(!stateHealthy || !dailyStateHealthy)
      MGXAppendReason(reasons,"state_unhealthy");
   if(dailyLock)
      MGXAppendReason(reasons,"daily_lock");
   if(equityDrawdownLock)
      MGXAppendReason(reasons,"equity_drawdown_lock");
   if(!SpreadAllowed())
      MGXAppendReason(reasons,"spread");
   if(CountOwnPositions()>=InpMaxPositionsPerSymbol)
      MGXAppendReason(reasons,"max_positions_per_symbol");
   int totalCap=InpMaxTotalPositions;
   if(maxPositions>0 && maxPositions<totalCap)
      totalCap=maxPositions;
   if(CountAccountPositions()>=totalCap)
      MGXAppendReason(reasons,"max_total_positions");
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   double additionalRisk=(MathIsValidNumber(proposedRisk) && proposedRisk>0.0 &&
                          MathIsValidNumber(equity) && equity>0.0) ? equity*proposedRisk/100.0 : 0.0;
   if(!AggregateOpenRiskAllowed(additionalRisk))
      MGXAppendReason(reasons,"aggregate_open_risk");
   // Free margin is probed at the broker minimum volume: command v1 carries
   // no stop distance, so final sizing is not part of this shadow check.
   MqlTick tick;
   double minVol=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   bool haveTick=SymbolInfoTick(_Symbol,tick);
   if(!haveTick ||
      !FreeMarginAllowed(isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL,minVol,isBuy ? tick.ask : tick.bid))
      MGXAppendReason(reasons,"free_margin");
   return(StringLen(reasons)==0 ? "WOULD_ACCEPT" : "WOULD_VETO");
  }
//+------------------------------------------------------------------+
//| MGX_ExitProposalCheck: pure validation of a tighten-only stop     |
//| move and/or partial close against broker stops/freeze levels and  |
//| volume step. Returns WOULD_ACCEPT / WOULD_VETO; never trades.     |
//+------------------------------------------------------------------+
string MGX_ExitProposalCheck(const bool isBuy,const double currentSl,const double proposedSl,
                             const double bid,const double ask,const double point,
                             const int stopsLevelPoints,const int freezeLevelPoints,
                             const double positionVolume,const double closeFraction,
                             const double volumeStep,const double volumeMin,
                             const double initialRiskBaseline,string &reasons)
  {
   reasons="";
   if(!MathIsValidNumber(currentSl) || !MathIsValidNumber(proposedSl) ||
      !MathIsValidNumber(bid) || !MathIsValidNumber(ask) || !MathIsValidNumber(point) ||
      !MathIsValidNumber(positionVolume) || !MathIsValidNumber(closeFraction) ||
      !MathIsValidNumber(volumeStep) || !MathIsValidNumber(volumeMin) ||
      !MathIsValidNumber(initialRiskBaseline) ||
      bid<=0.0 || ask<=0.0 || ask<bid || point<=0.0 || positionVolume<=0.0 ||
      volumeStep<=0.0 || volumeMin<=0.0 || currentSl<0.0 || proposedSl<0.0 ||
      closeFraction<0.0 || stopsLevelPoints<0 || freezeLevelPoints<0)
     {
      MGXAppendReason(reasons,"invalid_input");
      return("WOULD_VETO");
     }
   if(!(initialRiskBaseline>0.0))
      MGXAppendReason(reasons,"risk_baseline_missing");
   if(proposedSl<=0.0 && closeFraction<=0.0)
      MGXAppendReason(reasons,"empty_proposal");
   double freeze=freezeLevelPoints*point;
   if(currentSl>0.0 && freeze>0.0)
     {
      double distance=isBuy ? bid-currentSl : currentSl-ask;
      if(distance<=freeze)
         MGXAppendReason(reasons,"freeze_level");
     }
   if(proposedSl>0.0)
     {
      if(currentSl>0.0 && ((isBuy && proposedSl<=currentSl) || (!isBuy && proposedSl>=currentSl)))
         MGXAppendReason(reasons,"sl_not_tighter");
      if((isBuy && proposedSl>=bid) || (!isBuy && proposedSl<=ask))
         MGXAppendReason(reasons,"sl_wrong_side");
      else
        {
         double gap=isBuy ? bid-proposedSl : proposedSl-ask;
         if(gap<stopsLevelPoints*point)
            MGXAppendReason(reasons,"stops_level");
        }
     }
   if(closeFraction>0.0)
     {
      if(closeFraction>=1.0)
         MGXAppendReason(reasons,"close_fraction_invalid");
      else
        {
         double closeVolume=MathFloor(positionVolume*closeFraction/volumeStep+1e-8)*volumeStep;
         if(closeVolume<volumeMin-1e-12)
            MGXAppendReason(reasons,"partial_volume_below_min");
         double remaining=positionVolume-closeVolume;
         if(remaining>1e-12 && remaining<volumeMin-1e-12)
            MGXAppendReason(reasons,"remaining_volume_below_min");
        }
     }
   return(StringLen(reasons)==0 ? "WOULD_ACCEPT" : "WOULD_VETO");
  }
//+------------------------------------------------------------------+
//| Resolve an exit proposal against an EA-owned position (read-only) |
//+------------------------------------------------------------------+
string MGX_CheckCommandExitProposal(const string proposal,string &reasons)
  {
   reasons="";
   string parts[];
   if(StringSplit(proposal,';',parts)!=4 ||
      StringFind(parts[0],"ticket=")!=0 || StringFind(parts[1],"new_sl=")!=0 ||
      StringFind(parts[2],"close_fraction=")!=0 || StringFind(parts[3],"reasons=")!=0)
     {
      MGXAppendReason(reasons,"exit_proposal_invalid");
      return("WOULD_VETO");
     }
   ulong ticket=(ulong)StringToInteger(StringSubstr(parts[0],7));
   double proposedSl=StringToDouble(StringSubstr(parts[1],7));
   double closeFraction=StringToDouble(StringSubstr(parts[2],15));
   if(ticket==0 || !PositionSelectByTicket(ticket) ||
      PositionGetString(POSITION_SYMBOL)!=_Symbol ||
      (ulong)PositionGetInteger(POSITION_MAGIC)!=InpMagicNumber)
     {
      MGXAppendReason(reasons,"position_not_owned");
      return("WOULD_VETO");
     }
   bool isBuy=((ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE)==POSITION_TYPE_BUY);
   double currentSl=PositionGetDouble(POSITION_SL);
   double volume=PositionGetDouble(POSITION_VOLUME);
   ulong identifier=(ulong)PositionGetInteger(POSITION_IDENTIFIER);
   string riskKey=PositionRiskKey(identifier);
   double baseline=GlobalVariableCheck(riskKey) ? GlobalVariableGet(riskKey) : -1.0;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick))
     {
      MGXAppendReason(reasons,"quote_unavailable");
      return("WOULD_VETO");
     }
   return(MGX_ExitProposalCheck(isBuy,currentSl,proposedSl,tick.bid,tick.ask,_Point,
                                (int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL),
                                (int)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_FREEZE_LEVEL),
                                volume,closeFraction,
                                SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP),
                                SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN),
                                baseline,reasons));
  }
//+------------------------------------------------------------------+
//| Shadow processing of the inbound command file (audit-only).       |
//+------------------------------------------------------------------+
void MGX_ProcessCommandShadow()
  {
   string fields[];
   if(!MGX_ReadCommandRecord(fields))
     {
      if(FileIsExist(MGXCommandFileName()) && !mgxCommandInvalidReported)
        {
         AuditEvent("MGX_COMMAND_FILE_INVALID","Inbound command file has an invalid shape or header; ignored");
         mgxCommandInvalidReported=true;
        }
      return;
     }
   mgxCommandInvalidReported=false;
   long seq=StringToInteger(fields[2]);
   if(seq<=mgxLastCommandSeq)
      return; // Already audited; never re-log or replay an old proposal.
   string reasons="";
   string verdict=MGX_VETO_CHECK(fields,reasons);
   if(seq>mgxLastCommandSeq)
      mgxLastCommandSeq=seq;
   AuditEvent("MGX_COMMAND_"+verdict,
              StringFormat("seq=%I64d profile=%s side=%s risk=%s regime=%s reasons=%s execution=LOCKED",
                           seq,fields[5],fields[7],fields[8],fields[9],reasons));
   if(fields[11]!="NONE")
     {
      string exitReasons="";
      string exitVerdict=MGX_CheckCommandExitProposal(fields[11],exitReasons);
      AuditEvent("MGX_EXIT_PROPOSAL_"+exitVerdict,
                 StringFormat("seq=%I64d proposal=%s reasons=%s execution=LOCKED",
                              seq,fields[11],exitReasons));
     }
  }
//+------------------------------------------------------------------+
//| Device identity (non-secret, NOT a hardware ID).                  |
//| MQL5 exposes no hardware-ID API, so this is the first 12 hex of   |
//| SHA-256(TERMINAL_DATA_PATH|TERMINAL_COMMONDATA_PATH|COMPANY): it  |
//| identifies this MT5 installation. InpExpectedDeviceId can only    |
//| make the EA stricter: a mismatch keeps new entries fail-closed.   |
//+------------------------------------------------------------------+
string mgxDeviceId="";
bool   mgxDeviceIdMismatch=false;
//+------------------------------------------------------------------+
string MGXComputeDeviceId()
  {
   string seed=TerminalInfoString(TERMINAL_DATA_PATH)+"|"+
               TerminalInfoString(TERMINAL_COMMONDATA_PATH)+"|"+
               TerminalInfoString(TERMINAL_COMPANY);
   uchar source[];
   uchar key[];
   uchar digest[];
   int length=StringToCharArray(seed,source,0,WHOLE_ARRAY,CP_UTF8);
   if(length>0 && source[length-1]==0)
      ArrayResize(source,length-1);
   if(ArraySize(source)==0 || CryptEncode(CRYPT_HASH_SHA256,source,key,digest)<=0)
      return("");
   string hex="";
   for(int i=0;i<6 && i<ArraySize(digest);i++)
      hex+=StringFormat("%02x",(int)digest[i]);
   return(hex);
  }
//+------------------------------------------------------------------+
string MGXDeviceIdStatus()
  {
   if(StringLen(InpExpectedDeviceId)==0)
      return("NOT SET");
   return(mgxDeviceIdMismatch ? "MISMATCH" : "MATCH");
  }
//+------------------------------------------------------------------+
void MGXDeviceIdInit()
  {
   mgxDeviceId=MGXComputeDeviceId();
   string expected=InpExpectedDeviceId;
   StringTrimLeft(expected);
   StringTrimRight(expected);
   StringToLower(expected);
   mgxDeviceIdMismatch=(StringLen(expected)>0 && (mgxDeviceId=="" || expected!=mgxDeviceId));
   AuditEvent("DEVICE_ID",StringFormat("login=%I64d server=%s device_id=%s expected=%s status=%s (terminal-installation hash, not a hardware id)",
              (long)AccountInfoInteger(ACCOUNT_LOGIN),AccountInfoString(ACCOUNT_SERVER),
              mgxDeviceId=="" ? "N/A" : mgxDeviceId,
              StringLen(expected)>0 ? expected : "NOT_SET",MGXDeviceIdStatus()));
   if(mgxDeviceIdMismatch)
     {
      runtimeEnabled=false;
      AuditEvent("DEVICE_ID_MISMATCH",StringFormat("expected=%s actual=%s; new entries stay blocked",
                 expected,mgxDeviceId=="" ? "N/A" : mgxDeviceId));
     }
  }
//+------------------------------------------------------------------+
//| Sarmayegozar Bartar (SGB) prop rules, official source:           |
//| sarmayegozarebartar.com pages select-the-rules, rulesca, rulescb, |
//| faq (no network use here), read 2026-12-13. Mirrored by           |
//| mgx/prop_firm_sgb_rules.py. Everything here is stricter-only: it  |
//| can block entries, pause (PAUSED=1) and audit, never unlock. It   |
//| never touches accountProfileAllowsValidation, so PROP profiles    |
//| stay blocked. SGB forbids automated-trading EAs, so with any SGB  |
//| rule set this EA is a risk monitor and never originates entries.  |
//+------------------------------------------------------------------+
#define MGX_SGB_DAILY_HARD_PCT    5.0
#define MGX_SGB_TOTAL_HARD_PCT    12.0
#define MGX_SGB_RISK_HARD_PCT     3.0
#define MGX_SGB_RISK_HARD_LARGE   2.0
#define MGX_SGB_RISK_HARD_PENALTY 1.0

bool     mgxSgbActive=false;
bool     mgxSgbIsCrypto=false;
int      mgxSgbDayKey=0;
double   mgxSgbDayStartBalance=0.0;
bool     mgxSgbDailyLatched=false;
bool     mgxSgbDailyHardAudited=false;
bool     mgxSgbTotalLatched=false;
bool     mgxSgbTotalHardAudited=false;
bool     mgxSgbTargetLatched=false;
bool     mgxSgbOpenRiskHit=false;
bool     mgxSgbDeadlineExpired=false;
bool     mgxSgbCryptoBlocked=false;
int      mgxSgbWeekendWarnDay=0;
bool     mgxSgbAutomationAudited=false;
//+------------------------------------------------------------------+
bool MGXSgbSizeValid(const double size)
  {
   double sizes[8]={1000.0,2500.0,5000.0,10000.0,25000.0,50000.0,100000.0,200000.0};
   if(!MathIsValidNumber(size))
      return(false);
   for(int i=0;i<8;i++)
      if(MathAbs(size-sizes[i])<0.5)
         return(true);
   return(false);
  }
//+------------------------------------------------------------------+
bool MGXSgbInitialKnown()
  {
   return(MGXSgbSizeValid(InpPropInitialBalance));
  }
//+------------------------------------------------------------------+
double MGXSgbHardOpenRiskPct()
  {
   if(!MGXSgbInitialKnown())
      return(MGX_SGB_RISK_HARD_LARGE);
   double hard=InpPropInitialBalance>=100000.0 ? MGX_SGB_RISK_HARD_LARGE : MGX_SGB_RISK_HARD_PCT;
   if(InpSgbAbusePenaltyActive && InpPropInitialBalance>=50000.0)
      hard=MathMin(hard,MGX_SGB_RISK_HARD_PENALTY);
   return(hard);
  }
//+------------------------------------------------------------------+
double MGXSgbOpenRiskCapPct()
  {
   double cap=InpSgbOpenRiskCapLargePercent;
   if(MGXSgbInitialKnown() && InpPropInitialBalance<100000.0)
      cap=InpSgbOpenRiskCapPercent;
   if(InpSgbAbusePenaltyActive && MGXSgbInitialKnown() && InpPropInitialBalance>=50000.0)
      cap=MathMin(cap,InpSgbOpenRiskCapPenaltyPercent);
   return(MathMin(cap,MGXSgbHardOpenRiskPct()));
  }
//+------------------------------------------------------------------+
double MGXSgbTargetPct()
  {
   if(InpSgbPhase==MGX_SGB_FUNDED)
      return(0.0);
   if(InpPropRuleSet==MGX_PROP_SGB_PLAN_A)
      return(InpSgbPhase==MGX_SGB_PHASE_1 ? 8.0 : 4.0);
   if(InpPropRuleSet==MGX_PROP_SGB_PLAN_B)
      return(InpSgbPhase==MGX_SGB_PHASE_1 ? 10.0 : 5.0);
   return(0.0);
  }
//+------------------------------------------------------------------+
int MGXSgbDeadlineDays()
  {
   if(InpPropRuleSet!=MGX_PROP_SGB_PLAN_A)
      return(0);
   if(InpSgbPhase==MGX_SGB_PHASE_1)
      return(30);
   if(InpSgbPhase==MGX_SGB_PHASE_2)
      return(60);
   return(0);
  }
//+------------------------------------------------------------------+
string MGXSgbPlanText()
  {
   string plan=InpPropRuleSet==MGX_PROP_SGB_PLAN_A ? "PLAN A" : "PLAN B";
   string phase=InpSgbPhase==MGX_SGB_PHASE_1 ? "PHASE 1" :
                (InpSgbPhase==MGX_SGB_PHASE_2 ? "PHASE 2" : "SGB ACCOUNT");
   return(plan+" / "+phase);
  }
//+------------------------------------------------------------------+
datetime MGXSgbServerNow()
  {
   datetime now=TimeTradeServer();
   if(now<=0)
      now=TimeCurrent();
   return(now);
  }
//+------------------------------------------------------------------+
bool MGXSgbFxWeekendClosed(const datetime now)
  {
   if(now<=0)
      return(true);
   MqlDateTime dt;
   TimeToStruct(now,dt);
   if(dt.day_of_week==6)
      return(true);
   if(dt.day_of_week==5 && dt.hour>=InpSgbFxCloseHourFriday)
      return(true);
   if(dt.day_of_week==0 && dt.hour<InpSgbFxOpenHourSunday)
      return(true);
   return(false);
  }
//+------------------------------------------------------------------+
bool MGXSgbSymbolIsCrypto()
  {
   string path=SymbolInfoString(_Symbol,SYMBOL_PATH);
   StringToUpper(path);
   if(StringFind(path,"CRYPTO")>=0)
      return(true);
   string symbol=_Symbol;
   StringToUpper(symbol);
   string hints[];
   int count=StringSplit(InpSgbCryptoSymbolHints,',',hints);
   for(int i=0;i<count;i++)
     {
      string hint=hints[i];
      StringTrimLeft(hint);
      StringTrimRight(hint);
      StringToUpper(hint);
      if(StringLen(hint)>0 && StringFind(symbol,hint)==0)
         return(true);
     }
   return(false);
  }
//+------------------------------------------------------------------+
// Balance at broker-server 00:00 = current balance minus every deal result
// (profit, swap, commission, fee, balance operations) booked since 00:00.
bool MGXSgbDayStartBalance(const datetime now,double &dayStartBalance)
  {
   dayStartBalance=0.0;
   datetime midnight=(datetime)((long)now-((long)now%86400));
   if(!HistorySelect(midnight,now+60))
      return(false);
   double sinceMidnight=0.0;
   int total=HistoryDealsTotal();
   for(int i=0;i<total;i++)
     {
      ulong ticket=HistoryDealGetTicket(i);
      if(ticket==0)
         return(false);
      if((datetime)HistoryDealGetInteger(ticket,DEAL_TIME)<midnight)
         continue;
      sinceMidnight+=HistoryDealGetDouble(ticket,DEAL_PROFIT)+
                     HistoryDealGetDouble(ticket,DEAL_SWAP)+
                     HistoryDealGetDouble(ticket,DEAL_COMMISSION)+
                     HistoryDealGetDouble(ticket,DEAL_FEE);
     }
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   dayStartBalance=balance-sinceMidnight;
   return(MathIsValidNumber(dayStartBalance) && dayStartBalance>0.0);
  }
//+------------------------------------------------------------------+
// Safe direction only: same effect as the PAUSE button.
void MGXSgbRaisePause(const string eventName,const string details)
  {
   runtimeEnabled=false;
   if(pauseKey!="" && GlobalVariableCheck(pauseKey))
      GlobalVariableSet(pauseKey,1.0);
   AuditEvent(eventName,details+"; new entries paused (PAUSED=1)");
  }
//+------------------------------------------------------------------+
void MGXSgbInit()
  {
   mgxSgbActive=(InpPropRuleSet!=MGX_PROP_NONE);
   if(!mgxSgbActive)
      return;
   mgxSgbIsCrypto=MGXSgbSymbolIsCrypto();
   AuditEvent("SGB_RULESET_ACTIVE",
              StringFormat("%s initial=%s daily_stop=%.2f%% total_stop=%.2f%% open_risk_cap=%.2f%% (hard %.1f%%) crypto_symbol=%s; monitor only: SGB forbids automated-trading EAs; profile gating unchanged",
                           MGXSgbPlanText(),MGXSgbInitialKnown() ? DoubleToString(InpPropInitialBalance,0) : "N/A",
                           InpSgbDailyStopPercent,InpSgbTotalStopPercent,MGXSgbOpenRiskCapPct(),
                           MGXSgbHardOpenRiskPct(),mgxSgbIsCrypto ? "true" : "false"));
   if(!MGXSgbInitialKnown())
      AuditEvent("SGB_INITIAL_BALANCE_UNKNOWN","InpPropInitialBalance not set to an SGB account size; total floor and target are N/A; entries blocked");
   MGXSgbEvaluate();
  }
//+------------------------------------------------------------------+
void MGXSgbEvaluate()
  {
   if(!mgxSgbActive)
      return;
   datetime now=MGXSgbServerNow();
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(balance) || !MathIsValidNumber(equity) || balance<=0.0 || now<=0)
      return;
   double lowest=MathMin(balance,equity);

   int dayKey=(int)((long)now/86400);
   if(dayKey!=mgxSgbDayKey || mgxSgbDayStartBalance<=0.0)
     {
      double startBalance=0.0;
      if(MGXSgbDayStartBalance(now,startBalance))
        {
         if(dayKey!=mgxSgbDayKey)
           {
            mgxSgbDailyLatched=false;
            mgxSgbDailyHardAudited=false;
           }
         mgxSgbDayKey=dayKey;
         mgxSgbDayStartBalance=startBalance;
        }
      else
         mgxSgbDayStartBalance=0.0;
     }

   if(mgxSgbDayStartBalance>0.0)
     {
      double dailyBuffer=mgxSgbDayStartBalance*(1.0-InpSgbDailyStopPercent/100.0);
      double dailyHard=mgxSgbDayStartBalance*(1.0-MGX_SGB_DAILY_HARD_PCT/100.0);
      if(lowest<=dailyBuffer && !mgxSgbDailyLatched)
        {
         mgxSgbDailyLatched=true;
         MGXSgbRaisePause("SGB_DAILY_BUFFER_HIT",StringFormat("day_start_balance=%.2f buffer_floor=%.2f (%.2f%%) lowest=%.2f",
                          mgxSgbDayStartBalance,dailyBuffer,InpSgbDailyStopPercent,lowest));
        }
      if(lowest<=dailyHard && !mgxSgbDailyHardAudited)
        {
         mgxSgbDailyHardAudited=true;
         AuditEvent("SGB_DAILY_HARD_LIMIT_TOUCHED",StringFormat("hard_floor=%.2f lowest=%.2f; SGB treats a touch as a violation",dailyHard,lowest));
        }
     }

   if(MGXSgbInitialKnown())
     {
      double totalBuffer=InpPropInitialBalance*(1.0-InpSgbTotalStopPercent/100.0);
      double totalHard=InpPropInitialBalance*(1.0-MGX_SGB_TOTAL_HARD_PCT/100.0);
      if(lowest<=totalBuffer && !mgxSgbTotalLatched)
        {
         mgxSgbTotalLatched=true;
         MGXSgbRaisePause("SGB_TOTAL_BUFFER_HIT",StringFormat("initial=%.2f buffer_floor=%.2f (%.2f%%) lowest=%.2f",
                          InpPropInitialBalance,totalBuffer,InpSgbTotalStopPercent,lowest));
        }
      if(lowest<=totalHard && !mgxSgbTotalHardAudited)
        {
         mgxSgbTotalHardAudited=true;
         AuditEvent("SGB_TOTAL_HARD_LIMIT_TOUCHED",StringFormat("hard_floor=%.2f lowest=%.2f; SGB treats a touch as a violation",totalHard,lowest));
        }
      double targetPct=MGXSgbTargetPct();
      if(targetPct>0.0 && !mgxSgbTargetLatched &&
         MathMax(balance,equity)-InpPropInitialBalance>=InpPropInitialBalance*targetPct/100.0)
        {
         mgxSgbTargetLatched=true;
         MGXSgbRaisePause("SGB_TARGET_REACHED_LOCK",StringFormat("target=%.1f%% reached; SGB requires no new trades on this phase account until the next account is issued",targetPct));
        }
     }

   double openRiskPct=(balance-equity)/balance*100.0;
   bool riskHit=(openRiskPct>=MGXSgbOpenRiskCapPct());
   if(riskHit && !mgxSgbOpenRiskHit)
      AuditEvent("SGB_OPEN_RISK_CAP_HIT",StringFormat("equity_drop_vs_balance=%.2f%% cap=%.2f%% hard=%.1f%%; new entries blocked; execution locked so reduce exposure manually",
                 openRiskPct,MGXSgbOpenRiskCapPct(),MGXSgbHardOpenRiskPct()));
   mgxSgbOpenRiskHit=riskHit;

   int deadline=MGXSgbDeadlineDays();
   if(deadline>0 && InpSgbPhaseFirstTradeTime>0)
     {
      bool expired=((double)(now-InpSgbPhaseFirstTradeTime)/86400.0>(double)deadline);
      if(expired && !mgxSgbDeadlineExpired)
         AuditEvent("SGB_PHASE_DEADLINE_EXPIRED",StringFormat("plan A phase deadline %d calendar days passed since %s",
                    deadline,TimeToString(InpSgbPhaseFirstTradeTime,TIME_DATE|TIME_MINUTES)));
      mgxSgbDeadlineExpired=expired;
     }

   bool cryptoBlocked=(mgxSgbIsCrypto && MGXSgbFxWeekendClosed(now));
   if(cryptoBlocked && !mgxSgbCryptoBlocked)
      AuditEvent("SGB_CRYPTO_WEEKEND_BLOCK","Global market closed: SGB forbids activating any crypto order (pending, TP, SL, buy, sell) at the weekend");
   mgxSgbCryptoBlocked=cryptoBlocked;

   if(InpSgbFridayWeekendWarning)
     {
      MqlDateTime dt;
      TimeToStruct(now,dt);
      if(dt.day_of_week==5 && dt.hour>=InpSgbFridayWarnHour && dayKey!=mgxSgbWeekendWarnDay &&
         CountAccountPositions()>0)
        {
         mgxSgbWeekendWarnDay=dayKey;
         AuditEvent("SGB_WEEKEND_HOLD_WARNING","Open positions before the weekend; Monday gaps can jump stops. Execution is locked: reduce or flatten manually if desired");
        }
     }

   if(!mgxSgbAutomationAudited)
     {
      mgxSgbAutomationAudited=true;
      AuditEvent("SGB_AUTOMATED_ENTRY_PROHIBITED","SGB rules forbid automated-trading EAs; this EA never originates entries under an SGB rule set");
     }
  }
//+------------------------------------------------------------------+
// True whenever an SGB rule set is selected: SGB forbids automated-trading
// EAs, so entries are always blocked; the other flags explain why else.
bool MGXSgbBlocksEntries()
  {
   if(!mgxSgbActive)
      return(false);
   return(true);
  }
//+------------------------------------------------------------------+
string MGXSgbBlockReason()
  {
   string reason="";
   if(!mgxSgbActive)
      return(reason);
   MGXAppendReason(reason,"SGB_AUTOMATED_TRADING_NOT_PERMITTED");
   if(!MGXSgbInitialKnown())
      MGXAppendReason(reason,"INITIAL_BALANCE_UNKNOWN");
   if(mgxSgbDayStartBalance<=0.0)
      MGXAppendReason(reason,"DAY_START_BALANCE_UNKNOWN");
   if(mgxSgbDailyLatched)
      MGXAppendReason(reason,"DAILY_BUFFER");
   if(mgxSgbTotalLatched)
      MGXAppendReason(reason,"TOTAL_BUFFER");
   if(mgxSgbTargetLatched)
      MGXAppendReason(reason,"TARGET_REACHED");
   if(mgxSgbOpenRiskHit)
      MGXAppendReason(reason,"OPEN_RISK_CAP");
   if(mgxSgbDeadlineExpired)
      MGXAppendReason(reason,"DEADLINE_EXPIRED");
   if(mgxSgbCryptoBlocked)
      MGXAppendReason(reason,"CRYPTO_WEEKEND");
   return(reason);
  }
//+------------------------------------------------------------------+
//+------------------------------------------------------------------+
//| MGX on-chart dashboard: display plus guarded controls ONLY.      |
//| Compiled into this single EA (no extra .ex5). It owns every      |
//| chart object whose name starts with MGX_DB_. Order-changing      |
//| buttons are greyed "LOCKED" and their handler refuses and audits |
//| (DASHBOARD_ACTION_REFUSED_LOCKED). Close buttons are live only on |
//| a DEMO account+profile and call MGX_DEMO_CLOSE (close-by-ticket, |
//| two-step confirm). Nothing in this section can open or modify a   |
//| position or order directly, and nothing here can                  |
//| clear the shared PAUSED flag. The only state change it can make  |
//| is the safe direction: PAUSE (runtimeEnabled=false, PAUSED=1).   |
//| Fully off in a non-visual Strategy Tester and in optimization.   |
//+------------------------------------------------------------------+
#define MGX_DB_PREFIX      "MGX_DB_"
#define MGX_DB_CANVAS      "MGX_DB_CANVAS"
#define MGX_DB_UI_PREFIX   "MGX_DBUI_"
#define MGX_DB_REFRESH_MS  500
#define MGX_DB_PERF_MS     30000
#define MGX_DB_MARGIN      12
#define MGX_DB_TOP_MARGIN  36

bool   mgxDbActive=false;
bool   mgxDbRefreshedOnce=false;
int    mgxDbOriginX=MGX_DB_MARGIN;
int    mgxDbOriginY=MGX_DB_TOP_MARGIN;
uint   mgxDbLastRefreshMs=0;
uint   mgxDbPerfLastMs=0;
bool   mgxDbPerfDone=false;
bool   mgxDbDragging=false;
bool   mgxDbMousePrevLeft=false;
int    mgxDbDragDX=0;
int    mgxDbDragDY=0;
bool   mgxDbScrollPrev=true;
bool   mgxDbMouseMovePrev=false;
//+------------------------------------------------------------------+
bool MGXDashboardAllowed()
  {
   if(!InpShowDashboard)
      return(false);
   if(MQLInfoInteger(MQL_OPTIMIZATION)!=0)
      return(false);
   if(MQLInfoInteger(MQL_TESTER)!=0 && MQLInfoInteger(MQL_VISUAL_MODE)==0)
      return(false);
   return(true);
  }
//+------------------------------------------------------------------+
// UI-only terminal globals (panel position, language, tab, minimised).
// Their names never overlap the risk-state namespace (gvPrefix MGX_EA_).
string MGXDbUiKey(const string suffix)
  {
   return(MGX_DB_UI_PREFIX+(string)InpMagicNumber+"_"+_Symbol+"_UI_"+suffix);
  }
//+------------------------------------------------------------------+
void MGXDbSaveUi()
  {
   GlobalVariableSet(MGXDbUiKey("X"),(double)mgxDbOriginX);
   GlobalVariableSet(MGXDbUiKey("Y"),(double)mgxDbOriginY);
   GlobalVariableSet(MGXDbUiKey("LANG"),(double)mgxDbLang);
   GlobalVariableSet(MGXDbUiKey("LANGIN"),(double)InpDashboardLanguage);
   GlobalVariableSet(MGXDbUiKey("TAB"),(double)mgxDbTab);
   GlobalVariableSet(MGXDbUiKey("MIN"),mgxDbMinimized ? 1.0 : 0.0);
  }
//+------------------------------------------------------------------+
bool MGXDbLoadUi()
  {
   if(GlobalVariableCheck(MGXDbUiKey("LANG")) && GlobalVariableCheck(MGXDbUiKey("LANGIN")) &&
      (int)GlobalVariableGet(MGXDbUiKey("LANGIN"))==(int)InpDashboardLanguage)
      mgxDbLang=(int)GlobalVariableGet(MGXDbUiKey("LANG"))==1 ? 1 : 0;
   if(GlobalVariableCheck(MGXDbUiKey("TAB")))
     {
      int tab=(int)GlobalVariableGet(MGXDbUiKey("TAB"));
      if(tab>=0 && tab<MGX_DB_TABS)
         mgxDbTab=tab;
     }
   if(GlobalVariableCheck(MGXDbUiKey("MIN")))
      mgxDbMinimized=GlobalVariableGet(MGXDbUiKey("MIN"))>0.5;
   if(!GlobalVariableCheck(MGXDbUiKey("X")) || !GlobalVariableCheck(MGXDbUiKey("Y")))
      return(false);
   mgxDbOriginX=(int)GlobalVariableGet(MGXDbUiKey("X"));
   mgxDbOriginY=(int)GlobalVariableGet(MGXDbUiKey("Y"));
   return(true);
  }
//+------------------------------------------------------------------+
void MGXDbClampOrigin()
  {
   int chartW=(int)ChartGetInteger(0,CHART_WIDTH_IN_PIXELS);
   int chartH=(int)ChartGetInteger(0,CHART_HEIGHT_IN_PIXELS);
   if(chartW>0 && mgxDbOriginX>chartW-60)
      mgxDbOriginX=chartW-60;
   if(chartH>0 && mgxDbOriginY>chartH-40)
      mgxDbOriginY=chartH-40;
   if(mgxDbOriginX<0)
      mgxDbOriginX=0;
   if(mgxDbOriginY<0)
      mgxDbOriginY=0;
  }
//+------------------------------------------------------------------+
void MGXDbMoveObject()
  {
   ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_XDISTANCE,mgxDbOriginX);
   ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_YDISTANCE,mgxDbOriginY);
  }
//+------------------------------------------------------------------+
// One bitmap label (CCanvas) holds the whole panel; it is (re)sized here
// only on init and on minimise/expand, never per tick.
void MGXDashboardBuild()
  {
   mgxDbH=mgxDbMinimized ? MGXDbMiniHeight() : MGXDbFullHeight();
   mgxDbScale=MGXDbComputeScale();
   mgxDbPxW=MGXDbS(MGX_DB_W);
   mgxDbPxH=MGXDbS(mgxDbH);
   mgxDbRefreshedOnce=false;
   MGXDbClampOrigin();
   if(ObjectFind(0,MGX_DB_CANVAS)<0)
     {
      if(!mgxDbCanvas.CreateBitmapLabel(0,0,MGX_DB_CANVAS,mgxDbOriginX,mgxDbOriginY,mgxDbPxW,mgxDbPxH,
                                         COLOR_FORMAT_ARGB_NORMALIZE))
        {
         Print("MGX: dashboard canvas could not be created; dashboard disabled.");
         mgxDbActive=false;
         return;
        }
      ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_SELECTABLE,false);
      ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_HIDDEN,true);
      ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_BACK,false);
      ObjectSetInteger(0,MGX_DB_CANVAS,OBJPROP_ZORDER,10);
     }
   else
      mgxDbCanvas.Resize(mgxDbPxW,mgxDbPxH);
   MGXDbMoveObject();
  }
//+------------------------------------------------------------------+
// Scale: InpDashboardScale>0 is used as is; 0 = auto from the screen DPI
// (96 dpi = 1.0), reduced if needed so the full panel fits the chart height.
double MGXDbComputeScale()
  {
   double s=1.0;
   if(InpDashboardScale>0.0)
      s=InpDashboardScale;
   else
     {
      int dpi=(int)TerminalInfoInteger(TERMINAL_SCREEN_DPI);
      if(dpi>0)
         s=(double)dpi/96.0;
      // Fit the chart height, but never below 0.85 so text stays well above the old size.
      int chartH=(int)ChartGetInteger(0,CHART_HEIGHT_IN_PIXELS);
      if(chartH>200 && s*MGXDbFullHeight()>chartH-16)
         s=MathMax(0.85,(double)(chartH-16)/(double)MGXDbFullHeight());
     }
   return(MathMax(0.75,MathMin(2.5,s)));
  }
//+------------------------------------------------------------------+
// A font is installed when it measures differently from a name that cannot exist.
bool MGXDbFontInstalled(const string name)
  {
   if(name=="")
      return(false);
   string probe="MGX Wg 0123 \xFEE3\xFEAA\xFBFE\xFEAD\xFBFF\xFE8E";
   uint w1=0,h1=0,w2=0,h2=0;
   TextSetFont(name,-200);
   TextGetSize(probe,w1,h1);
   TextSetFont("MGX_No_Such_Font_7f3a9",-200);
   TextGetSize(probe,w2,h2);
   return(w1!=w2 || h1!=h2);
  }
//+------------------------------------------------------------------+
string MGXDbResolveFont(const string wanted,const string second,const string fallback)
  {
   if(MGXDbFontInstalled(wanted))
      return(wanted);
   if(second!="" && MGXDbFontInstalled(second))
     {
      PrintFormat("MGX: dashboard font '%s' is not installed; using '%s'",wanted,second);
      return(second);
     }
   PrintFormat("MGX: dashboard font '%s' is not installed; using '%s'",wanted,fallback);
   return(fallback);
  }
//+------------------------------------------------------------------+
// Body and strong (value/header) fonts. When the dedicated strong face is missing the
// regular family is drawn with FW_BOLD instead.
void MGXDbResolveFonts()
  {
   mgxDbFontFa=MGXDbResolveFont(InpDashboardFontFa,"Vazirmatn","Tahoma");
   mgxDbFaStrongFlag=false;
   if(MGXDbFontInstalled(InpDashboardFontFaBold))
      mgxDbFontFaStrong=InpDashboardFontFaBold;
   else
     {
      mgxDbFontFaStrong=(StringFind(mgxDbFontFa,"Vazirmatn")>=0) ? "Vazirmatn" : "Tahoma";
      mgxDbFaStrongFlag=true;
     }
   mgxDbFontEn=MGXDbResolveFont(InpDashboardFontEn,"Segoe UI","Tahoma");
   mgxDbFontEnStrong=MGXDbFontInstalled("Segoe UI") ? "Segoe UI" : "Tahoma";
   mgxDbEnStrongFlag=true;
  }
//+------------------------------------------------------------------+
string MGXDashboardLockReason()
  {
   string reason="";
   if(!MGX_EXECUTION_BUILD_ENABLED)
      MGXAppendReason(reason,"EXECUTION_BUILD_LOCKED");
   if(!InpStartEnabled)
      MGXAppendReason(reason,"START_DISABLED");
   if(!InpAllowNewEntries)
      MGXAppendReason(reason,"NEW_ENTRIES_DISABLED");
   if(!runtimeEnabled)
      MGXAppendReason(reason,"RUNTIME_DISABLED");
   if(!accountProfileAllowsValidation)
      MGXAppendReason(reason,"PROFILE_BLOCKED");
   if(!stateHealthy || !dailyStateHealthy)
      MGXAppendReason(reason,"RISK_STATE_UNHEALTHY");
   if(dailyLock || equityDrawdownLock)
      MGXAppendReason(reason,"RISK_LOCK_ACTIVE");
   if(pauseKey=="" || !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5)
      MGXAppendReason(reason,"PAUSED");
   if(reason=="")
      reason="DASHBOARD_HAS_NO_ORDER_PATH";
   return(reason);
  }
//+------------------------------------------------------------------+
// True whenever any execution gate is closed (always, in this build).
bool MGXDashboardActionsLocked()
  {
   return(!MGX_EXECUTION_BUILD_ENABLED || !InpStartEnabled || !InpAllowNewEntries ||
          !runtimeEnabled || !accountProfileAllowsValidation ||
          !stateHealthy || !dailyStateHealthy || dailyLock || equityDrawdownLock ||
          pauseKey=="" || !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5);
  }
//+------------------------------------------------------------------+
string MGXDbNum(const double value,const int digits)
  {
   if(!MathIsValidNumber(value))
      return(MGXDbT(MGX_S_NA));
   string raw=DoubleToString(MathAbs(value),digits);
   int dot=StringFind(raw,".");
   string whole=dot>=0 ? StringSubstr(raw,0,dot) : raw;
   string frac=dot>=0 ? StringSubstr(raw,dot) : "";
   string grouped="";
   int len=StringLen(whole);
   for(int i=0;i<len;i++)
     {
      if(i>0 && (len-i)%3==0)
         grouped+=",";
      grouped+=StringSubstr(whole,i,1);
     }
   return((value<0.0 ? "-" : "")+grouped+frac);
  }
//+------------------------------------------------------------------+
string MGXDbMoney(const double value)
  {
   if(!MathIsValidNumber(value))
      return(MGXDbT(MGX_S_NA));
   return(MGXDbNum(value,2)+" "+AccountInfoString(ACCOUNT_CURRENCY));
  }
//+------------------------------------------------------------------+
string MGXDbSigned(const double value)
  {
   if(!MathIsValidNumber(value))
      return(MGXDbT(MGX_S_NA));
   return((value>0.0 ? "+" : "")+MGXDbNum(value,2));
  }
//+------------------------------------------------------------------+
int MGXDbSignLevel(const double value)
  {
   if(!MathIsValidNumber(value) || value==0.0)
      return(3);
   return(value>0.0 ? 0 : 2);
  }
//+------------------------------------------------------------------+
int MGXDbRatioLevel(const double ratio)
  {
   if(ratio>=0.80)
      return(2);
   if(ratio>=0.50)
      return(1);
   return(0);
  }
//+------------------------------------------------------------------+
string MGXDbPercentPair(const double used,const double limit)
  {
   if(!MathIsValidNumber(used) || !MathIsValidNumber(limit) || limit<=0.0)
      return(MGXDbT(MGX_S_NA));
   return(StringFormat("%.2f%% / %.2f%%",used,limit));
  }
//+------------------------------------------------------------------+
string MGXDbHhMm(const datetime value)
  {
   if(value<=0)
      return(MGX_DB_DASH);
   return(TimeToString(value,TIME_MINUTES));
  }
//+------------------------------------------------------------------+
// Day of month of the n-th Sunday (n<0: last Sunday) of a month.
int MGXDbNthSunday(const int year,const int mon,const int n)
  {
   MqlDateTime dt;
   dt.year=year;
   dt.mon=mon;
   dt.day=1;
   dt.hour=12;
   dt.min=0;
   dt.sec=0;
   datetime first=StructToTime(dt);
   MqlDateTime f;
   TimeToStruct(first,f);
   int firstSunday=1+(7-f.day_of_week)%7;
   if(n>0)
      return(firstSunday+7*(n-1));
   int day=firstSunday;
   while(true)
     {
      MqlDateTime probe;
      TimeToStruct(first+(datetime)((day+7-1)*86400),probe);
      if(probe.mon!=mon)
         break;
      day+=7;
     }
   return(day);
  }
//+------------------------------------------------------------------+
// UTC offset in seconds for session i (0 Sydney, 1 Tokyo, 2 London, 3 New York).
int MGXDbSessionOffset(const int i,const datetime utc)
  {
   MqlDateTime u;
   TimeToStruct(utc,u);
   int md=u.mon*100+u.day;
   if(i==1)
      return(9*3600);
   if(i==0)
     {
      bool dst=(md<400+MGXDbNthSunday(u.year,4,1) || md>=1000+MGXDbNthSunday(u.year,10,1));
      return((dst ? 11 : 10)*3600);
     }
   if(i==2)
     {
      bool dst=(md>=300+MGXDbNthSunday(u.year,3,-1) && md<1000+MGXDbNthSunday(u.year,10,-1));
      return(dst ? 3600 : 0);
     }
   bool usDst=(md>=300+MGXDbNthSunday(u.year,3,2) && md<1100+MGXDbNthSunday(u.year,11,1));
   return((usDst ? -4 : -5)*3600);
  }
//+------------------------------------------------------------------+
void MGXDbCollectSessions()
  {
   datetime utc=TimeGMT();
   int openH[4]={7,9,8,8};
   for(int i=0;i<4;i++)
     {
      datetime local=utc+(datetime)MGXDbSessionOffset(i,utc);
      MqlDateTime l;
      TimeToStruct(local,l);
      bool weekday=(l.day_of_week>=1 && l.day_of_week<=5);
      mgxDbSessOpen[i]=(weekday && l.hour>=openH[i] && l.hour<openH[i]+9) ? 1 : 0;
      mgxDbSessTime[i]=MGXDbHhMm(local);
     }
   datetime server=TimeTradeServer();
   if(server<=0)
      server=TimeCurrent();
   mgxDbServerTime=MGXDbHhMm(server);
   mgxDbTehranTime=MGXDbHhMm(utc+12600); // Iran Standard Time, UTC+03:30 (no DST)
  }
//+------------------------------------------------------------------+
// Closed-deal statistics (account-wide). Cached; an em dash when there are no deals.
void MGXDbCollectPerformance()
  {
   uint nowMs=GetTickCount();
   if(mgxDbPerfDone && (uint)(nowMs-mgxDbPerfLastMs)<(uint)MGX_DB_PERF_MS)
      return;
   mgxDbPerfDone=true;
   mgxDbPerfLastMs=nowMs;
   for(int i=0;i<3;i++)
     {
      mgxDbPerfVal[i]=MGX_DB_DASH;
      mgxDbPerfLevel[i]=3;
     }
   for(int i=0;i<4;i++)
      mgxDbPerfStat[i]=MGX_DB_DASH;
   mgxDbPerfHasDeals=false;
   mgxDbPerfSparkN=0;
   mgxDbSparkN=0;
   datetime now=TimeCurrent();
   if(now<=0)
      return;
   MqlDateTime dt;
   TimeToStruct(now,dt);
   datetime dayStart=now-(datetime)(dt.hour*3600+dt.min*60+dt.sec);
   datetime weekStart=dayStart-(datetime)(((dt.day_of_week+6)%7)*86400);
   datetime monthStart=dayStart-(datetime)((dt.day-1)*86400);
   datetime from=now-(datetime)(90*86400);
   if(!HistorySelect(from,now+60))
      return;
   int total=HistoryDealsTotal();
   double day=0.0,week=0.0,month=0.0,grossWin=0.0,grossLoss=0.0,cum=0.0,peak=0.0,maxDd=0.0;
   int count=0,wins=0;
   double curve[];
   ArrayResize(curve,0,256);
   for(int i=0;i<total;i++)
     {
      ulong ticket=HistoryDealGetTicket(i);
      if(ticket==0)
         continue;
      long type=HistoryDealGetInteger(ticket,DEAL_TYPE);
      long entry=HistoryDealGetInteger(ticket,DEAL_ENTRY);
      if(type!=DEAL_TYPE_BUY && type!=DEAL_TYPE_SELL)
         continue;
      if(entry!=DEAL_ENTRY_OUT && entry!=DEAL_ENTRY_INOUT && entry!=DEAL_ENTRY_OUT_BY)
         continue;
      double pnl=HistoryDealGetDouble(ticket,DEAL_PROFIT)+HistoryDealGetDouble(ticket,DEAL_SWAP)+
                 HistoryDealGetDouble(ticket,DEAL_COMMISSION)+HistoryDealGetDouble(ticket,DEAL_FEE);
      datetime when=(datetime)HistoryDealGetInteger(ticket,DEAL_TIME);
      count++;
      if(pnl>0.0)
        {
         wins++;
         grossWin+=pnl;
        }
      else
         grossLoss-=pnl;
      if(when>=dayStart) day+=pnl;
      if(when>=weekStart) week+=pnl;
      if(when>=monthStart) month+=pnl;
      cum+=pnl;
      peak=MathMax(peak,cum);
      maxDd=MathMax(maxDd,peak-cum);
      int n=ArraySize(curve);
      ArrayResize(curve,n+1,256);
      curve[n]=cum;
     }
   if(count==0)
      return;
   mgxDbPerfHasDeals=true;
   double values[3];
   values[0]=day;
   values[1]=week;
   values[2]=month;
   for(int i=0;i<3;i++)
     {
      mgxDbPerfVal[i]=MGXDbSigned(values[i]);
      mgxDbPerfLevel[i]=MGXDbSignLevel(values[i]);
     }
   mgxDbPerfStat[0]=StringFormat("%.1f%% (%d/%d)",100.0*wins/count,wins,count);
   mgxDbPerfStat[1]=grossLoss>0.0 ? DoubleToString(grossWin/grossLoss,2) : MGX_DB_DASH;
   mgxDbPerfStat[2]=IntegerToString(count);
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   double base=balance-cum+peak;
   mgxDbPerfStat[3]=MGXDbMoney(maxDd)+(base>0.0 ? StringFormat(" (%.2f%%)",100.0*maxDd/base) : "");
   int n=ArraySize(curve);
   int points=MathMin(n,MGX_DB_SPARK_N-1);
   double startBalance=balance-cum;
   mgxDbPerfSpark[0]=0.0;
   mgxDbSpark[0]=startBalance;
   for(int k=1;k<=points;k++)
     {
      int src=(int)MathRound((double)k*(double)(n-1)/(double)MathMax(1,points));
      if(points==n)
         src=k-1;
      mgxDbPerfSpark[k]=curve[src];
      mgxDbSpark[k]=startBalance+curve[src];
     }
   mgxDbPerfSparkN=points+1;
   mgxDbSparkN=points+1;
  }
//+------------------------------------------------------------------+
void MGXDbCollectPositions(const double balance)
  {
   mgxDbPosN=0;
   mgxDbExpN=0;
   double totalRisk=0.0;
   bool missingSl=false;
   double expRisk[3];
   double expLots[3];
   bool expNoSl[3];
   for(int i=0;i<3;i++)
     {
      expRisk[i]=0.0;
      expLots[i]=0.0;
      expNoSl[i]=false;
     }
   int count=PositionsTotal();
   for(int i=0;i<count;i++)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))
         continue;
      string sym=PositionGetString(POSITION_SYMBOL);
      long type=PositionGetInteger(POSITION_TYPE);
      double vol=PositionGetDouble(POSITION_VOLUME);
      double open=PositionGetDouble(POSITION_PRICE_OPEN);
      double sl=PositionGetDouble(POSITION_SL);
      double tp=PositionGetDouble(POSITION_TP);
      double pnl=PositionGetDouble(POSITION_PROFIT)+PositionGetDouble(POSITION_SWAP);
      int digits=(int)SymbolInfoInteger(sym,SYMBOL_DIGITS);
      bool isBuy=(type==POSITION_TYPE_BUY);
      double risk=0.0;
      bool noSl=(sl<=0.0);
      if(!noSl)
        {
         double outcome=0.0;
         if(OrderCalcProfit(isBuy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL,sym,vol,open,sl,outcome) && outcome<0.0)
            risk=-outcome;
        }
      else
         missingSl=true;
      totalRisk+=risk;
      if(mgxDbPosN<9)
        {
         int r=mgxDbPosN;
         mgxDbPosCell[r][0]=sym;
         mgxDbPosCell[r][1]=MGXDbT(isBuy ? MGX_S_BUY : MGX_S_SELL);
         mgxDbPosCell[r][2]=DoubleToString(vol,2);
         mgxDbPosCell[r][3]=MGXDbSigned(pnl);
         mgxDbPosCell[r][4]=sl>0.0 ? DoubleToString(sl,digits) : MGX_DB_DASH;
         mgxDbPosCell[r][5]=tp>0.0 ? DoubleToString(tp,digits) : MGX_DB_DASH;
         mgxDbPosLevel[r]=MGXDbSignLevel(pnl);
         mgxDbPosN++;
        }
      int slot=-1;
      for(int k=0;k<mgxDbExpN;k++)
         if(mgxDbExpSym[k]==sym)
            slot=k;
      if(slot<0 && mgxDbExpN<3)
        {
         slot=mgxDbExpN;
         mgxDbExpSym[slot]=sym;
         mgxDbExpN++;
        }
      if(slot>=0)
        {
         expRisk[slot]+=risk;
         expLots[slot]+=isBuy ? vol : -vol;
         if(noSl)
            expNoSl[slot]=true;
        }
     }
   for(int k=0;k<mgxDbExpN;k++)
     {
      double pct=balance>0.0 ? 100.0*expRisk[k]/balance : 0.0;
      double cap=InpMaxAggregateOpenRiskPercent>0.0 ? InpMaxAggregateOpenRiskPercent : 1.0;
      mgxDbExpFrac[k]=pct/cap;
      mgxDbExpLevel[k]=expNoSl[k] ? 2 : MGXDbRatioLevel(pct/cap);
      mgxDbExpTxt[k]=StringFormat("%+.2f",expLots[k])+" | "+
                     (expNoSl[k] ? MGXDbT(MGX_S_NO_SL) : StringFormat("%.2f%%",pct));
     }
   if(balance<=0.0)
     {
      mgxDbOpenRiskTxt=MGXDbT(MGX_S_NA);
      mgxDbOpenRiskFrac=-1.0;
      mgxDbOpenRiskLevel=3;
      return;
     }
   double openPct=100.0*totalRisk/balance;
   double capPct=InpMaxAggregateOpenRiskPercent;
   mgxDbOpenRiskFrac=capPct>0.0 ? openPct/capPct : -1.0;
   mgxDbOpenRiskLevel=missingSl ? 2 : MGXDbRatioLevel(mgxDbOpenRiskFrac);
   mgxDbOpenRiskTxt=StringFormat("%.2f%% / %.2f%%",openPct,capPct)+(missingSl ? " | "+MGXDbT(MGX_S_NO_SL) : "");
  }
//+------------------------------------------------------------------+
void MGXDashboardRefreshSgb(const double balance,const double equity)
  {
   for(int i=0;i<9;i++)
     {
      mgxDbPropVal[i]=MGXDbT(MGX_S_NA);
      mgxDbPropLevel[i]=3;
      mgxDbPropFrac[i]=-1.0;
     }
   mgxDbPropFrac[2]=-0.1;
   mgxDbPropFrac[3]=-0.1;
   mgxDbPropFrac[5]=-0.1;
   bool valuesKnown=(MathIsValidNumber(balance) && MathIsValidNumber(equity) && balance>0.0 && equity>0.0);
   double lowest=MathMin(balance,equity);
   string currency=AccountInfoString(ACCOUNT_CURRENCY);
   mgxDbPropVal[0]=MGXSgbPlanText();
   mgxDbPropLevel[0]=0;
   bool initialKnown=MGXSgbInitialKnown();
   mgxDbPropVal[1]=initialKnown ? MGXDbNum(InpPropInitialBalance,0)+" "+currency : MGXDbT(MGX_S_SET_INITIAL);
   mgxDbPropLevel[1]=initialKnown ? 3 : 1;
   if(valuesKnown && mgxSgbDayStartBalance>0.0)
     {
      double hardFloor=mgxSgbDayStartBalance*(1.0-MGX_SGB_DAILY_HARD_PCT/100.0);
      double bufferFloor=mgxSgbDayStartBalance*(1.0-InpSgbDailyStopPercent/100.0);
      double usedPct=MathMax(0.0,(mgxSgbDayStartBalance-lowest)/mgxSgbDayStartBalance*100.0);
      double ratio=usedPct/MGX_SGB_DAILY_HARD_PCT;
      mgxDbPropVal[2]=StringFormat("%.0f / %.0f (+%.0f)",hardFloor,bufferFloor,lowest-bufferFloor);
      mgxDbPropLevel[2]=lowest<=bufferFloor ? 2 : MGXDbRatioLevel(ratio);
      mgxDbPropFrac[2]=ratio;
     }
   if(valuesKnown && initialKnown)
     {
      double hardFloor=InpPropInitialBalance*(1.0-MGX_SGB_TOTAL_HARD_PCT/100.0);
      double bufferFloor=InpPropInitialBalance*(1.0-InpSgbTotalStopPercent/100.0);
      double usedPct=MathMax(0.0,(InpPropInitialBalance-lowest)/InpPropInitialBalance*100.0);
      double ratio=usedPct/MGX_SGB_TOTAL_HARD_PCT;
      mgxDbPropVal[3]=StringFormat("%.0f / %.0f (+%.0f)",hardFloor,bufferFloor,lowest-bufferFloor);
      mgxDbPropLevel[3]=lowest<=bufferFloor ? 2 : MGXDbRatioLevel(ratio);
      mgxDbPropFrac[3]=ratio;
      double targetPct=MGXSgbTargetPct();
      if(targetPct>0.0)
        {
         double targetAmount=InpPropInitialBalance*targetPct/100.0;
         double profit=MathMax(balance,equity)-InpPropInitialBalance;
         double progress=MathMax(0.0,profit/targetAmount);
         mgxDbPropVal[5]=StringFormat("%.2f / %.0f (%.0f%%)",profit,targetAmount,targetPct);
         mgxDbPropLevel[5]=mgxSgbTargetLatched ? 1 : 0;
         mgxDbPropFrac[5]=progress;
        }
      else
         mgxDbPropVal[5]=MGXDbT(MGX_S_NO_TARGET);
     }
   if(valuesKnown)
     {
      double openRiskPct=MathMax(0.0,(balance-equity)/balance*100.0);
      mgxDbPropVal[4]=StringFormat("%.2f%% / %.2f%% (hard %.0f%%)",openRiskPct,
                                   MGXSgbOpenRiskCapPct(),MGXSgbHardOpenRiskPct());
      mgxDbPropLevel[4]=mgxSgbOpenRiskHit ? 2 : MGXDbRatioLevel(openRiskPct/MGXSgbOpenRiskCapPct());
     }
   int deadline=MGXSgbDeadlineDays();
   if(InpPropRuleSet==MGX_PROP_SGB_PLAN_B)
      mgxDbPropVal[6]=MGXDbT(MGX_S_NO_LIMIT);
   else if(deadline<=0)
      mgxDbPropVal[6]=MGXDbT(MGX_S_NO_DEADLINE);
   else if(InpSgbPhaseFirstTradeTime<=0)
      mgxDbPropVal[6]=MGXDbT(MGX_S_SET_FIRST)+StringFormat(" %d",deadline);
   else
     {
      double used=(double)(MGXSgbServerNow()-InpSgbPhaseFirstTradeTime)/86400.0;
      mgxDbPropVal[6]=StringFormat("%.1f / %.1f (%d)",used,(double)deadline-used,deadline);
      mgxDbPropLevel[6]=mgxSgbDeadlineExpired ? 2 : 3;
     }
   bool fxClosed=MGXSgbFxWeekendClosed(MGXSgbServerNow());
   string weekend=MGXDbT(fxClosed ? MGX_S_FX_CLOSED : MGX_S_FX_OPEN);
   if(mgxSgbIsCrypto && mgxSgbCryptoBlocked)
      weekend+=" | "+MGXDbT(MGX_S_CRYPTO_BLOCKED);
   mgxDbPropVal[7]=weekend;
   mgxDbPropLevel[7]=mgxSgbCryptoBlocked ? 2 : (fxClosed ? 1 : 3);
   mgxDbPropVal[8]=MGXDbT(MGX_S_SGB_PROHIBITED);
   mgxDbPropLevel[8]=2;
   string warn=MGXSgbBlockReason();
   mgxDbPropWarn=warn=="" ? MGXDbT(MGX_S_NONE) : warn;
   if(StringLen(mgxDbPropWarn)>70)
      mgxDbPropWarn=StringSubstr(mgxDbPropWarn,0,67)+"...";
  }
//+------------------------------------------------------------------+
// Fills the display model. Read-only: never touches orders or risk state.
void MGXDbCollect()
  {
   mgxDbPropVisible=(InpPropRuleSet!=MGX_PROP_NONE);
   if(!mgxDbPropVisible && mgxDbTab==MGX_DB_TAB_PROP)
      mgxDbTab=MGX_DB_TAB_OVERVIEW;
   bool sharedPaused=(pauseKey=="" || !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5);
   bool sharedDailyUnlocked=(dailyLockKey!="" && GlobalVariableCheck(dailyLockKey) &&
                             GlobalVariableGet(dailyLockKey)<0.5);
   bool sharedDrawdownUnlocked=(drawdownLockKey!="" && GlobalVariableCheck(drawdownLockKey) &&
                                GlobalVariableGet(drawdownLockKey)<0.5);
   bool armed=MGX_EXECUTION_BUILD_ENABLED && stateHealthy && dailyStateHealthy &&
              runtimeEnabled && InpStartEnabled && InpAllowNewEntries &&
              !sharedPaused && sharedDailyUnlocked && sharedDrawdownUnlocked &&
              !equityDrawdownLock;
   if(!MGX_EXECUTION_BUILD_ENABLED)
     {
      mgxDbPillStr=MGX_S_PILL_LOCKED;
      mgxDbPillLevel=2;
     }
   else if(!armed)
     {
      mgxDbPillStr=MGX_S_PILL_SAFE;
      mgxDbPillLevel=1;
     }
   else
     {
      mgxDbPillStr=MGX_S_PILL_ARMED;
      mgxDbPillLevel=0;
     }
   mgxDbPausedNow=sharedPaused;
   mgxDbLockedNow=MGXDashboardActionsLocked();
   MGXDemoCloseRefreshModel();
   // Traffic-light chips: execution, profile, risk state, entries.
   mgxDbChipVal[0]=MGXDbT(MGX_EXECUTION_BUILD_ENABLED ? MGX_S_OK : MGX_S_LOCKED);
   mgxDbChipLevel[0]=MGX_EXECUTION_BUILD_ENABLED ? 1 : 2;
   bool demoOk=(InpAccountProfile==MGX_PROFILE_DEMO && accountProfileAllowsValidation);
   mgxDbChipVal[1]=demoOk ? "DEMO" : MGXDbT(MGX_S_BLOCKED);
   mgxDbChipLevel[1]=demoOk ? 0 : 2;
   if(dailyLock || equityDrawdownLock)
     {
      mgxDbChipVal[2]=MGXDbT(dailyLock ? MGX_S_DAILY_LOCK : MGX_S_DD_LOCK);
      mgxDbChipLevel[2]=2;
     }
   else if(!dailyStateHealthy)
     {
      mgxDbChipVal[2]=MGXDbT(MGX_S_LOCKED);
      mgxDbChipLevel[2]=2;
     }
   else if(!stateHealthy)
     {
      mgxDbChipVal[2]=MGXDbT(MGX_S_BLOCKED);
      mgxDbChipLevel[2]=1;
     }
   else
     {
      mgxDbChipVal[2]=MGXDbT(MGX_S_OK);
      mgxDbChipLevel[2]=0;
     }
   mgxDbChipVal[3]=MGXDbT(sharedPaused ? MGX_S_PAUSED : MGX_S_RUNNING);
   mgxDbChipLevel[3]=sharedPaused ? 1 : 0;

   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   double balance=AccountInfoDouble(ACCOUNT_BALANCE);
   mgxDbBalance=MGXDbMoney(balance);
   mgxDbEquity=MGXDbMoney(equity);
   if(MathIsValidNumber(equity) && dayStartEquity>0.0)
     {
      mgxDbDayPl=MGXDbSigned(equity-dayStartEquity);
      mgxDbDayPlLevel=MGXDbSignLevel(equity-dayStartEquity);
     }
   else
     {
      mgxDbDayPl=MGXDbT(MGX_S_NA);
      mgxDbDayPlLevel=3;
     }
   double marginLevel=AccountInfoDouble(ACCOUNT_MARGIN_LEVEL);
   mgxDbMargin=(MathIsValidNumber(marginLevel) && marginLevel>0.0) ? MGXDbNum(marginLevel,1)+"%" : MGXDbT(MGX_S_NO_MARGIN);

   string profile=EnumToString(InpAccountProfile);
   StringReplace(profile,"MGX_PROFILE_","");
   mgxDbInfoVal[0]=profile+(accountProfileAllowsValidation ? "" : " | "+MGXDbT(MGX_S_BLOCKED));
   mgxDbInfoLevel[0]=demoOk ? 0 : 2;
   string server=AccountInfoString(ACCOUNT_SERVER);
   if(StringLen(server)>22)
      server=StringSubstr(server,0,22);
   long login=(long)AccountInfoInteger(ACCOUNT_LOGIN);
   mgxDbInfoVal[1]=login>0 && server!="" ? StringFormat("%I64d @ %s",login,server) : MGXDbT(MGX_S_NA);
   mgxDbInfoLevel[1]=3;
   mgxDbInfoVal[2]=MGXDbT(accountMarginModelValidated ? MGX_S_VERIFIED : MGX_S_NOT_VERIFIED);
   mgxDbInfoLevel[2]=accountMarginModelValidated ? 0 : 2;
   MqlTick tick;
   double point=SymbolInfoDouble(_Symbol,SYMBOL_POINT);
   if(SymbolInfoTick(_Symbol,tick) && tick.bid>0.0 && tick.ask>=tick.bid && point>0.0)
     {
      double spreadPoints=(tick.ask-tick.bid)/point;
      bool spreadOk=(spreadPoints<=InpMaxSpreadPoints);
      mgxDbInfoVal[3]=StringFormat("%.1f / %d pts",spreadPoints,InpMaxSpreadPoints);
      mgxDbInfoLevel[3]=spreadOk ? 0 : 2;
     }
   else
     {
      mgxDbInfoVal[3]=MGXDbT(MGX_S_NO_QUOTE);
      mgxDbInfoLevel[3]=3;
     }
   bool testerSeeded=(InpTesterAutoInitRiskState && MQLInfoInteger(MQL_TESTER)!=0 &&
                      MQLInfoInteger(MQL_OPTIMIZATION)==0);
   if(!dailyStateHealthy)
     {
      mgxDbInfoVal[4]=MGXDbT(MGX_S_UNAVAILABLE);
      mgxDbInfoLevel[4]=2;
     }
   else if(!stateHealthy)
     {
      mgxDbInfoVal[4]=MGXDbT(MGX_S_DEGRADED);
      mgxDbInfoLevel[4]=1;
     }
   else
     {
      mgxDbInfoVal[4]=MGXDbT(testerSeeded ? MGX_S_TESTER_INIT : MGX_S_OK);
      mgxDbInfoLevel[4]=0;
     }

   // Drawdown gauges: arc = used / limit; tick = stricter SGB buffer when active.
   bool dailyKnown=(MathIsValidNumber(equity) && equity>0.0 && dayStartEquity>0.0 &&
                    InpMaxDailyLossPercent>0.0);
   if(dailyKnown)
     {
      double dailyLossPct=MathMax(0.0,(dayStartEquity-equity)/dayStartEquity*100.0);
      mgxDbDdFrac[0]=dailyLossPct/InpMaxDailyLossPercent;
      mgxDbDdMain[0]=StringFormat("%.2f%%",dailyLossPct);
      mgxDbDdSub[0]=MGXDbT(MGX_S_LIMIT)+StringFormat(" %.2f%%",InpMaxDailyLossPercent);
      double budget=MathMax(0.0,dayStartEquity*InpMaxDailyLossPercent/100.0-MathMax(0.0,dayStartEquity-equity));
      mgxDbBudget=MGXDbMoney(budget);
     }
   else
     {
      mgxDbDdFrac[0]=-1.0;
      mgxDbDdMain[0]=MGXDbT(MGX_S_NA);
      mgxDbDdSub[0]="";
      mgxDbBudget=MGXDbT(MGX_S_NA);
     }
   bool totalKnown=(MathIsValidNumber(equity) && equity>0.0 && equityPeak>0.0 &&
                    InpMaxEquityDrawdownPercent>0.0);
   if(totalKnown)
     {
      double totalDdPct=MathMax(0.0,(equityPeak-equity)/equityPeak*100.0);
      mgxDbDdFrac[1]=totalDdPct/InpMaxEquityDrawdownPercent;
      mgxDbDdMain[1]=StringFormat("%.2f%%",totalDdPct);
      mgxDbDdSub[1]=MGXDbT(MGX_S_LIMIT)+StringFormat(" %.2f%%",InpMaxEquityDrawdownPercent);
     }
   else
     {
      mgxDbDdFrac[1]=-1.0;
      mgxDbDdMain[1]=MGXDbT(MGX_S_NA);
      mgxDbDdSub[1]="";
     }
   mgxDbDdMark[0]=-1.0;
   mgxDbDdMark[1]=-1.0;
   if(mgxDbPropVisible)
     {
      if(InpMaxDailyLossPercent>0.0)
         mgxDbDdMark[0]=InpSgbDailyStopPercent/InpMaxDailyLossPercent;
      if(InpMaxEquityDrawdownPercent>0.0)
         mgxDbDdMark[1]=InpSgbTotalStopPercent/InpMaxEquityDrawdownPercent;
     }

   MGXDbCollectPositions(balance);
   MGXDbCollectPerformance();
   if(mgxDbSparkN>=2 && MathIsValidNumber(equity) && equity>0.0 && mgxDbSparkN<MGX_DB_SPARK_N)
     {
      mgxDbSpark[mgxDbSparkN]=equity;
      mgxDbSparkN++;
     }
   if(mgxDbPropVisible)
      MGXDashboardRefreshSgb(balance,equity);

   string deviceStatus=MGXDeviceIdStatus();
   mgxDbDevVal[0]=mgxDeviceId=="" ? MGXDbT(MGX_S_NA) : mgxDeviceId;
   mgxDbDevLevel[0]=mgxDeviceId=="" ? 3 : 0;
   mgxDbDevVal[1]=MGXDbT(deviceStatus=="MISMATCH" ? MGX_S_MISMATCH : (deviceStatus=="MATCH" ? MGX_S_MATCH : MGX_S_NOT_SET));
   mgxDbDevLevel[1]=deviceStatus=="MISMATCH" ? 2 : (deviceStatus=="MATCH" ? 0 : 1);
   mgxDbDevVal[2]=StringLen(InpExpectedDeviceId)>0 ? InpExpectedDeviceId : MGXDbT(MGX_S_NOT_SET);
   mgxDbDevLevel[2]=3;
   mgxDbDevVal[3]=TerminalInfoString(TERMINAL_NAME);
   mgxDbDevLevel[3]=3;
   mgxDbDevVal[4]=AccountInfoString(ACCOUNT_COMPANY);
   mgxDbDevLevel[4]=3;
   mgxDbDevVal[5]=IntegerToString(TerminalInfoInteger(TERMINAL_BUILD));
   mgxDbDevLevel[5]=3;
   mgxDbDevVal[6]=mgxDbInfoVal[1];
   mgxDbDevLevel[6]=3;
   mgxDbDevVal[7]=MGXDbT(MGX_S_MOBILE_VAL);
   mgxDbDevLevel[7]=3;
   for(int i=3;i<5;i++)
      if(StringLen(mgxDbDevVal[i])>30)
         mgxDbDevVal[i]=StringSubstr(mgxDbDevVal[i],0,30);
   MGXDbCollectSessions();
   MGXVotersUpdate();
  }
//+------------------------------------------------------------------+
void MGXDashboardRefresh(const bool force)
  {
   if(!mgxDbActive)
      return;
   uint nowMs=GetTickCount();
   if(!force && mgxDbRefreshedOnce && (uint)(nowMs-mgxDbLastRefreshMs)<(uint)MGX_DB_REFRESH_MS)
      return;
   if(mgxDbDragging && !force)
      return;
   mgxDbLastRefreshMs=nowMs;
   mgxDbRefreshedOnce=true;
   MGXDbCollect();
   MGXDbPaint();
   mgxDbCanvas.Update(true);
  }
//+------------------------------------------------------------------+
// Every non-pause control funnels here. It never acts: it re-checks the
// gates, writes DASHBOARD_ACTION_REFUSED_LOCKED and leaves PAUSED alone.
void MGXDashboardRefuseAction(const string action)
  {
   string reason=MGXDashboardLockReason();
   AuditEvent("DASHBOARD_ACTION_REFUSED_LOCKED",
              StringFormat("action=%s reason=%s paused_flag_untouched=true; dashboard has no order path",
                           action,reason));
   PrintFormat("MGX: dashboard action %s refused (%s)",action,reason);
  }
//+------------------------------------------------------------------+
// Pause only ever moves toward safety; it mirrors the legacy chart-button
// behaviour (runtimeEnabled=false, shared PAUSED=1) and is always allowed.
void MGXDashboardPauseEntries()
  {
   runtimeEnabled=false;
   if(pauseKey!="" && GlobalVariableCheck(pauseKey))
      GlobalVariableSet(pauseKey,1.0);
   AuditEvent("DASHBOARD_PAUSE_ENTRIES","Dashboard pause requested; new entries paused (fail-closed direction only)");
  }
//+------------------------------------------------------------------+
// Header drag. Chart scrolling is suspended only while dragging.
bool MGXDbHandleMouse(const int mx,const int my,const int state)
  {
   bool left=((state&1)==1);
   if(mgxDbDragging)
     {
      if(left)
        {
         mgxDbOriginX=mx-mgxDbDragDX;
         mgxDbOriginY=my-mgxDbDragDY;
         MGXDbClampOrigin();
         MGXDbMoveObject();
         ChartRedraw(0);
        }
      else
        {
         mgxDbDragging=false;
         ChartSetInteger(0,CHART_MOUSE_SCROLL,mgxDbScrollPrev);
         MGXDbSaveUi();
        }
      mgxDbMousePrevLeft=left;
      return(true);
     }
   if(left && !mgxDbMousePrevLeft)
     {
      int px=mx-mgxDbOriginX;
      int py=my-mgxDbOriginY;
      int lx=(int)(px/mgxDbScale);
      int ly=(int)(py/mgxDbScale);
      if(lx>=0 && lx<MGX_DB_W && ly>=0 && ly<MGX_DB_HEAD_H && MGXDbHitAt(lx,ly)=="")
        {
         mgxDbDragging=true;
         mgxDbDragDX=px;
         mgxDbDragDY=py;
         mgxDbScrollPrev=(bool)ChartGetInteger(0,CHART_MOUSE_SCROLL);
         ChartSetInteger(0,CHART_MOUSE_SCROLL,false);
        }
     }
   mgxDbMousePrevLeft=left;
   return(mgxDbDragging);
  }
//+------------------------------------------------------------------+
bool MGXDashboardHandleChartEvent(const int id,const long lparam,const double dparam,const string sparam)
  {
   if(!mgxDbActive)
      return(false);
   if(id==CHARTEVENT_CHART_CHANGE)
     {
      MGXDbClampOrigin();
      MGXDbMoveObject();
      return(false);
     }
   if(id==CHARTEVENT_MOUSE_MOVE)
      return(MGXDbHandleMouse((int)lparam,(int)dparam,(int)StringToInteger(sparam)));
   if(id!=CHARTEVENT_OBJECT_CLICK || sparam!=MGX_DB_CANVAS)
      return(false);

   string hit=MGXDbHitAt((int)(((int)lparam-mgxDbOriginX)/mgxDbScale),(int)(((int)dparam-mgxDbOriginY)/mgxDbScale));
   if(hit=="H_MIN")
     {
      mgxDbMinimized=!mgxDbMinimized;
      MGXDashboardBuild();
      MGXDbSaveUi();
     }
   else if(hit=="H_LANG")
     {
      mgxDbLang=mgxDbLang==1 ? 0 : 1;
      MGXDbSaveUi();
     }
   else if(StringFind(hit,"TAB_")==0)
     {
      mgxDbTab=(int)StringToInteger(StringSubstr(hit,4));
      MGXDbSaveUi();
     }
   else if(hit=="B_PAUSE")
      MGXDashboardPauseEntries();
   else if(hit=="B_RESUME")
      MGXDashboardRefuseAction("RESUME_ENTRIES");
   else if(hit=="B_CALL")
      MGXDashboardCloseClick(1);
   else if(hit=="B_CWIN")
      MGXDashboardCloseClick(2);
   else if(hit=="B_CLOS")
      MGXDashboardCloseClick(3);
   else if(hit=="B_CONFIRM")
      MGXDashboardCloseConfirm();
   MGXDashboardRefresh(true);
   return(true);
  }
//@@MGX_VOTERS_BEGIN
//+------------------------------------------------------------------+
//| SHADOW voters: market data -> votes -> quorum -> audit + display. |
//| Closed bars only (shift 1), recomputed once per new M15 bar.      |
//| Standard indicators: iMA (EMA 20/50 on M15/H1/H4), iATR(14) on    |
//| M15/H1/H4, iRSI(14) on M15. Signal only: no order path exists.    |
//+------------------------------------------------------------------+
#define MGX_V_HANDLES 10
int      mgxVHandle[MGX_V_HANDLES];
bool     mgxVHandlesOk=false;
datetime mgxVLastBar=0;
uint     mgxVLastTryMs=0;
uint     mgxVLastNewsMs=0;
uint     mgxVLastSpreadMs=0;
uint     mgxVLastAuditMs=0;
string   mgxVLastAuditKey="";
double   mgxVSpreadHist[64];
int      mgxVSpreadN=0;
double   mgxVAtrM15=0.0;
string   mgxVDxySymbol="";
string   mgxVDxySource="none";
string   mgxVNewsSource="none";
string   mgxVNewsDiag="";
int      mgxVKind[8]={MGX_K_DIRECTIONAL,MGX_K_DIRECTIONAL,MGX_K_DIRECTIONAL,MGX_K_DIRECTIONAL,
                      MGX_K_CONTEXT,MGX_K_CONTEXT,MGX_K_CONTEXT,MGX_K_CONTEXT};
string   mgxVName[8]={"trend_mtf","momentum","market_structure","dxy_correlation",
                      "volatility_regime","session","spread_liquidity","news_window"};
//+------------------------------------------------------------------+
void MGXVotersInit()
  {
   ENUM_TIMEFRAMES tfs[3]={PERIOD_M15,PERIOD_H1,PERIOD_H4};
   for(int i=0;i<3;i++)
     {
      mgxVHandle[i*2]=iMA(_Symbol,tfs[i],20,0,MODE_EMA,PRICE_CLOSE);
      mgxVHandle[i*2+1]=iMA(_Symbol,tfs[i],50,0,MODE_EMA,PRICE_CLOSE);
      mgxVHandle[6+i]=iATR(_Symbol,tfs[i],14);
     }
   mgxVHandle[9]=iRSI(_Symbol,PERIOD_M15,14,PRICE_CLOSE);
   mgxVHandlesOk=true;
   for(int i=0;i<MGX_V_HANDLES;i++)
      if(mgxVHandle[i]==INVALID_HANDLE)
         mgxVHandlesOk=false;
   // Real DXY/USDX symbol if the broker has one, else the six synthetic legs.
   MGXVDataResolveDxy();
   for(int i=0;i<8;i++)
     {
      mgxDbVStance[i]=MGX_V_ABSTAIN;
      mgxDbVConf[i]=0.0;
      mgxDbVReason[i]="WAITING";
      mgxDbVWarn[i]=false;
     }
   mgxDbVReady=false;
   mgxVLastBar=0;
   PrintFormat("MGX: shadow consensus voters %s (signal only, no order path; DXY=%s)",
               mgxVHandlesOk ? "active" : "unavailable (indicator handles)",
               mgxVDxySource);
  }
//+------------------------------------------------------------------+
void MGXVotersDeinit()
  {
   for(int i=0;i<MGX_V_HANDLES;i++)
      if(mgxVHandle[i]!=INVALID_HANDLE && mgxVHandle[i]!=0)
         IndicatorRelease(mgxVHandle[i]);
   mgxVHandlesOk=false;
  }
//+------------------------------------------------------------------+
bool MGXVBuf(const int handle,const int shift,double &value)
  {
   double b[];
   if(CopyBuffer(handle,0,shift,1,b)!=1 || !MathIsValidNumber(b[0]))
      return(false);
   value=b[0];
   return(true);
  }
//+------------------------------------------------------------------+
// Bar-based voters (trend, momentum, structure, dxy, volatility). False = data not ready.
bool MGXVotersComputeBars()
  {
   ENUM_TIMEFRAMES tfs[3]={PERIOD_M15,PERIOD_H1,PERIOD_H4};
   int state[3];
   double strength[3];
   int n=0;
   for(int i=0;i<3;i++)
     {
      double fast=0.0, slow=0.0, atr=0.0;
      if(!MGXVBuf(mgxVHandle[i*2],1,fast) || !MGXVBuf(mgxVHandle[i*2+1],1,slow) ||
         !MGXVBuf(mgxVHandle[6+i],1,atr) || atr<=0.0)
         continue;
      double close=iClose(_Symbol,tfs[i],1);
      if(close<=0.0)
         continue;
      state[n]=(fast>slow && close>slow) ? 1 : ((fast<slow && close<slow) ? -1 : 0);
      strength[n]=MathMin(1.0,MathAbs(fast-slow)/atr);
      n++;
     }
   double conf=0.0;
   string reason="";
   mgxDbVStance[0]=MGXVoteTrend(state,strength,n,conf,reason);
   mgxDbVConf[0]=conf;
   mgxDbVReason[0]=reason;

   double rsi=0.0, atrM15=0.0;
   double c[];
   bool momOk=MGXVBuf(mgxVHandle[9],1,rsi) && MGXVBuf(mgxVHandle[6],1,atrM15) && atrM15>0.0 &&
              CopyClose(_Symbol,PERIOD_M15,1,11,c)==11;
   mgxVAtrM15=momOk ? atrM15 : 0.0;
   if(momOk)
      mgxDbVStance[1]=MGXVoteMomentum(rsi,(c[10]-c[0])/atrM15,conf,reason);
   else
     {
      mgxDbVStance[1]=MGX_V_ABSTAIN;
      conf=0.0;
      reason="INSUFFICIENT_HISTORY";
     }
   mgxDbVConf[1]=conf;
   mgxDbVReason[1]=reason;

   double hi[], lo[];
   int got=MathMin(CopyHigh(_Symbol,PERIOD_M15,1,120,hi),CopyLow(_Symbol,PERIOD_M15,1,120,lo));
   int nh=0, nl=0;
   double h1=0.0, h2=0.0, l1=0.0, l2=0.0;
   if(got>=5)
      MGXSwings(hi,lo,got,2,120,nh,h1,h2,nl,l1,l2);
   mgxDbVStance[2]=MGXVoteStructure(nh,h1,h2,nl,l1,l2,iClose(_Symbol,PERIOD_M15,1),conf,reason);
   mgxDbVConf[2]=conf;
   mgxDbVReason[2]=reason;

   MGXVotersComputeDxy();

   double atrs[];
   if(CopyBuffer(mgxVHandle[6],0,1,96,atrs)==96 && atrs[95]>0.0)
     {
      double med=MGXMedian(atrs,96);
      mgxDbVStance[4]=MGXVoteVolatility(med>0.0 ? atrs[95]/med : 0.0,conf,reason);
     }
   else
     {
      mgxDbVStance[4]=MGX_V_ABSTAIN;
      conf=0.0;
      reason="INSUFFICIENT_HISTORY";
     }
   mgxDbVConf[4]=conf;
   mgxDbVReason[4]=reason;
   return(n>=2 && momOk);
  }
//+------------------------------------------------------------------+
void MGXVotersComputeDxy()
  {
   double conf=0.0;
   string reason="DXY_NO_DATA";
   int stance=MGX_V_ABSTAIN;
   datetime dt[];
   double dcl[];
   int nd=MGXVDataDxySeries(dt,dcl,reason);
   MqlRates g[];
   if(nd>=31 && CopyRates(_Symbol,PERIOD_H1,1,80,g)>=31)
     {
      int ng=ArraySize(g);
      double gc[80], dc[80];
      int m=0;
      int j=0;
      for(int i=0;i<ng && m<80;i++)
        {
         while(j<nd && dt[j]<g[i].time)
            j++;
         if(j<nd && dt[j]==g[i].time)
           {
            gc[m]=g[i].close;
            dc[m]=dcl[j];
            m++;
           }
        }
      int start=MathMax(0,m-49);
      int k=m-start-1;
      if(k<40)
         reason="DXY_INSUFFICIENT_OVERLAP";
      else
        {
         double gr[48], dr[48];
         int r=0;
         for(int i=start+1;i<m && r<48;i++)
           {
            gr[r]=gc[i]/gc[i-1]-1.0;
            dr[r]=dc[i]/dc[i-1]-1.0;
            r++;
           }
         stance=MGXVoteDxy(MGXPearson(gr,dr,r),MGXEmaLast(dcl,nd,10),MGXEmaLast(dcl,nd,30),dcl[nd-1],conf,reason);
        }
     }
   else if(nd>=31)
      reason="DXY_GOLD_H1_NO_DATA";
   mgxDbVStance[3]=stance;
   mgxDbVConf[3]=conf;
   mgxDbVReason[3]=reason;
   // Missing, stale or unaligned DXY data is NEUTRAL with a warning chip.
   mgxDbVWarn[3]=(nd<31);
  }
//+------------------------------------------------------------------+
// Context voters that move intrabar: session, spread, news.
void MGXVotersComputeLive()
  {
   double conf=0.0;
   string reason="";
   datetime utc=TimeGMT();
   MqlDateTime ny, ld;
   TimeToStruct(utc+(datetime)MGXDbSessionOffset(3,utc),ny);
   TimeToStruct(utc+(datetime)MGXDbSessionOffset(2,utc),ld);
   int nyMin=ny.hour*60+ny.min;
   int ldMin=ld.hour*60+ld.min;
   bool ldOpen=(ld.day_of_week>=1 && ld.day_of_week<=5 && ldMin>=8*60 && ldMin<16*60+30);
   bool nyOpen=(ny.day_of_week>=1 && ny.day_of_week<=5 && nyMin>=8*60 && nyMin<17*60);
   mgxDbVStance[5]=MGXVoteSession((ny.day_of_week+6)%7,nyMin,ldOpen,nyOpen,conf,reason);
   mgxDbVConf[5]=conf;
   mgxDbVReason[5]=reason;

   MqlTick tick;
   double point=SymbolInfoDouble(_Symbol,SYMBOL_POINT);
   double points=0.0;
   if(SymbolInfoTick(_Symbol,tick) && tick.bid>0.0 && tick.ask>=tick.bid && point>0.0)
      points=(tick.ask-tick.bid)/point;
   uint nowMs=GetTickCount();
   if(points>0.0 && (mgxVSpreadN==0 || (uint)(nowMs-mgxVLastSpreadMs)>=15000))
     {
      if(mgxVSpreadN==64)
        {
         for(int i=1;i<64;i++)
            mgxVSpreadHist[i-1]=mgxVSpreadHist[i];
         mgxVSpreadN=63;
        }
      mgxVSpreadHist[mgxVSpreadN]=points;
      mgxVSpreadN++;
      mgxVLastSpreadMs=nowMs;
     }
   double med=mgxVSpreadN>=10 ? MGXMedian(mgxVSpreadHist,mgxVSpreadN) : 0.0;
   if(points<=0.0)
     {
      mgxDbVStance[6]=MGX_V_BLOCK;
      conf=1.0;
      reason="SPREAD_UNKNOWN";
     }
   else
      mgxDbVStance[6]=MGXVoteSpread(points,point,mgxVAtrM15,med,conf,reason);
   mgxDbVConf[6]=conf;
   mgxDbVReason[6]=reason;

   if(mgxDbVReason[7]=="WAITING" || (uint)(nowMs-mgxVLastNewsMs)>=60000)
     {
      mgxVLastNewsMs=nowMs;
      // Terminal economic calendar first, then the local MQL5\\Files\\MGX\\news_calendar.csv
      // fallback. No network calls from the EA.
      bool dataOk=false;
      bool high=false;
      bool medium=false;
      int calErr=0;
      string fileWhy="NOT_READ";
      MqlCalendarEvent usd[];
      if(MQLInfoInteger(MQL_TESTER)!=0)
         calErr=-1;
      else
        {
         ResetLastError();
         if(CalendarEventByCurrency("USD",usd)>0)
           {
            datetime now=TimeTradeServer();
            MqlCalendarValue vals[];
            ResetLastError();
            if(CalendarValueHistory(vals,now-3600,now+3600+60,NULL,"USD"))
              {
               dataOk=true;
               for(int i=0;i<ArraySize(vals);i++)
                 {
                  MqlCalendarEvent ev;
                  if(!CalendarEventById(vals[i].event_id,ev))
                     continue;
                  long dt=(long)(now-vals[i].time);
                  if(ev.importance==CALENDAR_IMPORTANCE_HIGH && dt>=-3600 && dt<=1800)
                     high=true;
                  if(ev.importance==CALENDAR_IMPORTANCE_MODERATE && dt>=-900 && dt<=900)
                     medium=true;
                 }
              }
            else
               calErr=GetLastError();
           }
         else
            calErr=MathMax(1,GetLastError());
        }
      mgxVNewsSource="calendar";
      if(!dataOk)
        {
         high=false;
         medium=false;
         dataOk=MGXVDataNewsFile(TimeGMT(),high,medium,fileWhy);
         mgxVNewsSource=dataOk ? "file" : "none";
        }
      string diag=StringFormat("source=%s calendar_err=%d file=%s",mgxVNewsSource,calErr,fileWhy);
      if(diag!=mgxVNewsDiag)
        {
         PrintFormat("MGX: news voter %s (shadow only)",diag);
         mgxVNewsDiag=diag;
        }
      mgxDbVWarn[7]=!dataOk;
      mgxDbVStance[7]=MGXVoteNews(dataOk,high,medium,conf,reason);
      mgxDbVConf[7]=conf;
      mgxDbVReason[7]=reason;
     }
  }
//+------------------------------------------------------------------+
// Called from MGXDbCollect. Updates votes, quorum and the shadow audit trail.
void MGXVotersUpdate()
  {
   if(!mgxVHandlesOk)
      return;
   uint nowMs=GetTickCount();
   datetime bar=iTime(_Symbol,PERIOD_M15,1);
   bool newBar=(bar>0 && bar!=mgxVLastBar);
   if(newBar && (mgxVLastBar==0 ? (uint)(nowMs-mgxVLastTryMs)>=2000 : true))
     {
      mgxVLastTryMs=nowMs;
      if(MGXVotersComputeBars())
         mgxVLastBar=bar;
      else
         newBar=false;
     }
   else
      newBar=false;
   if(mgxVLastBar==0)
      return;
   MGXVotersComputeLive();
   int side=0, agree=0, dirAgree=0, opp=0;
   double mean=0.0;
   int reason=MGXConsensusAggregate(mgxDbVStance,mgxVKind,mgxDbVConf,8,side,agree,dirAgree,opp,mean);
   // Risk Gate (tighten-only): risk-state problems veto a passed quorum.
   bool riskVeto=(!accountProfileAllowsValidation || !stateHealthy || !dailyStateHealthy ||
                  dailyLock || equityDrawdownLock);
   mgxDbQReason=reason;
   mgxDbQSide=side;
   mgxDbQAgree=agree;
   mgxDbQDir=dirAgree;
   mgxDbQOpp=opp;
   mgxDbQConf=mean;
   mgxDbQFinal=MGXConsensusFinal(reason,riskVeto);
   mgxDbVReady=true;
   string fin=mgxDbQFinal==MGX_F_WOULD_ENTER ? "SHADOW_WOULD_ENTER" : (mgxDbQFinal==MGX_F_RISK_VETO ? "RISK_VETO" : "NO_TRADE");
   string key=fin+"|"+MGXStanceName(side)+"|"+MGXConsensusReasonName(reason);
   if(newBar || (key!=mgxVLastAuditKey && (uint)(nowMs-mgxVLastAuditMs)>=60000))
     {
      string votes="";
      for(int i=0;i<8;i++)
         votes+=(i>0 ? "," : "")+mgxVName[i]+":"+MGXStanceName(mgxDbVStance[i])+":"+
                DoubleToString(mgxDbVConf[i],2)+":"+mgxDbVReason[i];
      AuditEvent("SHADOW_CONSENSUS",
                 StringFormat("final=%s side=%s reason=%s agree=%d/8 directional=%d/4 opposite=%d mean_conf=%.4f "+
                              "bar=%s votes=%s dxy_src=%s news_src=%s shadow_only=true execution_allowed=false",
                              fin,side==0 ? "NONE" : MGXStanceName(side),MGXConsensusReasonName(reason),
                              agree,dirAgree,opp,mean,TimeToString(mgxVLastBar,TIME_DATE|TIME_MINUTES),votes,
                              mgxVDxySource,mgxVNewsSource));
      mgxVLastAuditKey=key;
      mgxVLastAuditMs=nowMs;
     }
  }
//@@MGX_VOTERS_END
//+------------------------------------------------------------------+
void MGXDashboardInit()
  {
   mgxDbLang=InpDashboardLanguage==MGX_DB_LANG_FA ? 1 : 0;
   mgxDbPersianDigits=InpDashboardPersianDigits;
   mgxDbRtlReorder=(InpDashboardRtlMode==MGX_DB_RTL_REVERSE);
   MGXDbResolveFonts();
   mgxDbVersion=MGX_EA_VERSION;
   mgxDbSymbol=_Symbol;
   mgxDbMinimized=false;
   if(!MGXDbLoadUi())
     {
      int corner=(((int)InpDashboardCorner%4)+4)%4;
      int chartW=(int)ChartGetInteger(0,CHART_WIDTH_IN_PIXELS);
      int chartH=(int)ChartGetInteger(0,CHART_HEIGHT_IN_PIXELS);
      double sc=MGXDbComputeScale();
      mgxDbOriginX=(corner==1 || corner==3) ? chartW-(int)MathRound(MGX_DB_W*sc)-MGX_DB_MARGIN : MGX_DB_MARGIN;
      mgxDbOriginY=(corner==2 || corner==3) ? chartH-(int)MathRound(MGXDbFullHeight()*sc)-MGX_DB_MARGIN : MGX_DB_TOP_MARGIN;
     }
   mgxDbMouseMovePrev=(bool)ChartGetInteger(0,CHART_EVENT_MOUSE_MOVE);
   ChartSetInteger(0,CHART_EVENT_MOUSE_MOVE,true);
   MGXDashboardBuild();
   if(!mgxDbActive)
      return;
   MGXVotersInit();
   MGXDashboardRefresh(true);
   if(!EventSetMillisecondTimer(MGX_DB_REFRESH_MS))
      Print("MGX: dashboard timer unavailable; dashboard refreshes on ticks only.");
  }
//+------------------------------------------------------------------+
void MGXDashboardDestroy()
  {
   EventKillTimer();
   MGXVotersDeinit();
   if(mgxDbActive)
     {
      if(mgxDbDragging)
         ChartSetInteger(0,CHART_MOUSE_SCROLL,mgxDbScrollPrev);
      ChartSetInteger(0,CHART_EVENT_MOUSE_MOVE,mgxDbMouseMovePrev);
      mgxDbCanvas.Destroy();
     }
   ObjectsDeleteAll(0,MGX_DB_PREFIX);
   mgxDbActive=false;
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
   // The dashboard replaces the legacy Comment() panel and nav buttons while active.
   if(mgxDbActive)
     {
      MGXDashboardRefresh(false);
      return;
     }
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
//@@MGX_VOTER_DATA_BEGIN
//+------------------------------------------------------------------+
//| SHADOW voter data inputs (read-only). DXY: a real DXY/USDX symbol |
//| if the broker has one, else the ICE formula over six H1 legs.     |
//| SymbolSelect only adds a leg to Market Watch. News fallback: the  |
//| local file MQL5\Files\MGX\news_calendar.csv, opened read-only and |
//| validated strictly; stale (>8 days) or invalid = no data.         |
//| Nothing here can trade, write files or change any lock.           |
//+------------------------------------------------------------------+
#define MGX_NEWS_FILE        "MGX\\news_calendar.csv"
#define MGX_NEWS_MAX_AGE_SEC 691200
#define MGX_NEWS_MAX_ROWS    2000
#define MGX_NEWS_HEADER      "time_utc,currency,impact,title"
#define MGX_NEWS_MAGIC       "# mgx_news_calendar v1 generated_utc="
#define MGX_DXY_MAX_AGE_SEC  10800
string mgxVDxyLegBase[6]={"EURUSD","USDJPY","GBPUSD","USDCAD","USDSEK","USDCHF"};
string mgxVDxyLeg[6]={"","","","","",""};
//+------------------------------------------------------------------+
// Broker symbol for a base name: exact name first, then the chart's own
// suffix/prefix (e.g. XAUUSD.ecn -> EURUSD.ecn), then any single
// name that contains the base with at most 6 extra characters.
string MGXVDataFindSymbol(const string base)
  {
   bool custom=false;
   if(SymbolExist(base,custom))
      return(base);
   int at=StringFind(_Symbol,"XAUUSD");
   if(at>=0)
     {
      string guess=StringSubstr(_Symbol,0,at)+base+StringSubstr(_Symbol,at+6);
      if(guess!=base && SymbolExist(guess,custom))
         return(guess);
     }
   string found="";
   int total=SymbolsTotal(false);
   for(int i=0;i<total;i++)
     {
      string name=SymbolName(i,false);
      if(StringFind(name,base)<0 || StringLen(name)>StringLen(base)+6)
         continue;
      if(found!="")
         return("");   // ambiguous: never guess between two candidates
      found=name;
     }
   return(found);
  }
//+------------------------------------------------------------------+
void MGXVDataResolveDxy()
  {
   mgxVDxySymbol="";
   for(int i=0;i<6;i++)
      mgxVDxyLeg[i]="";
   string names[6]={"DXY","USDX","DXY.cash","USDIDX","USDINDEX","DOLLARINDEX"};
   for(int i=0;i<6 && mgxVDxySymbol=="";i++)
     {
      string s=MGXVDataFindSymbol(names[i]);
      if(s!="" && SymbolSelect(s,true))
         mgxVDxySymbol=s;
     }
   if(mgxVDxySymbol!="")
     {
      mgxVDxySource=mgxVDxySymbol;
      return;
     }
   string missing="";
   for(int i=0;i<6;i++)
     {
      string s=MGXVDataFindSymbol(mgxVDxyLegBase[i]);
      if(s!="" && SymbolSelect(s,true))
         mgxVDxyLeg[i]=s;
      else
         missing+=(missing=="" ? "" : "+")+mgxVDxyLegBase[i];
     }
   mgxVDxySource=(missing=="") ? "SYNTH6" : "none(missing="+missing+")";
  }
//+------------------------------------------------------------------+
// Closed H1 DXY closes (oldest first, bar-time aligned across all legs).
// Returns the bar count, or 0 with a reason when any input is missing/stale.
int MGXVDataDxySeries(datetime &t[],double &c[],string &why)
  {
   ArrayResize(t,0);
   ArrayResize(c,0);
   datetime now=TimeCurrent();
   if(mgxVDxySymbol!="")
     {
      MqlRates d[];
      int n=CopyRates(mgxVDxySymbol,PERIOD_H1,1,80,d);
      if(n<31) { why="DXY_NO_DATA"; return(0); }
      if(now-d[n-1].time>MGX_DXY_MAX_AGE_SEC) { why="DXY_STALE"; return(0); }
      ArrayResize(t,n);
      ArrayResize(c,n);
      for(int i=0;i<n;i++)
        {
         t[i]=d[i].time;
         c[i]=d[i].close;
        }
      return(n);
     }
   datetime lt[6][80];
   double   lc[6][80];
   int      ln[6];
   for(int k=0;k<6;k++)
     {
      if(mgxVDxyLeg[k]=="") { why="DXY_LEG_MISSING_"+mgxVDxyLegBase[k]; return(0); }
      MqlRates r[];
      int n=CopyRates(mgxVDxyLeg[k],PERIOD_H1,1,80,r);
      if(n<31) { why="DXY_LEG_NO_DATA_"+mgxVDxyLegBase[k]; return(0); }
      if(now-r[n-1].time>MGX_DXY_MAX_AGE_SEC) { why="DXY_LEG_STALE_"+mgxVDxyLegBase[k]; return(0); }
      n=MathMin(n,80);
      for(int i=0;i<n;i++)
        {
         lt[k][i]=r[i].time;
         lc[k][i]=r[i].close;
        }
      ln[k]=n;
     }
   int pos[6]={0,0,0,0,0,0};
   int m=0;
   ArrayResize(t,80);
   ArrayResize(c,80);
   for(int i=0;i<ln[0];i++)
     {
      datetime bt=lt[0][i];
      double px[6];
      px[0]=lc[0][i];
      bool all=true;
      for(int k=1;k<6 && all;k++)
        {
         while(pos[k]<ln[k] && lt[k][pos[k]]<bt)
            pos[k]++;
         if(pos[k]<ln[k] && lt[k][pos[k]]==bt)
            px[k]=lc[k][pos[k]];
         else
            all=false;
        }
      if(!all)
         continue;
      double v=MGXSyntheticDxy(px[0],px[1],px[2],px[3],px[4],px[5]);
      if(v<=0.0)
         continue;
      t[m]=bt;
      c[m]=v;
      m++;
     }
   ArrayResize(t,m);
   ArrayResize(c,m);
   if(m<31) { why="DXY_INSUFFICIENT_OVERLAP"; return(0); }
   return(m);
  }
//+------------------------------------------------------------------+
// Strict "YYYY-MM-DD HH:MM" (UTC) parser. False on any deviation.
bool MGXVDataParseUtc(const string v,datetime &out)
  {
   if(StringLen(v)!=16)
      return(false);
   for(int i=0;i<16;i++)
     {
      ushort ch=StringGetCharacter(v,i);
      if(i==4 || i==7) { if(ch!='-') return(false); continue; }
      if(i==10) { if(ch!=' ') return(false); continue; }
      if(i==13) { if(ch!=':') return(false); continue; }
      if(ch<'0' || ch>'9')
         return(false);
     }
   MqlDateTime dt;
   ZeroMemory(dt);
   dt.year=(int)StringToInteger(StringSubstr(v,0,4));
   dt.mon=(int)StringToInteger(StringSubstr(v,5,2));
   dt.day=(int)StringToInteger(StringSubstr(v,8,2));
   dt.hour=(int)StringToInteger(StringSubstr(v,11,2));
   dt.min=(int)StringToInteger(StringSubstr(v,14,2));
   if(dt.year<2000 || dt.year>2100 || dt.mon<1 || dt.mon>12 || dt.day<1 || dt.day>31 || dt.hour>23 || dt.min>59)
      return(false);
   out=StructToTime(dt);
   MqlDateTime back;
   TimeToStruct(out,back);
   return(back.day==dt.day && back.mon==dt.mon);
  }
//+------------------------------------------------------------------+
// Reads MQL5\Files\MGX\news_calendar.csv. True = valid and fresh; then
// high/medium say whether a USD event window is active at nowUtc.
bool MGXVDataNewsFile(const datetime nowUtc,bool &high,bool &medium,string &why)
  {
   high=false;
   medium=false;
   int h=FileOpen(MGX_NEWS_FILE,FILE_READ|FILE_TXT|FILE_ANSI|FILE_SHARE_READ|FILE_SHARE_WRITE);
   if(h==INVALID_HANDLE) { why="MISSING"; return(false); }
   bool ok=true;
   string line=FileReadString(h);
   datetime gen=0;
   if(StringFind(line,MGX_NEWS_MAGIC)!=0)
     {
      ok=false;
      why="BAD_MAGIC";
     }
   else
     {
      string rest=StringSubstr(line,StringLen(MGX_NEWS_MAGIC));
      if(StringLen(rest)<=24 || StringFind(rest," source=")!=16 || !MGXVDataParseUtc(StringSubstr(rest,0,16),gen))
        {
         ok=false;
         why="BAD_GENERATED_UTC";
        }
      else if(gen>nowUtc+3600)
        {
         ok=false;
         why="GENERATED_IN_FUTURE";
        }
      else if(nowUtc-gen>MGX_NEWS_MAX_AGE_SEC)
        {
         ok=false;
         why="STALE";
        }
     }
   if(ok && FileReadString(h)!=MGX_NEWS_HEADER)
     {
      ok=false;
      why="BAD_HEADER";
     }
   int rows=0;
   bool hi=false, md=false;
   while(ok && !FileIsEnding(h))
     {
      line=FileReadString(h);
      if(line=="")
         continue;
      rows++;
      string f[];
      datetime et=0;
      if(rows>MGX_NEWS_MAX_ROWS) { ok=false; why="TOO_MANY_ROWS"; break; }
      if(StringSplit(line,',',f)!=4 || !MGXVDataParseUtc(f[0],et))
        {
         ok=false;
         why="BAD_ROW_"+IntegerToString(rows);
         break;
        }
      bool cur=(StringLen(f[1])==3);
      for(int i=0;i<3 && cur;i++)
        {
         ushort ch=StringGetCharacter(f[1],i);
         cur=(ch>='A' && ch<='Z');
        }
      bool imp=(f[2]=="HIGH" || f[2]=="MEDIUM" || f[2]=="LOW");
      int tl=StringLen(f[3]);
      if(!cur || !imp || tl<1 || tl>120)
        {
         ok=false;
         why="BAD_ROW_"+IntegerToString(rows);
         break;
        }
      if(f[1]!="USD")
         continue;
      long dt=(long)(nowUtc-et);
      if(f[2]=="HIGH" && dt>=-3600 && dt<=1800)
         hi=true;
      if(f[2]=="MEDIUM" && dt>=-900 && dt<=900)
         md=true;
     }
   FileClose(h);
   if(!ok)
      return(false);
   high=hi;
   medium=md;
   why="OK_ROWS_"+IntegerToString(rows);
   return(true);
  }
//@@MGX_VOTER_DATA_END
//+------------------------------------------------------------------+
//@@MGX_DEMO_CLOSE_BEGIN
//+------------------------------------------------------------------+
//| DEMO-only dashboard close path. Reduce-only: closes existing     |
//| positions by ticket (CTrade::PositionClose sets request.position |
//| and the position's own volume, so it can never open or reverse). |
//| Live only when the MT5 account is ACCOUNT_TRADE_MODE_DEMO, the    |
//| profile is DEMO (validated), and the account is hedging. Two      |
//| steps: click, then CONFIRM within 5 s. Every step is audited.     |
//| Execution locks, PAUSED and RESUME are not touched here.          |
//+------------------------------------------------------------------+
#define MGX_DEMO_CLOSE_CONFIRM_MS 5000
CTrade mgxDemoCloser;
int    mgxDemoClosePending=0;
uint   mgxDemoCloseDeadlineMs=0;
//+------------------------------------------------------------------+
string MGXDemoCloseActionName(const int kind)
  {
   if(kind==1) return("CLOSE_ALL");
   if(kind==2) return("CLOSE_WINNERS");
   if(kind==3) return("CLOSE_LOSERS");
   return("UNKNOWN");
  }
//+------------------------------------------------------------------+
bool MGXDemoCloseAllowed()
  {
   if(MQLInfoInteger(MQL_OPTIMIZATION)!=0)
      return(false);
   ResetLastError();
   long mode=AccountInfoInteger(ACCOUNT_TRADE_MODE);
   if(GetLastError()!=0)
      return(false);
   return(mode==ACCOUNT_TRADE_MODE_DEMO && InpAccountProfile==MGX_PROFILE_DEMO &&
          accountProfileAllowsValidation &&
          AccountInfoInteger(ACCOUNT_MARGIN_MODE)==ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
  }
//+------------------------------------------------------------------+
// Called from MGXDbCollect: fills the view model and expires a stale confirm.
void MGXDemoCloseRefreshModel()
  {
   mgxDbCloseEnabled=MGXDemoCloseAllowed();
   int leftMs=0;
   if(mgxDemoClosePending!=0)
     {
      leftMs=(int)(mgxDemoCloseDeadlineMs-GetTickCount());
      if(!mgxDbCloseEnabled || leftMs<=0)
        {
         AuditEvent("DASHBOARD_CLOSE_EXPIRED",
                    StringFormat("action=%s no confirm within %d ms; nothing closed",
                                 MGXDemoCloseActionName(mgxDemoClosePending),MGX_DEMO_CLOSE_CONFIRM_MS));
         mgxDemoClosePending=0;
         leftMs=0;
        }
     }
   mgxDbClosePending=mgxDemoClosePending;
   mgxDbCloseSecsLeft=(leftMs+999)/1000;
  }
//+------------------------------------------------------------------+
// Step 1. Outside DEMO this is exactly the old refusal (stays [LOCKED]).
void MGXDashboardCloseClick(const int kind)
  {
   string action=MGXDemoCloseActionName(kind);
   if(kind<1 || kind>3 || !MGXDemoCloseAllowed())
     {
      mgxDemoClosePending=0;
      MGXDashboardRefuseAction(action);
      return;
     }
   mgxDemoClosePending=kind;
   mgxDemoCloseDeadlineMs=GetTickCount()+MGX_DEMO_CLOSE_CONFIRM_MS;
   AuditEvent("DASHBOARD_CLOSE_REQUESTED",
              StringFormat("action=%s open_positions=%d confirm_window_ms=%d demo_only=true; waiting for CONFIRM",
                           action,PositionsTotal(),MGX_DEMO_CLOSE_CONFIRM_MS));
  }
//+------------------------------------------------------------------+
// Step 2. Re-checks the gate and the window before doing anything.
void MGXDashboardCloseConfirm()
  {
   int kind=mgxDemoClosePending;
   int leftMs=(int)(mgxDemoCloseDeadlineMs-GetTickCount());
   mgxDemoClosePending=0;
   string action=MGXDemoCloseActionName(kind);
   if(kind<1 || kind>3 || leftMs<=0)
     {
      AuditEvent("DASHBOARD_CLOSE_EXPIRED",StringFormat("action=%s confirm outside the window; nothing closed",action));
      return;
     }
   if(!MGXDemoCloseAllowed())
     {
      MGXDashboardRefuseAction(action);
      return;
     }
   AuditEvent("DASHBOARD_CLOSE_CONFIRMED",StringFormat("action=%s demo_only=true reduce_only=true",action));
   MGXDemoCloseExecute(kind);
  }
//+------------------------------------------------------------------+
// Snapshot the matching tickets first, then close each by ticket.
void MGXDemoCloseExecute(const int kind)
  {
   string action=MGXDemoCloseActionName(kind);
   ulong tickets[];
   int n=0;
   for(int i=PositionsTotal()-1;i>=0;i--)
     {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0)
         continue;
      double pnl=PositionGetDouble(POSITION_PROFIT)+PositionGetDouble(POSITION_SWAP);
      if(kind==2 && !(pnl>0.0))
         continue;
      if(kind==3 && !(pnl<0.0))
         continue;
      ArrayResize(tickets,n+1);
      tickets[n]=ticket;
      n++;
     }
   int closed=0, failed=0;
   for(int i=0;i<n;i++)
     {
      if(!MGXDemoCloseAllowed())
        {
         failed+=n-i;
         AuditEvent("DASHBOARD_CLOSE_RESULT",StringFormat("action=%s aborted: demo gate closed; remaining=%d",action,n-i));
         break;
        }
      if(!PositionSelectByTicket(tickets[i]))
        {
         AuditEvent("DASHBOARD_CLOSE_RESULT",StringFormat("action=%s ticket=%I64u already gone",action,tickets[i]));
         continue;
        }
      string sym=PositionGetString(POSITION_SYMBOL);
      double vol=PositionGetDouble(POSITION_VOLUME);
      mgxDemoCloser.SetAsyncMode(false);
      mgxDemoCloser.SetDeviationInPoints(30);
      mgxDemoCloser.SetTypeFillingBySymbol(sym);
      bool sent=mgxDemoCloser.PositionClose(tickets[i]);
      uint rc=mgxDemoCloser.ResultRetcode();
      bool done=sent && (rc==TRADE_RETCODE_DONE || rc==TRADE_RETCODE_DONE_PARTIAL || rc==TRADE_RETCODE_PLACED);
      if(done) closed++; else failed++;
      AuditEvent("DASHBOARD_CLOSE_RESULT",
                 StringFormat("action=%s ticket=%I64u symbol=%s volume=%.2f result=%s retcode=%u deal=%I64u comment=%s",
                              action,tickets[i],sym,vol,done ? "CLOSED" : "FAILED",rc,
                              mgxDemoCloser.ResultDeal(),mgxDemoCloser.ResultComment()));
     }
   AuditEvent("DASHBOARD_CLOSE_RESULT",
              StringFormat("action=%s summary matched=%d closed=%d failed=%d demo_only=true",action,n,closed,failed));
   PrintFormat("MGX: dashboard %s on DEMO: matched=%d closed=%d failed=%d",action,n,closed,failed);
  }
//@@MGX_DEMO_CLOSE_END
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

   // Netting accounts merge exposure for a symbol and cannot reliably isolate
   // manual trades or other EAs by Magic Number. Until a separately audited
   // netting ownership/reconciliation model exists, allow hedging accounts only.
   long marginMode=AccountInfoInteger(ACCOUNT_MARGIN_MODE);
   if(marginMode!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("MGX: this build requires a retail hedging account; netting/exchange modes are blocked. margin_mode=",marginMode);
      return(INIT_FAILED);
     }
   accountMarginModelValidated=true;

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
   if(!MathIsValidNumber(InpDashboardScale) || InpDashboardScale<0.0 || InpDashboardScale>2.5 ||
      !MathIsValidNumber(InpRiskPercent) ||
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

   // SGB overlay inputs: buffers must stay at or below SGB hard limits.
   if(InpPropRuleSet!=MGX_PROP_NONE &&
      (!MathIsValidNumber(InpSgbDailyStopPercent) || !MathIsValidNumber(InpSgbTotalStopPercent) ||
       !MathIsValidNumber(InpSgbOpenRiskCapPercent) || !MathIsValidNumber(InpSgbOpenRiskCapLargePercent) ||
       !MathIsValidNumber(InpSgbOpenRiskCapPenaltyPercent) || !MathIsValidNumber(InpPropInitialBalance) ||
       InpSgbDailyStopPercent<=0.0 || InpSgbDailyStopPercent>MGX_SGB_DAILY_HARD_PCT ||
       InpSgbTotalStopPercent<=0.0 || InpSgbTotalStopPercent>MGX_SGB_TOTAL_HARD_PCT ||
       InpSgbOpenRiskCapPercent<=0.0 || InpSgbOpenRiskCapPercent>MGX_SGB_RISK_HARD_PCT ||
       InpSgbOpenRiskCapLargePercent<=0.0 || InpSgbOpenRiskCapLargePercent>MGX_SGB_RISK_HARD_LARGE ||
       InpSgbOpenRiskCapPenaltyPercent<=0.0 || InpSgbOpenRiskCapPenaltyPercent>MGX_SGB_RISK_HARD_PENALTY ||
       (InpPropInitialBalance!=0.0 && !MGXSgbSizeValid(InpPropInitialBalance)) ||
       InpSgbFridayWarnHour<0 || InpSgbFridayWarnHour>23 ||
       InpSgbFxCloseHourFriday<0 || InpSgbFxCloseHourFriday>23 ||
       InpSgbFxOpenHourSunday<0 || InpSgbFxOpenHourSunday>23))
     {
      Print("MGX: invalid SGB prop-rule inputs (buffers must be >0 and <= SGB hard limits; initial balance must be an SGB size or 0).");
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
   TesterAutoInitRiskState();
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
   MGXDeviceIdInit();
   MGXSgbInit();
   mgxDbActive=MGXDashboardAllowed();
   if(mgxDbActive)
      MGXDashboardInit();
   else
     {
      CreateButton(buttonToggle,MGX_EXECUTION_BUILD_ENABLED ? (runtimeEnabled ? "PAUSE NEW ENTRIES" : "ENABLE NEW ENTRIES") : "EXECUTION LOCKED",14,clrDarkSlateGray);
      CreateButton(buttonClose,"POSITION ACTIONS LOCKED",46,clrFireBrick);
      for(int page=0;page<8;page++)
         CreatePanelNavButton(page);
     }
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
   MGXDashboardDestroy();
   Comment("");
  }
//+------------------------------------------------------------------+
void OnTimer()
  {
   // Display refresh only; never touches risk state or orders.
   MGXDashboardRefresh(false);
  }
//+------------------------------------------------------------------+
void OnTick()
  {
   RefreshRiskState();
   MGXSgbEvaluate();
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
   // Read-only shadow: audit WOULD_ACCEPT / WOULD_VETO for an inbound MGX
   // proposal. It never submits, modifies or closes; execution stays locked.
   MGX_ProcessCommandShadow();

   if(!stateHealthy || !dailyStateHealthy || !accountProfileAllowsValidation ||
      !runtimeEnabled || !InpStartEnabled || !InpAllowNewEntries ||
      !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5 ||
      dailyLock || equityDrawdownLock ||
      mgxDeviceIdMismatch || MGXSgbBlocksEntries())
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
   if(MGXDashboardHandleChartEvent(id,lparam,dparam,sparam))
      return;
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

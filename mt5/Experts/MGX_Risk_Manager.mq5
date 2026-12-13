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
input ENUM_BASE_CORNER   InpDashboardCorner=CORNER_LEFT_UPPER; // Start corner; the DOCK button cycles corners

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
//| (DASHBOARD_ACTION_REFUSED_LOCKED). Nothing in this section can   |
//| open, close or modify a position or order, and nothing here can  |
//| clear the shared PAUSED flag. The only state change it can make  |
//| is the safe direction: PAUSE (runtimeEnabled=false, PAUSED=1).   |
//| Fully off in a non-visual Strategy Tester and in optimization.   |
//+------------------------------------------------------------------+
#define MGX_DB_PREFIX      "MGX_DB_"
#define MGX_DB_REFRESH_MS  750
#define MGX_DB_W           344
#define MGX_DB_PAD         10
#define MGX_DB_ROW         16
#define MGX_DB_HEAD_H      30
#define MGX_DB_PILL_H      26
#define MGX_DB_BAR_H       7
#define MGX_DB_MARGIN      12
#define MGX_DB_TOP_MARGIN  36
#define MGX_DB_FONT_UI     "Segoe UI"
#define MGX_DB_FONT_MONO   "Consolas"
#define MGX_DB_C_BG        C'7,11,20'
#define MGX_DB_C_PANEL     C'13,19,34'
#define MGX_DB_C_LINE      C'30,41,66'
#define MGX_DB_C_TRACK     C'22,31,53'
#define MGX_DB_C_TEXT      C'205,214,232'
#define MGX_DB_C_MUTED     C'110,124,150'
#define MGX_DB_C_CYAN      C'0,229,255'
#define MGX_DB_C_GREEN     C'0,230,118'
#define MGX_DB_C_AMBER     C'255,193,7'
#define MGX_DB_C_RED       C'255,82,82'
#define MGX_DB_C_RED_BG    C'58,15,22'
#define MGX_DB_C_AMBER_BG  C'58,44,8'
#define MGX_DB_C_GREEN_BG  C'8,50,36'
#define MGX_DB_C_BTN_OFF   C'24,31,48'
#define MGX_DB_C_BTN_OFF_T C'86,98,122'

bool   mgxDbActive=false;
bool   mgxDbMinimized=false;
bool   mgxDbDraw=true;
bool   mgxDbRefreshedOnce=false;
int    mgxDbCorner=0;
int    mgxDbOriginX=MGX_DB_MARGIN;
int    mgxDbOriginY=MGX_DB_TOP_MARGIN;
int    mgxDbChartW=0;
int    mgxDbChartH=0;
int    mgxDbBodyH=0;
uint   mgxDbLastRefreshMs=0;
string mgxDbCacheKey[];
string mgxDbCacheVal[];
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
bool MGXDbCacheChanged(const string key,const string value)
  {
   int count=ArraySize(mgxDbCacheKey);
   for(int i=0;i<count;i++)
     {
      if(mgxDbCacheKey[i]!=key)
         continue;
      if(mgxDbCacheVal[i]==value)
         return(false);
      mgxDbCacheVal[i]=value;
      return(true);
     }
   ArrayResize(mgxDbCacheKey,count+1);
   ArrayResize(mgxDbCacheVal,count+1);
   mgxDbCacheKey[count]=key;
   mgxDbCacheVal[count]=value;
   return(true);
  }
//+------------------------------------------------------------------+
void MGXDbPrepare(const string name)
  {
   ObjectSetInteger(0,name,OBJPROP_CORNER,CORNER_LEFT_UPPER);
   ObjectSetInteger(0,name,OBJPROP_BACK,false);
   ObjectSetInteger(0,name,OBJPROP_SELECTABLE,false);
   ObjectSetInteger(0,name,OBJPROP_SELECTED,false);
   ObjectSetInteger(0,name,OBJPROP_HIDDEN,true);
   ObjectSetInteger(0,name,OBJPROP_ZORDER,0);
  }
//+------------------------------------------------------------------+
void MGXDbRect(const string part,const int x,const int y,const int w,const int h,
               const color fill,const color edge)
  {
   if(!mgxDbDraw)
      return;
   string name=MGX_DB_PREFIX+part;
   if(ObjectFind(0,name)>=0)
      ObjectDelete(0,name);
   if(!ObjectCreate(0,name,OBJ_RECTANGLE_LABEL,0,0,0))
      return;
   MGXDbPrepare(name);
   ObjectSetInteger(0,name,OBJPROP_XDISTANCE,mgxDbOriginX+x);
   ObjectSetInteger(0,name,OBJPROP_YDISTANCE,mgxDbOriginY+y);
   ObjectSetInteger(0,name,OBJPROP_XSIZE,w);
   ObjectSetInteger(0,name,OBJPROP_YSIZE,h);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,fill);
   ObjectSetInteger(0,name,OBJPROP_BORDER_TYPE,BORDER_FLAT);
   ObjectSetInteger(0,name,OBJPROP_COLOR,edge);
  }
//+------------------------------------------------------------------+
void MGXDbLabel(const string part,const int x,const int y,const string text,
                const color clr,const int fontSize,const string font,
                const ENUM_ANCHOR_POINT anchor)
  {
   if(!mgxDbDraw)
      return;
   string name=MGX_DB_PREFIX+part;
   if(ObjectFind(0,name)>=0)
      ObjectDelete(0,name);
   if(!ObjectCreate(0,name,OBJ_LABEL,0,0,0))
      return;
   MGXDbPrepare(name);
   ObjectSetInteger(0,name,OBJPROP_XDISTANCE,mgxDbOriginX+x);
   ObjectSetInteger(0,name,OBJPROP_YDISTANCE,mgxDbOriginY+y);
   ObjectSetInteger(0,name,OBJPROP_ANCHOR,anchor);
   ObjectSetInteger(0,name,OBJPROP_COLOR,clr);
   ObjectSetInteger(0,name,OBJPROP_FONTSIZE,fontSize);
   ObjectSetString(0,name,OBJPROP_FONT,font);
   ObjectSetString(0,name,OBJPROP_TEXT,text);
  }
//+------------------------------------------------------------------+
void MGXDbButton(const string part,const int x,const int y,const int w,const int h,
                 const string text,const color fill,const color fg,const int fontSize)
  {
   if(!mgxDbDraw)
      return;
   string name=MGX_DB_PREFIX+part;
   if(ObjectFind(0,name)>=0)
      ObjectDelete(0,name);
   if(!ObjectCreate(0,name,OBJ_BUTTON,0,0,0))
      return;
   MGXDbPrepare(name);
   ObjectSetInteger(0,name,OBJPROP_SELECTABLE,false);
   ObjectSetInteger(0,name,OBJPROP_XDISTANCE,mgxDbOriginX+x);
   ObjectSetInteger(0,name,OBJPROP_YDISTANCE,mgxDbOriginY+y);
   ObjectSetInteger(0,name,OBJPROP_XSIZE,w);
   ObjectSetInteger(0,name,OBJPROP_YSIZE,h);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,fill);
   ObjectSetInteger(0,name,OBJPROP_COLOR,fg);
   ObjectSetInteger(0,name,OBJPROP_BORDER_COLOR,MGX_DB_C_LINE);
   ObjectSetInteger(0,name,OBJPROP_FONTSIZE,fontSize);
   ObjectSetInteger(0,name,OBJPROP_STATE,false);
   ObjectSetString(0,name,OBJPROP_FONT,MGX_DB_FONT_UI);
   ObjectSetString(0,name,OBJPROP_TEXT,text);
  }
//+------------------------------------------------------------------+
void MGXDbSetText(const string part,const string text,const color clr)
  {
   if(!MGXDbCacheChanged(part+"#t",text+"|"+IntegerToString((long)clr)))
      return;
   string name=MGX_DB_PREFIX+part;
   ObjectSetString(0,name,OBJPROP_TEXT,text);
   ObjectSetInteger(0,name,OBJPROP_COLOR,clr);
  }
//+------------------------------------------------------------------+
void MGXDbSetButton(const string part,const string text,const color fill,const color fg)
  {
   if(!MGXDbCacheChanged(part+"#b",text+"|"+IntegerToString((long)fill)+"|"+IntegerToString((long)fg)))
      return;
   string name=MGX_DB_PREFIX+part;
   ObjectSetString(0,name,OBJPROP_TEXT,text);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,fill);
   ObjectSetInteger(0,name,OBJPROP_COLOR,fg);
  }
//+------------------------------------------------------------------+
void MGXDbSetRect(const string part,const color fill,const color edge)
  {
   if(!MGXDbCacheChanged(part+"#r",IntegerToString((long)fill)+"|"+IntegerToString((long)edge)))
      return;
   string name=MGX_DB_PREFIX+part;
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,fill);
   ObjectSetInteger(0,name,OBJPROP_COLOR,edge);
  }
//+------------------------------------------------------------------+
// fraction<0 means "N/A": the fill collapses to one invisible pixel.
void MGXDbSetBar(const string part,const double fraction,const color clr)
  {
   int inner=MGX_DB_W-2*MGX_DB_PAD;
   int width=1;
   color fill=MGX_DB_C_TRACK;
   if(MathIsValidNumber(fraction) && fraction>=0.0)
     {
      width=(int)MathRound((double)inner*MathMin(fraction,1.0));
      if(width<1)
         width=1;
      fill=clr;
     }
   if(!MGXDbCacheChanged(part+"#f",IntegerToString(width)+"|"+IntegerToString((long)fill)))
      return;
   string name=MGX_DB_PREFIX+part;
   ObjectSetInteger(0,name,OBJPROP_XSIZE,width);
   ObjectSetInteger(0,name,OBJPROP_BGCOLOR,fill);
   ObjectSetInteger(0,name,OBJPROP_COLOR,fill);
  }
//+------------------------------------------------------------------+
void MGXDbSection(int &y,const string key,const string title)
  {
   y+=6;
   MGXDbLabel("B_S_"+key,MGX_DB_PAD,y,title,MGX_DB_C_CYAN,8,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   MGXDbRect("B_L_"+key,MGX_DB_PAD,y+16,MGX_DB_W-2*MGX_DB_PAD,1,MGX_DB_C_LINE,MGX_DB_C_LINE);
   y+=21;
  }
//+------------------------------------------------------------------+
void MGXDbRow(int &y,const string key,const string caption)
  {
   MGXDbLabel("B_K_"+key,MGX_DB_PAD,y,caption,MGX_DB_C_MUTED,8,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   MGXDbLabel("B_V_"+key,MGX_DB_W-MGX_DB_PAD,y,"N/A",MGX_DB_C_TEXT,8,MGX_DB_FONT_MONO,ANCHOR_RIGHT_UPPER);
   y+=MGX_DB_ROW;
  }
//+------------------------------------------------------------------+
void MGXDbBarRow(int &y,const string key,const string caption)
  {
   MGXDbRow(y,key,caption);
   MGXDbRect("B_T_"+key,MGX_DB_PAD,y,MGX_DB_W-2*MGX_DB_PAD,MGX_DB_BAR_H,MGX_DB_C_TRACK,MGX_DB_C_LINE);
   MGXDbRect("B_F_"+key,MGX_DB_PAD,y,1,MGX_DB_BAR_H,MGX_DB_C_TRACK,MGX_DB_C_TRACK);
   y+=MGX_DB_BAR_H+5;
  }
//+------------------------------------------------------------------+
// Lays out (or, with mgxDbDraw=false, only measures) the whole panel.
// Returns the panel-relative bottom edge.
int MGXDbLayout()
  {
   const int W=MGX_DB_W;
   const int P=MGX_DB_PAD;
   MGXDbRect("H_BG",0,0,W,MGX_DB_HEAD_H,MGX_DB_C_PANEL,MGX_DB_C_LINE);
   MGXDbLabel("H_TITLE",P,7,"MGX RISK MANAGER",MGX_DB_C_CYAN,10,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   MGXDbLabel("H_VER",148,10,"v"+MGX_EA_VERSION,MGX_DB_C_MUTED,7,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   MGXDbButton("H_DOCK",W-P-26-4-40,5,40,20,"DOCK",MGX_DB_C_BTN_OFF,MGX_DB_C_TEXT,7);
   MGXDbButton("H_MIN",W-P-26,5,26,20,mgxDbMinimized ? "+" : "-",MGX_DB_C_BTN_OFF,MGX_DB_C_CYAN,9);
   MGXDbRect("H_PILL",0,MGX_DB_HEAD_H,W,MGX_DB_PILL_H,MGX_DB_C_RED_BG,MGX_DB_C_RED);
   MGXDbLabel("H_PILL_T",W/2,MGX_DB_HEAD_H+MGX_DB_PILL_H/2,"DEMO-ONLY | EXECUTION LOCKED",
              MGX_DB_C_RED,9,MGX_DB_FONT_UI,ANCHOR_CENTER);
   int y=MGX_DB_HEAD_H+MGX_DB_PILL_H;
   if(mgxDbMinimized)
      return(y);

   int bodyTop=y;
   MGXDbRect("B_BG",0,bodyTop,W,mgxDbBodyH,MGX_DB_C_BG,MGX_DB_C_LINE);
   y+=2;

   MGXDbSection(y,"ACC","ACCOUNT & PROFILE");
   MGXDbRow(y,"PROFILE","Active profile");
   MGXDbRow(y,"HEDGE","Hedging account");
   MGXDbRow(y,"ACCT","Account / server");
   MGXDbRow(y,"SPREAD","Live spread");
   MGXDbRow(y,"MARGIN","Margin level");
   MGXDbRow(y,"DEVICE","Device ID (terminal hash)");
   MGXDbRow(y,"DEVCHK","Expected device");

   MGXDbSection(y,"RISK","RISK & DRAWDOWN");
   MGXDbRow(y,"BAL","Balance");
   MGXDbRow(y,"EQ","Equity");
   MGXDbRow(y,"FLT","Floating P/L");
   MGXDbBarRow(y,"DDD","Daily drawdown / limit");
   MGXDbBarRow(y,"DDT","Total drawdown / limit");
   MGXDbRow(y,"BUD","Daily risk budget left");
   MGXDbRow(y,"DUR","Durable risk state");

   MGXDbSection(y,"LOCK","SAFETY LOCKS & FILTERS");
   MGXDbRow(y,"LK_BUILD","MGX_EXECUTION_BUILD_ENABLED");
   MGXDbRow(y,"LK_START","InpStartEnabled");
   MGXDbRow(y,"LK_ENTRY","InpAllowNewEntries");
   MGXDbRow(y,"LK_PAUSE","PAUSED (fail-closed)");
   MGXDbRow(y,"LK_RISK","Daily / drawdown lock");
   MGXDbRow(y,"LK_SESS","Session filter");
   MGXDbRow(y,"LK_SPR","Spread filter");
   MGXDbRow(y,"LK_POS","Open positions (own)");

   if(InpPropRuleSet!=MGX_PROP_NONE)
     {
      MGXDbSection(y,"SGB","PROP RULES - SGB (SARMAYEGOZAR BARTAR)");
      MGXDbRow(y,"SGB_PLAN","Plan / phase");
      MGXDbRow(y,"SGB_INIT","Initial balance");
      MGXDbBarRow(y,"SGB_DAY","Daily floor 5% / buffer");
      MGXDbBarRow(y,"SGB_TOT","Total floor 12% / buffer");
      MGXDbRow(y,"SGB_RISK","Open risk now / cap");
      MGXDbBarRow(y,"SGB_TGT","Profit / target");
      MGXDbRow(y,"SGB_DAYS","Days used / left");
      MGXDbRow(y,"SGB_WKND","Weekend / crypto");
      MGXDbRow(y,"SGB_AUTO","Automated entries");
     }

   MGXDbSection(y,"CTL","QUICK CONTROLS");
   int half=(W-2*P-6)/2;
   int third=(W-2*P-12)/3;
   MGXDbButton("B_PAUSE",P,y,half,22,"PAUSE NEW ENTRIES",MGX_DB_C_AMBER_BG,MGX_DB_C_AMBER,8);
   MGXDbButton("B_RESUME",P+half+6,y,half,22,"RESUME ENTRIES [LOCKED]",MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T,8);
   y+=27;
   MGXDbButton("B_CALL",P,y,third,22,"CLOSE ALL [LOCKED]",MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T,7);
   MGXDbButton("B_CWIN",P+third+6,y,third,22,"CLOSE WIN [LOCKED]",MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T,7);
   MGXDbButton("B_CLOS",P+2*(third+6),y,third,22,"CLOSE LOSS [LOCKED]",MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T,7);
   y+=27;
   MGXDbLabel("B_NOTE1",P,y,"Order actions are refused and audited while locked.",
              MGX_DB_C_MUTED,7,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   y+=13;
   MGXDbLabel("B_NOTE2",P,y,"MGX CORE LINK: DISCONNECTED / NOT IMPLEMENTED",
              MGX_DB_C_MUTED,7,MGX_DB_FONT_UI,ANCHOR_LEFT_UPPER);
   y+=13;
   return(y+P);
  }
//+------------------------------------------------------------------+
void MGXDashboardBuild()
  {
   ObjectsDeleteAll(0,MGX_DB_PREFIX);
   ArrayResize(mgxDbCacheKey,0);
   ArrayResize(mgxDbCacheVal,0);
   mgxDbRefreshedOnce=false;
   mgxDbChartW=(int)ChartGetInteger(0,CHART_WIDTH_IN_PIXELS);
   mgxDbChartH=(int)ChartGetInteger(0,CHART_HEIGHT_IN_PIXELS);

   mgxDbDraw=false;
   mgxDbBodyH=0;
   int bottom=MGXDbLayout();
   mgxDbBodyH=mgxDbMinimized ? 0 : bottom-(MGX_DB_HEAD_H+MGX_DB_PILL_H);
   int totalH=bottom;

   mgxDbOriginX=MGX_DB_MARGIN;
   mgxDbOriginY=MGX_DB_TOP_MARGIN;
   if(mgxDbCorner==1 || mgxDbCorner==3)
      mgxDbOriginX=mgxDbChartW-MGX_DB_W-MGX_DB_MARGIN;
   if(mgxDbCorner==2 || mgxDbCorner==3)
      mgxDbOriginY=mgxDbChartH-totalH-MGX_DB_MARGIN;
   if(mgxDbOriginX<0)
      mgxDbOriginX=0;
   if(mgxDbOriginY<0)
      mgxDbOriginY=0;

   mgxDbDraw=true;
   MGXDbLayout();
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
string MGXDbMoney(const double value)
  {
   if(!MathIsValidNumber(value))
      return("N/A");
   return(DoubleToString(value,2)+" "+AccountInfoString(ACCOUNT_CURRENCY));
  }
//+------------------------------------------------------------------+
color MGXDbRatioColor(const double ratio)
  {
   if(ratio>=0.80)
      return(MGX_DB_C_RED);
   if(ratio>=0.50)
      return(MGX_DB_C_AMBER);
   return(MGX_DB_C_GREEN);
  }
//+------------------------------------------------------------------+
string MGXDbPercentPair(const double used,const double limit)
  {
   if(!MathIsValidNumber(used) || !MathIsValidNumber(limit) || limit<=0.0)
      return("N/A");
   return(StringFormat("%.2f%% / %.2f%%",used,limit));
  }
//+------------------------------------------------------------------+
void MGXDashboardRefreshSgb(const double balance,const double equity)
  {
   bool valuesKnown=(MathIsValidNumber(balance) && MathIsValidNumber(equity) && balance>0.0 && equity>0.0);
   double lowest=MathMin(balance,equity);
   string currency=AccountInfoString(ACCOUNT_CURRENCY);
   MGXDbSetText("B_V_SGB_PLAN",MGXSgbPlanText(),MGX_DB_C_CYAN);
   bool initialKnown=MGXSgbInitialKnown();
   MGXDbSetText("B_V_SGB_INIT",initialKnown ? DoubleToString(InpPropInitialBalance,0)+" "+currency : "N/A (set InpPropInitialBalance)",
                initialKnown ? MGX_DB_C_TEXT : MGX_DB_C_AMBER);

   if(valuesKnown && mgxSgbDayStartBalance>0.0)
     {
      double hardFloor=mgxSgbDayStartBalance*(1.0-MGX_SGB_DAILY_HARD_PCT/100.0);
      double bufferFloor=mgxSgbDayStartBalance*(1.0-InpSgbDailyStopPercent/100.0);
      double usedPct=MathMax(0.0,(mgxSgbDayStartBalance-lowest)/mgxSgbDayStartBalance*100.0);
      double ratio=usedPct/MGX_SGB_DAILY_HARD_PCT;
      MGXDbSetText("B_V_SGB_DAY",StringFormat("%.0f / %.0f (+%.0f)",hardFloor,bufferFloor,lowest-bufferFloor),
                   lowest<=bufferFloor ? MGX_DB_C_RED : MGXDbRatioColor(ratio));
      MGXDbSetBar("B_F_SGB_DAY",ratio,MGXDbRatioColor(ratio));
     }
   else
     {
      MGXDbSetText("B_V_SGB_DAY","N/A",MGX_DB_C_MUTED);
      MGXDbSetBar("B_F_SGB_DAY",-1.0,MGX_DB_C_MUTED);
     }

   if(valuesKnown && initialKnown)
     {
      double hardFloor=InpPropInitialBalance*(1.0-MGX_SGB_TOTAL_HARD_PCT/100.0);
      double bufferFloor=InpPropInitialBalance*(1.0-InpSgbTotalStopPercent/100.0);
      double usedPct=MathMax(0.0,(InpPropInitialBalance-lowest)/InpPropInitialBalance*100.0);
      double ratio=usedPct/MGX_SGB_TOTAL_HARD_PCT;
      MGXDbSetText("B_V_SGB_TOT",StringFormat("%.0f / %.0f (+%.0f)",hardFloor,bufferFloor,lowest-bufferFloor),
                   lowest<=bufferFloor ? MGX_DB_C_RED : MGXDbRatioColor(ratio));
      MGXDbSetBar("B_F_SGB_TOT",ratio,MGXDbRatioColor(ratio));
      double targetPct=MGXSgbTargetPct();
      if(targetPct>0.0)
        {
         double targetAmount=InpPropInitialBalance*targetPct/100.0;
         double profit=MathMax(balance,equity)-InpPropInitialBalance;
         double progress=MathMax(0.0,profit/targetAmount);
         MGXDbSetText("B_V_SGB_TGT",StringFormat("%.2f / %.0f (%.0f%%)",profit,targetAmount,targetPct),
                      mgxSgbTargetLatched ? MGX_DB_C_AMBER : MGX_DB_C_TEXT);
         MGXDbSetBar("B_F_SGB_TGT",progress,MGX_DB_C_CYAN);
        }
      else
        {
         MGXDbSetText("B_V_SGB_TGT","No target (SGB account)",MGX_DB_C_MUTED);
         MGXDbSetBar("B_F_SGB_TGT",-1.0,MGX_DB_C_MUTED);
        }
     }
   else
     {
      MGXDbSetText("B_V_SGB_TOT","N/A",MGX_DB_C_MUTED);
      MGXDbSetBar("B_F_SGB_TOT",-1.0,MGX_DB_C_MUTED);
      MGXDbSetText("B_V_SGB_TGT","N/A",MGX_DB_C_MUTED);
      MGXDbSetBar("B_F_SGB_TGT",-1.0,MGX_DB_C_MUTED);
     }

   if(valuesKnown)
     {
      double openRiskPct=MathMax(0.0,(balance-equity)/balance*100.0);
      MGXDbSetText("B_V_SGB_RISK",StringFormat("%.2f%% / %.2f%% (hard %.0f%%)",openRiskPct,
                   MGXSgbOpenRiskCapPct(),MGXSgbHardOpenRiskPct()),
                   mgxSgbOpenRiskHit ? MGX_DB_C_RED : MGXDbRatioColor(openRiskPct/MGXSgbOpenRiskCapPct()));
     }
   else
      MGXDbSetText("B_V_SGB_RISK","N/A",MGX_DB_C_MUTED);

   int deadline=MGXSgbDeadlineDays();
   if(InpPropRuleSet==MGX_PROP_SGB_PLAN_B)
      MGXDbSetText("B_V_SGB_DAYS","No time limit (Plan B)",MGX_DB_C_MUTED);
   else if(deadline<=0)
      MGXDbSetText("B_V_SGB_DAYS","No deadline (SGB account)",MGX_DB_C_MUTED);
   else if(InpSgbPhaseFirstTradeTime<=0)
      MGXDbSetText("B_V_SGB_DAYS",StringFormat("N/A (set first trade; %d d)",deadline),MGX_DB_C_MUTED);
   else
     {
      double used=(double)(MGXSgbServerNow()-InpSgbPhaseFirstTradeTime)/86400.0;
      MGXDbSetText("B_V_SGB_DAYS",StringFormat("%.1f / %.1f of %d",used,(double)deadline-used,deadline),
                   mgxSgbDeadlineExpired ? MGX_DB_C_RED : MGX_DB_C_TEXT);
     }

   bool fxClosed=MGXSgbFxWeekendClosed(MGXSgbServerNow());
   string weekend=fxClosed ? "FX CLOSED" : "FX OPEN";
   if(mgxSgbIsCrypto)
      weekend+=mgxSgbCryptoBlocked ? " | CRYPTO BLOCKED" : " | crypto ok";
   MGXDbSetText("B_V_SGB_WKND",weekend,mgxSgbCryptoBlocked ? MGX_DB_C_RED : (fxClosed ? MGX_DB_C_AMBER : MGX_DB_C_TEXT));
   MGXDbSetText("B_V_SGB_AUTO","PROHIBITED BY SGB",MGX_DB_C_RED);
  }
//+------------------------------------------------------------------+
void MGXDashboardRefresh(const bool force)
  {
   if(!mgxDbActive)
      return;
   uint nowMs=GetTickCount();
   if(!force && mgxDbRefreshedOnce && (uint)(nowMs-mgxDbLastRefreshMs)<(uint)MGX_DB_REFRESH_MS)
      return;
   mgxDbLastRefreshMs=nowMs;
   mgxDbRefreshedOnce=true;

   bool sharedPaused=(pauseKey=="" || !GlobalVariableCheck(pauseKey) || GlobalVariableGet(pauseKey)>0.5);
   bool sharedDailyUnlocked=(dailyLockKey!="" && GlobalVariableCheck(dailyLockKey) &&
                             GlobalVariableGet(dailyLockKey)<0.5);
   bool sharedDrawdownUnlocked=(drawdownLockKey!="" && GlobalVariableCheck(drawdownLockKey) &&
                                GlobalVariableGet(drawdownLockKey)<0.5);
   bool armed=MGX_EXECUTION_BUILD_ENABLED && stateHealthy && dailyStateHealthy &&
              runtimeEnabled && InpStartEnabled && InpAllowNewEntries &&
              !sharedPaused && sharedDailyUnlocked && sharedDrawdownUnlocked &&
              !equityDrawdownLock;

   // Status pill: always visible, also while minimized.
   if(!MGX_EXECUTION_BUILD_ENABLED)
     {
      MGXDbSetRect("H_PILL",MGX_DB_C_RED_BG,MGX_DB_C_RED);
      MGXDbSetText("H_PILL_T","DEMO-ONLY | EXECUTION LOCKED",MGX_DB_C_RED);
     }
   else if(!armed)
     {
      MGXDbSetRect("H_PILL",MGX_DB_C_AMBER_BG,MGX_DB_C_AMBER);
      MGXDbSetText("H_PILL_T","SAFE / PAUSED",MGX_DB_C_AMBER);
     }
   else
     {
      MGXDbSetRect("H_PILL",MGX_DB_C_GREEN_BG,MGX_DB_C_GREEN);
      MGXDbSetText("H_PILL_T","ARMED",MGX_DB_C_GREEN);
     }

   if(!mgxDbMinimized)
     {
      // --- 1. Account & profile ---------------------------------
      string profile=EnumToString(InpAccountProfile);
      StringReplace(profile,"MGX_PROFILE_","");
      MGXDbSetText("B_V_PROFILE",profile,
                   InpAccountProfile==MGX_PROFILE_DEMO ? MGX_DB_C_GREEN : MGX_DB_C_AMBER);
      MGXDbSetText("B_V_HEDGE",accountMarginModelValidated ? "VERIFIED (HEDGING)" : "NOT VERIFIED",
                   accountMarginModelValidated ? MGX_DB_C_GREEN : MGX_DB_C_RED);
      string server=AccountInfoString(ACCOUNT_SERVER);
      if(StringLen(server)>22)
         server=StringSubstr(server,0,22);
      long login=(long)AccountInfoInteger(ACCOUNT_LOGIN);
      MGXDbSetText("B_V_ACCT",login>0 && server!="" ? StringFormat("%I64d @ %s",login,server) : "N/A",
                   MGX_DB_C_TEXT);

      bool spreadKnown=false;
      bool spreadOk=false;
      string spreadText="N/A (no valid quote)";
      MqlTick tick;
      if(SymbolInfoTick(_Symbol,tick) && tick.bid>0.0 && tick.ask>=tick.bid && _Point>0.0)
        {
         double spreadPoints=(tick.ask-tick.bid)/_Point;
         spreadKnown=true;
         spreadOk=(spreadPoints<=(double)InpMaxSpreadPoints);
         spreadText=StringFormat("%s %.1f pts (max %d)",_Symbol,spreadPoints,InpMaxSpreadPoints);
        }
      MGXDbSetText("B_V_SPREAD",spreadText,
                   !spreadKnown ? MGX_DB_C_MUTED : (spreadOk ? MGX_DB_C_TEXT : MGX_DB_C_RED));
      double marginLevel=AccountInfoDouble(ACCOUNT_MARGIN_LEVEL);
      if(MathIsValidNumber(marginLevel) && marginLevel>0.0)
         MGXDbSetText("B_V_MARGIN",DoubleToString(marginLevel,1)+"%",MGX_DB_C_TEXT);
      else
         MGXDbSetText("B_V_MARGIN","N/A (no margin in use)",MGX_DB_C_MUTED);

      MGXDbSetText("B_V_DEVICE",mgxDeviceId=="" ? "N/A" : mgxDeviceId,
                   mgxDeviceId=="" ? MGX_DB_C_MUTED : MGX_DB_C_CYAN);
      string deviceStatus=MGXDeviceIdStatus();
      MGXDbSetText("B_V_DEVCHK",deviceStatus,
                   deviceStatus=="MISMATCH" ? MGX_DB_C_RED :
                   (deviceStatus=="MATCH" ? MGX_DB_C_GREEN : MGX_DB_C_MUTED));

      // --- 2. Risk & drawdown -----------------------------------
      double equity=AccountInfoDouble(ACCOUNT_EQUITY);
      double balance=AccountInfoDouble(ACCOUNT_BALANCE);
      double floating=AccountInfoDouble(ACCOUNT_PROFIT);
      MGXDbSetText("B_V_BAL",MGXDbMoney(balance),MGX_DB_C_TEXT);
      MGXDbSetText("B_V_EQ",MGXDbMoney(equity),MGX_DB_C_TEXT);
      MGXDbSetText("B_V_FLT",MGXDbMoney(floating),
                   !MathIsValidNumber(floating) ? MGX_DB_C_MUTED :
                   (floating>0.0 ? MGX_DB_C_GREEN : (floating<0.0 ? MGX_DB_C_RED : MGX_DB_C_TEXT)));

      bool dailyKnown=(MathIsValidNumber(equity) && equity>0.0 && dayStartEquity>0.0 &&
                       InpMaxDailyLossPercent>0.0);
      if(dailyKnown)
        {
         double dailyLossPct=MathMax(0.0,(dayStartEquity-equity)/dayStartEquity*100.0);
         double dailyRatio=dailyLossPct/InpMaxDailyLossPercent;
         MGXDbSetText("B_V_DDD",MGXDbPercentPair(dailyLossPct,InpMaxDailyLossPercent),MGXDbRatioColor(dailyRatio));
         MGXDbSetBar("B_F_DDD",dailyRatio,MGXDbRatioColor(dailyRatio));
         double budget=MathMax(0.0,dayStartEquity*InpMaxDailyLossPercent/100.0-MathMax(0.0,dayStartEquity-equity));
         MGXDbSetText("B_V_BUD",MGXDbMoney(budget),MGXDbRatioColor(dailyRatio));
        }
      else
        {
         MGXDbSetText("B_V_DDD","N/A",MGX_DB_C_MUTED);
         MGXDbSetBar("B_F_DDD",-1.0,MGX_DB_C_MUTED);
         MGXDbSetText("B_V_BUD","N/A",MGX_DB_C_MUTED);
        }
      bool totalKnown=(MathIsValidNumber(equity) && equity>0.0 && equityPeak>0.0 &&
                       InpMaxEquityDrawdownPercent>0.0);
      if(totalKnown)
        {
         double totalDdPct=MathMax(0.0,(equityPeak-equity)/equityPeak*100.0);
         double totalRatio=totalDdPct/InpMaxEquityDrawdownPercent;
         MGXDbSetText("B_V_DDT",MGXDbPercentPair(totalDdPct,InpMaxEquityDrawdownPercent),MGXDbRatioColor(totalRatio));
         MGXDbSetBar("B_F_DDT",totalRatio,MGXDbRatioColor(totalRatio));
        }
      else
        {
         MGXDbSetText("B_V_DDT","N/A",MGX_DB_C_MUTED);
         MGXDbSetBar("B_F_DDT",-1.0,MGX_DB_C_MUTED);
        }
      bool testerSeeded=(InpTesterAutoInitRiskState && MQLInfoInteger(MQL_TESTER)!=0 &&
                         MQLInfoInteger(MQL_OPTIMIZATION)==0);
      if(!dailyStateHealthy)
         MGXDbSetText("B_V_DUR","UNAVAILABLE (fail-closed)",MGX_DB_C_RED);
      else if(!stateHealthy)
         MGXDbSetText("B_V_DUR","DEGRADED (entries blocked)",MGX_DB_C_AMBER);
      else if(testerSeeded)
         MGXDbSetText("B_V_DUR","OK (TESTER AUTO-INIT)",MGX_DB_C_CYAN);
      else
         MGXDbSetText("B_V_DUR","OK",MGX_DB_C_GREEN);

      // --- 3. Safety locks & filters ----------------------------
      MGXDbSetText("B_V_LK_BUILD",MGX_EXECUTION_BUILD_ENABLED ? "true" : "false (LOCKED)",
                   MGX_EXECUTION_BUILD_ENABLED ? MGX_DB_C_AMBER : MGX_DB_C_RED);
      MGXDbSetText("B_V_LK_START",InpStartEnabled ? "true (still gated)" : "false",
                   InpStartEnabled ? MGX_DB_C_AMBER : MGX_DB_C_GREEN);
      MGXDbSetText("B_V_LK_ENTRY",InpAllowNewEntries ? "true (still gated)" : "false",
                   InpAllowNewEntries ? MGX_DB_C_AMBER : MGX_DB_C_GREEN);
      MGXDbSetText("B_V_LK_PAUSE",sharedPaused ? "PAUSED" : "RUNNING",
                   sharedPaused ? MGX_DB_C_GREEN : MGX_DB_C_AMBER);
      string riskLocks="NONE";
      if(dailyLock && equityDrawdownLock)
         riskLocks="DAILY + DRAWDOWN";
      else if(dailyLock)
         riskLocks="DAILY LOCK";
      else if(equityDrawdownLock)
         riskLocks="DRAWDOWN LOCK";
      MGXDbSetText("B_V_LK_RISK",riskLocks,riskLocks=="NONE" ? MGX_DB_C_GREEN : MGX_DB_C_RED);
      if(!InpUseTradingSession)
         MGXDbSetText("B_V_LK_SESS","OFF (no session limit)",MGX_DB_C_MUTED);
      else
         MGXDbSetText("B_V_LK_SESS",
                      StringFormat("%s %02d-%02d",SessionAllowed() ? "IN" : "OUT",
                                   InpSessionStartHour,InpSessionEndHour),
                      SessionAllowed() ? MGX_DB_C_GREEN : MGX_DB_C_AMBER);
      MGXDbSetText("B_V_LK_SPR",!spreadKnown ? "N/A" : (spreadOk ? "OK" : "BLOCKED"),
                   !spreadKnown ? MGX_DB_C_MUTED : (spreadOk ? MGX_DB_C_GREEN : MGX_DB_C_RED));
      MGXDbSetText("B_V_LK_POS",StringFormat("%d / %d (account %d)",CountOwnPositions(),
                                              InpMaxPositionsPerSymbol,CountAccountPositions()),
                   MGX_DB_C_TEXT);

      // --- 3b. Prop rules (SGB) ----------------------------------
      if(InpPropRuleSet!=MGX_PROP_NONE)
         MGXDashboardRefreshSgb(balance,equity);

      // --- 4. Quick controls ------------------------------------
      bool locked=MGXDashboardActionsLocked();
      string lockTag=locked ? "[LOCKED]" : "[NO ORDER PATH]";
      if(sharedPaused)
         MGXDbSetButton("B_PAUSE","ENTRIES PAUSED",MGX_DB_C_GREEN_BG,MGX_DB_C_GREEN);
      else
         MGXDbSetButton("B_PAUSE","PAUSE NEW ENTRIES",MGX_DB_C_AMBER_BG,MGX_DB_C_AMBER);
      MGXDbSetButton("B_RESUME","RESUME ENTRIES "+lockTag,MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T);
      MGXDbSetButton("B_CALL","CLOSE ALL "+lockTag,MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T);
      MGXDbSetButton("B_CWIN","CLOSE WIN "+lockTag,MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T);
      MGXDbSetButton("B_CLOS","CLOSE LOSS "+lockTag,MGX_DB_C_BTN_OFF,MGX_DB_C_BTN_OFF_T);
     }
   ChartRedraw(0);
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
bool MGXDashboardHandleChartEvent(const int id,const string sparam)
  {
   if(!mgxDbActive)
      return(false);
   if(id==CHARTEVENT_CHART_CHANGE)
     {
      if(mgxDbCorner!=0)
        {
         int chartW=(int)ChartGetInteger(0,CHART_WIDTH_IN_PIXELS);
         int chartH=(int)ChartGetInteger(0,CHART_HEIGHT_IN_PIXELS);
         if(chartW>0 && chartH>0 && (chartW!=mgxDbChartW || chartH!=mgxDbChartH))
           {
            MGXDashboardBuild();
            MGXDashboardRefresh(true);
           }
        }
      return(false);
     }
   if(id!=CHARTEVENT_OBJECT_CLICK || StringFind(sparam,MGX_DB_PREFIX)!=0)
      return(false);

   ObjectSetInteger(0,sparam,OBJPROP_STATE,false);
   if(sparam==MGX_DB_PREFIX+"H_MIN")
     {
      mgxDbMinimized=!mgxDbMinimized;
      MGXDashboardBuild();
     }
   else if(sparam==MGX_DB_PREFIX+"H_DOCK")
     {
      mgxDbCorner=(mgxDbCorner+1)%4;
      MGXDashboardBuild();
     }
   else if(sparam==MGX_DB_PREFIX+"B_PAUSE")
      MGXDashboardPauseEntries();
   else if(sparam==MGX_DB_PREFIX+"B_RESUME")
      MGXDashboardRefuseAction("RESUME_ENTRIES");
   else if(sparam==MGX_DB_PREFIX+"B_CALL")
      MGXDashboardRefuseAction("CLOSE_ALL");
   else if(sparam==MGX_DB_PREFIX+"B_CWIN")
      MGXDashboardRefuseAction("CLOSE_WINNERS");
   else if(sparam==MGX_DB_PREFIX+"B_CLOS")
      MGXDashboardRefuseAction("CLOSE_LOSERS");
   MGXDashboardRefresh(true);
   return(true);
  }
//+------------------------------------------------------------------+
void MGXDashboardInit()
  {
   mgxDbCorner=(((int)InpDashboardCorner%4)+4)%4;
   mgxDbMinimized=false;
   MGXDashboardBuild();
   MGXDashboardRefresh(true);
   if(!EventSetMillisecondTimer(1000))
      Print("MGX: dashboard timer unavailable; dashboard refreshes on ticks only.");
  }
//+------------------------------------------------------------------+
void MGXDashboardDestroy()
  {
   EventKillTimer();
   ObjectsDeleteAll(0,MGX_DB_PREFIX);
   mgxDbActive=false;
  }
//+------------------------------------------------------------------+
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
   if(MGXDashboardHandleChartEvent(id,sparam))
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

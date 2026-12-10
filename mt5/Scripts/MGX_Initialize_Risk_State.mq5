//+------------------------------------------------------------------+
//| MGX one-time risk-state initializer                               |
//| Run manually only after reviewing the account and Magic Number.  |
//+------------------------------------------------------------------+
#property strict
#property script_show_inputs
#property version "1.00"

input ulong InpMagicNumber=63012026;
input double InpHistoricalPeakEquity=0.0; // Must be manually confirmed; set to current equity for a genuinely new account.
input bool InpInitialDailyLock=true; // Fail closed on bootstrap unless the operator explicitly clears it.
input bool InpInitialDrawdownLock=false; // Separate lifetime circuit breaker; normally unlocked on verified bootstrap.
input bool InpConfirmInitialState=false;
input string InpBootstrapApprovalPhrase="";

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

void OnStart()
  {
   string approval="MGX_INITIALIZE_RISK_STATE_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+
                   "_"+(string)InpMagicNumber+"_"+RiskScopeHash();
   if(!InpConfirmInitialState || InpBootstrapApprovalPhrase!=approval)
     {
      Print("MGX: initialization refused. Explicit confirmation and exact approval phrase are required.");
      return;
     }

   double equity=AccountInfoDouble(ACCOUNT_EQUITY);
   if(!MathIsValidNumber(equity) || equity<=0.0 ||
      !MathIsValidNumber(InpHistoricalPeakEquity) || InpHistoricalPeakEquity<equity ||
      AccountInfoInteger(ACCOUNT_LOGIN)<=0 || InpMagicNumber==0 ||
      AccountInfoInteger(ACCOUNT_MARGIN_MODE)!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING ||
      StringLen(AccountInfoString(ACCOUNT_SERVER))==0)
     {
      Print("MGX: initialization refused. Account identity, retail hedging mode or equity is invalid.");
      return;
     }

   string base="MGX_RiskState_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
               (string)InpMagicNumber+"_"+RiskScopeHash();
   string stateName=base+".csv";
   string lockName=base+".lock";
   string tempName=stateName+".tmp";
   int lockHandle=FileOpen(lockName,FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(lockHandle==INVALID_HANDLE)
     {
      Print("MGX: initialization refused. Risk-state lock is busy or unavailable.");
      return;
     }
   if(FileIsExist(stateName,FILE_COMMON))
     {
      FileClose(lockHandle);
      Print("MGX: initialization refused. A durable risk-state file already exists; it will never be overwritten.");
      return;
     }

   datetime brokerNow=TimeCurrent();
   if(brokerNow<=0)
     {
      FileClose(lockHandle);
      Print("MGX: initialization refused. Broker server time is unavailable.");
      return;
     }
   MqlDateTime dt;
   TimeToStruct(brokerNow,dt);
   int today=dt.year*10000+dt.mon*100+dt.day;
   string payload="MGX_RISK_STATE_V3|"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+
                  "|"+(string)InpMagicNumber+"|"+RiskScopeHash()+"|"+(string)today+"|"+
                  DoubleToString(equity,8)+"|"+DoubleToString(InpHistoricalPeakEquity,8)+"|"+
                  (InpInitialDailyLock ? "1" : "0")+"|"+
                  (InpInitialDrawdownLock ? "1" : "0");
   string checksum=RiskStateChecksum(payload);
   if(checksum=="")
     {
      FileClose(lockHandle);
      Print("MGX: initialization failed. SHA-256 generation failed.");
      return;
     }
   FileDelete(tempName,FILE_COMMON);
   int handle=FileOpen(tempName,FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_COMMON,'|');
   if(handle==INVALID_HANDLE)
     {
      FileClose(lockHandle);
      Print("MGX: initialization failed. Could not create temporary state file.");
      return;
     }
   uint written=FileWrite(handle,"MGX_RISK_STATE_V3",
                          (string)AccountInfoInteger(ACCOUNT_LOGIN),
                          (string)InpMagicNumber,RiskScopeHash(),(string)today,
                          DoubleToString(equity,8),DoubleToString(InpHistoricalPeakEquity,8),
                          InpInitialDailyLock ? "1" : "0",
                          InpInitialDrawdownLock ? "1" : "0",
                          checksum);
   FileFlush(handle);
   FileClose(handle);
   bool moved=(written>0 &&
               FileMove(tempName,FILE_COMMON,stateName,FILE_COMMON) &&
               FileIsExist(stateName,FILE_COMMON));
   FileClose(lockHandle);
   if(!moved)
     {
      Print("MGX: initialization failed. No existing risk-state file was overwritten.");
      return;
     }
   Print("MGX: durable risk-state initialized for account ",(string)AccountInfoInteger(ACCOUNT_LOGIN),
         " and Magic Number ",(string)InpMagicNumber,
         ". Historical peak set to the manually supplied value; verify it against prior account history.");
  }

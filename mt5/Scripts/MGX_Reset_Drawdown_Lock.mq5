//+------------------------------------------------------------------+
//| MGX operator-approved lifetime drawdown lock reset                |
//| Resets only the lifetime DD latch; preserves peak and daily state|
//+------------------------------------------------------------------+
#property strict
#property script_show_inputs
#property version "1.00"

input ulong InpMagicNumber=63012026;
input bool InpConfirmReset=false;
input bool InpConfirmAllEAsDetached=false;
input string InpApprovalPhrase="";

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
 
ulong LegacyRiskStateChecksum(const string payload)
  {
   ulong hash=2166136261;
   for(int i=0;i<StringLen(payload);i++)
      hash=(hash*16777619+(ulong)StringGetCharacter(payload,i))%4294967291;
   return(hash);
  }

bool FilesAreByteIdentical(const string firstName,const string secondName)
  {
   int first=FileOpen(firstName,FILE_READ|FILE_BIN|FILE_COMMON);
   if(first==INVALID_HANDLE)
      return(false);
   int second=FileOpen(secondName,FILE_READ|FILE_BIN|FILE_COMMON);
   if(second==INVALID_HANDLE)
     {
      FileClose(first);
      return(false);
     }
   long firstSize=(long)FileSize(first);
   long secondSize=(long)FileSize(second);
   if(firstSize<=0 || firstSize>1024 || firstSize!=secondSize)
     {
      FileClose(first);
      FileClose(second);
      return(false);
     }
   uchar firstBytes[];
   uchar secondBytes[];
   bool allocated=(ArrayResize(firstBytes,(int)firstSize)==(int)firstSize &&
                   ArrayResize(secondBytes,(int)secondSize)==(int)secondSize);
   if(!allocated)
     {
      FileClose(first);
      FileClose(second);
      return(false);
     }
   uint firstRead=FileReadArray(first,firstBytes,0,(uint)firstSize);
   uint secondRead=FileReadArray(second,secondBytes,0,(uint)secondSize);
   FileClose(first);
   FileClose(second);
   if(firstRead!=(uint)firstSize || secondRead!=(uint)secondSize)
      return(false);
   for(int i=0;i<(int)firstSize;i++)
      if(firstBytes[i]!=secondBytes[i])
         return(false);
   return(true);
  }

void OnStart()
  {
   string approval="MGX_RESET_DRAWDOWN_LOCK_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+
                   "_"+(string)InpMagicNumber+"_"+RiskScopeHash();
   if(!InpConfirmReset || !InpConfirmAllEAsDetached ||
      InpApprovalPhrase!=approval ||
      AccountInfoInteger(ACCOUNT_LOGIN)<=0 || InpMagicNumber==0 ||
      StringLen(AccountInfoString(ACCOUNT_SERVER))==0 ||
      StringLen(AccountInfoString(ACCOUNT_CURRENCY))==0 ||
      AccountInfoInteger(ACCOUNT_MARGIN_MODE)!=ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
     {
      Print("MGX: drawdown reset refused. Account identity, hedging mode, explicit confirmation or exact approval phrase is invalid.");
      return;
     }
   // The reset is permitted only on a flat account. Do not clear the lifetime
   // circuit breaker while any position or pending order can still add exposure.
   if(PositionsTotal()>0 || OrdersTotal()>0)
     {
      Print("MGX: drawdown reset refused. Close all account positions and pending orders before resetting the lifetime lock.");
      return;
     }

   string base="MGX_RiskState_"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+"_"+
               (string)InpMagicNumber+"_"+RiskScopeHash();
   string stateName=base+".csv";
   string lockName=base+".lock";
   string tempName=stateName+".reset.tmp";
   int lockHandle=FileOpen(lockName,FILE_READ|FILE_WRITE|FILE_BIN|FILE_COMMON);
   if(lockHandle==INVALID_HANDLE)
     {
      Print("MGX: drawdown reset refused. Risk-state lock is busy or unavailable.");
      return;
     }

   int handle=FileOpen(stateName,FILE_READ|FILE_CSV|FILE_ANSI|FILE_COMMON,'|');
   if(handle==INVALID_HANDLE || FileSize(handle)<=0 || FileSize(handle)>1024)
     {
      if(handle!=INVALID_HANDLE) FileClose(handle);
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. V2/V3 risk-state file is unavailable.");
      return;
     }

   string fields[];
   ArrayResize(fields,10);
   for(int i=0;i<10;i++)
      fields[i]=FileReadString(handle);
   bool exactRecord=FileIsEnding(handle);
   FileClose(handle);
   if(!exactRecord ||
      (fields[0]!="MGX_RISK_STATE_V2" && fields[0]!="MGX_RISK_STATE_V3") ||
      fields[1]!=(string)AccountInfoInteger(ACCOUNT_LOGIN) ||
      fields[2]!=(string)InpMagicNumber || fields[3]!=RiskScopeHash() ||
      (fields[7]!="0" && fields[7]!="1") || fields[8]!="1")
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. State format, scope or lock fields are invalid; migrate V1 state first.");
      return;
     }

   string payload=fields[0]+"|"+fields[1]+"|"+fields[2]+"|"+fields[3]+"|"+
                  fields[4]+"|"+fields[5]+"|"+fields[6]+"|"+fields[7]+"|"+fields[8];
   bool checksumValid=false;
   if(fields[0]=="MGX_RISK_STATE_V3")
     {
      string expectedChecksum=RiskStateChecksum(payload);
      checksumValid=(expectedChecksum!="" && fields[9]==expectedChecksum);
     }
   else
      checksumValid=(StringToInteger(fields[9])==(long)LegacyRiskStateChecksum(payload));
   if(!checksumValid)
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. Snapshot checksum mismatch.");
      return;
     }

   int day=(int)StringToInteger(fields[4]);
   double dayEquity=StringToDouble(fields[5]);
   double peak=StringToDouble(fields[6]);
   int year=day/10000;
   int month=(day/100)%100;
   int dayOfMonth=day%100;
   MqlDateTime parts;
   parts.year=year;
   parts.mon=month;
   parts.day=dayOfMonth;
   parts.hour=0;
   parts.min=0;
   parts.sec=0;
   datetime dayStamp=StructToTime(parts);
   MqlDateTime normalized;
   bool validDate=(day>=20000101 && day<=29991231 &&
                   month>=1 && month<=12 && dayOfMonth>=1 && dayOfMonth<=31 &&
                   dayStamp>0 && TimeToStruct(dayStamp,normalized) &&
                   normalized.year==year && normalized.mon==month &&
                   normalized.day==dayOfMonth);
   if(!validDate ||
      !MathIsValidNumber(dayEquity) || dayEquity<=0.0 ||
      !MathIsValidNumber(peak) || peak<=0.0)
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. Snapshot values are invalid.");
      return;
     }

   // Keep an immutable pre-reset copy before changing the durable snapshot.
   string backupName=stateName+".bak."+(string)TimeLocal();
   if(!FileCopy(stateName,FILE_COMMON,backupName,FILE_COMMON) ||
      !FileIsExist(backupName,FILE_COMMON) ||
      !FilesAreByteIdentical(stateName,backupName))
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. Pre-reset backup is missing, truncated or differs from the validated source.");
      return;
     }

   // Preserve the daily-loss latch and historical peak. Only clear the
   // lifetime drawdown circuit breaker after explicit operator approval.
   string newPayload="MGX_RISK_STATE_V3|"+fields[1]+"|"+fields[2]+"|"+fields[3]+"|"+
                     fields[4]+"|"+fields[5]+"|"+fields[6]+"|"+fields[7]+"|0";
   string newChecksum=RiskStateChecksum(newPayload);
   if(newChecksum=="")
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset refused. SHA-256 generation failed.");
      return;
     }
   FileDelete(tempName,FILE_COMMON);
   int out=FileOpen(tempName,FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_COMMON,'|');
   if(out==INVALID_HANDLE)
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset failed. Could not create temporary snapshot.");
      return;
     }
   uint written=FileWrite(out,"MGX_RISK_STATE_V3",fields[1],fields[2],fields[3],
                          fields[4],fields[5],fields[6],fields[7],"0",
                          newChecksum);
   FileFlush(out);
   FileClose(out);
   bool moved=(written>0 &&
               FileMove(tempName,FILE_COMMON,stateName,FILE_COMMON|FILE_REWRITE) &&
               FileIsExist(stateName,FILE_COMMON));
   if(!moved)
     {
      FileClose(lockHandle);
      Print("MGX: drawdown reset failed. Durable snapshot was not replaced.");
      return;
     }

   string ddKey="MGX_EA_"+RiskScopeHash()+"_DD_LOCK";
   bool cacheReset=(GlobalVariableSet(ddKey,0.0)!=0);
   FileClose(lockHandle);
   if(!cacheReset)
     {
      Print("MGX: durable snapshot reset, but terminal cache reset failed. Keep EA entries disabled and rerun this script.");
      return;
     }
   Print("MGX: lifetime drawdown lock reset by explicit operator approval. Daily lock and historical peak were preserved. Review current equity, broker state and all attached EA instances before resuming.");
  }
//+------------------------------------------------------------------+

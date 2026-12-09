//+------------------------------------------------------------------+
//| MGX durable local order lifecycle journal                         |
//| Append-only terminal-local CSV. No broker requests are issued.    |
//+------------------------------------------------------------------+
#ifndef MGX_ORDER_LIFECYCLE_MQH
#define MGX_ORDER_LIFECYCLE_MQH

struct MGXOrderJournalItem
  {
   string id;
   string state;
   string correlation;
   datetime signal_bar;
   double requested_volume;
   double filled_volume;
   double stop_loss;
   double take_profit;
   ulong order_ticket;
   ulong deal_ticket;
   uint retcode;
  };

class CMGXOrderLifecycle
  {
private:
   int m_sequence;
   string m_head_hash;
   bool m_healthy;
   bool m_locked;
   string m_file_name;
   string m_account;
   string m_server;
   string m_symbol;
   string m_timeframe;
   ulong m_magic;
   ENUM_TIMEFRAMES m_period;
   MGXOrderJournalItem m_items[];

   string HashJournalPayload(const string payload)
     {
      uchar data[];
      uchar key[];
      uchar digest[];
      int copied=StringToCharArray(payload,data,0,WHOLE_ARRAY,CP_UTF8);
      if(copied<=1 || ArrayResize(data,copied-1)<0)
         return("");
      ArrayResize(key,0);
      int encoded=CryptEncode(CRYPT_HASH_SHA256,data,key,digest);
      if(encoded!=32 || ArraySize(digest)!=32)
         return("");
      string result="";
      for(int i=0;i<32;i++)
         result+=StringFormat("%02X",(uint)digest[i]);
      return(result);
     }

   int FindIntent(const string id)
     {
      for(int i=0;i<ArraySize(m_items);i++)
         if(m_items[i].id==id)
            return(i);
      return(-1);
     }

   bool IsTerminal(const string state)
     {
      // A fill is not a close: the resulting position may still be open.
      // Keep FILLED unresolved until independently reconciled and CLOSED.
      return(state=="REJECTED_FINAL" || state=="CANCELLED_ZERO" ||
             state=="CLOSED");
     }

   void RefreshLock(void)
     {
      m_locked=false;
      for(int i=0;i<ArraySize(m_items);i++)
         if(!IsTerminal(m_items[i].state))
           {
            m_locked=true;
            return;
           }
     }

   bool IsAllowed(const string from,const string to)
     {
      if(from=="INTENT_RECORDED")
         return(to=="ACCEPTED_WORKING" || to=="PARTIALLY_FILLED" ||
                to=="FILLED" || to=="REJECTED_FINAL" ||
                to=="SUBMISSION_UNKNOWN" || to=="RECONCILIATION_MATCHED" ||
                to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="ACCEPTED_WORKING")
         return(to=="PARTIALLY_FILLED" || to=="FILLED" ||
                to=="CANCEL_PENDING" || to=="SUBMISSION_UNKNOWN" ||
                to=="RECONCILIATION_MATCHED" || to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="PARTIALLY_FILLED")
         return(to=="PARTIALLY_FILLED" || to=="FILLED" ||
                to=="CANCEL_PENDING" || to=="CANCELLED_PARTIAL" ||
                to=="SUBMISSION_UNKNOWN" || to=="RECONCILIATION_MATCHED" || to=="CONFLICT" ||
                to=="LOCKED_CORRUPT");
      if(from=="CANCEL_PENDING")
         return(to=="CANCELLED_ZERO" || to=="CANCELLED_PARTIAL" ||
                to=="PARTIALLY_FILLED" || to=="FILLED" ||
                to=="SUBMISSION_UNKNOWN" || to=="RECONCILIATION_MATCHED" ||
                to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="SUBMISSION_UNKNOWN")
         return(to=="RECONCILIATION_MATCHED" || to=="REJECTED_FINAL" ||
                to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="CANCELLED_PARTIAL")
         return(to=="CANCELLED_PARTIAL" || to=="FILLED" ||
                to=="CLOSED" || to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="RECONCILIATION_MATCHED" || from=="FILLED")
         return(to=="CLOSED" || to=="CONFLICT" || to=="LOCKED_CORRUPT");
      if(from=="CONFLICT")
         return(to=="LOCKED_CORRUPT");
      return(false);
     }

   bool ApplyLoaded(const string id,const string event,const string correlation,
                    const datetime signal_bar,const double requested,
                    const double filled,const double sl,const double tp,
                    const ulong order_ticket,const ulong deal_ticket,
                    const uint retcode)
     {
      if(event=="RECONCILIATION_NO_MATCH" ||
         event=="RECONCILIATION_HISTORY_UNAVAILABLE")
         return(FindIntent(id)>=0);
      if(event=="INTENT_RECORDED")
        {
         if(FindIntent(id)>=0 || requested<=0.0 || signal_bar<=0 ||
            sl<=0.0 || tp<=0.0)
            return(false);
         int n=ArraySize(m_items);
         if(ArrayResize(m_items,n+1)!=n+1)
            return(false);
         m_items[n].id=id;
         m_items[n].state=event;
         m_items[n].correlation=correlation;
         m_items[n].signal_bar=signal_bar;
         m_items[n].requested_volume=requested;
         m_items[n].filled_volume=0.0;
         m_items[n].stop_loss=sl;
         m_items[n].take_profit=tp;
         m_items[n].order_ticket=order_ticket;
         m_items[n].deal_ticket=deal_ticket;
         m_items[n].retcode=retcode;
         RefreshLock();
         return(true);
        }
      int index=FindIntent(id);
      if(index<0 || !IsAllowed(m_items[index].state,event))
         return(false);
      m_items[index].state=event;
      m_items[index].filled_volume=filled;
      m_items[index].order_ticket=order_ticket;
      m_items[index].deal_ticket=deal_ticket;
      m_items[index].retcode=retcode;
      RefreshLock();
      return(true);
     }

   bool AppendRecord(const string id,const string event,
                     const string correlation,const datetime signal_bar,
                     const double requested,const double filled,
                     const double sl,const double tp,const ulong order_ticket,
                     const ulong deal_ticket,const uint retcode)
     {
      if(!m_healthy)
         return(false);
      int handle=FileOpen(m_file_name,FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI,',');
      if(handle==INVALID_HANDLE)
        {
         m_healthy=false;
         m_locked=true;
         return(false);
        }
      FileSeek(handle,0,SEEK_END);
      string seq=(string)(m_sequence+1);
      string bar=(string)(long)signal_bar;
      string magic=(string)m_magic;
      string requestedText=DoubleToString(requested,8);
      string filledText=DoubleToString(filled,8);
      string slText=DoubleToString(sl,_Digits);
      string tpText=DoubleToString(tp,_Digits);
      string orderText=(string)order_ticket;
      string dealText=(string)deal_ticket;
      string retcodeText=(string)retcode;
      string timeText=(string)TimeCurrent();
      string payload=seq+"|"+id+"|"+event+"|"+m_account+"|"+m_server+"|"+
         m_symbol+"|"+m_timeframe+"|"+bar+"|"+magic+"|"+requestedText+"|"+
         filledText+"|"+slText+"|"+tpText+"|"+orderText+"|"+dealText+"|"+
         retcodeText+"|"+correlation+"|"+timeText+"|"+m_head_hash;
      string recordHash=HashJournalPayload(payload);
      if(recordHash=="")
        {
         FileClose(handle);
         m_healthy=false;
         m_locked=true;
         return(false);
        }
      ResetLastError();
      uint written=FileWrite(handle,seq,id,event,m_account,m_server,m_symbol,
         m_timeframe,bar,magic,requestedText,filledText,slText,tpText,
         orderText,dealText,retcodeText,correlation,timeText,m_head_hash,recordHash);
      FileFlush(handle);
      int error=GetLastError();
      FileClose(handle);
      if(written==0 || error!=0)
        {
         m_healthy=false;
         m_locked=true;
         return(false);
        }
      if(!ApplyLoaded(id,event,correlation,signal_bar,requested,filled,sl,tp,
                      order_ticket,deal_ticket,retcode))
        {
         m_healthy=false;
         m_locked=true;
         return(false);
        }
      m_sequence++;
      m_head_hash=recordHash;
      return(true);
     }

public:
   CMGXOrderLifecycle(void)
     {
      m_sequence=0;
      m_head_hash="GENESIS";
      m_healthy=false;
      m_locked=true;
      m_file_name="";
      m_account="";
      m_server="";
      m_symbol="";
      m_timeframe="";
      m_magic=0;
      m_period=PERIOD_CURRENT;
     }

   bool Open(const string account,const string server,const string symbol,
             const ENUM_TIMEFRAMES timeframe,const ulong magic)
     {
      m_account=account;
      m_server=server;
      m_symbol=symbol;
      m_period=timeframe;
      m_timeframe=EnumToString(timeframe);
      m_magic=magic;
      string safeSymbol=symbol;
      StringReplace(safeSymbol,"/","_");
      StringReplace(safeSymbol,"\\","_");
      m_file_name=StringFormat("MGX_ORDER_LIFECYCLE_%I64d_%I64u_%s_%d.csv",
                               (long)AccountInfoInteger(ACCOUNT_LOGIN),
                               magic,safeSymbol,(int)timeframe);
      int handle=FileOpen(m_file_name,FILE_READ|FILE_WRITE|FILE_CSV|FILE_ANSI,',');
      if(handle==INVALID_HANDLE)
        {
         m_healthy=false;
         m_locked=true;
         return(false);
        }
      if(FileSize(handle)>0)
        {
         FileSeek(handle,0,SEEK_SET);
         while(!FileIsEnding(handle))
           {
            string seq=FileReadString(handle);
            if(FileIsEnding(handle) && seq=="")
               break;
            string id=FileReadString(handle);
            string event=FileReadString(handle);
            string accountValue=FileReadString(handle);
            string serverValue=FileReadString(handle);
            string symbolValue=FileReadString(handle);
            string timeframeValue=FileReadString(handle);
            string barValue=FileReadString(handle);
            string magicValue=FileReadString(handle);
            string requestedValue=FileReadString(handle);
            string filledValue=FileReadString(handle);
            string slValue=FileReadString(handle);
            string tpValue=FileReadString(handle);
            string orderValue=FileReadString(handle);
            string dealValue=FileReadString(handle);
            string retcodeValue=FileReadString(handle);
            string correlation=FileReadString(handle);
            string timeValue=FileReadString(handle);
            string previousHash=FileReadString(handle);
            string savedHash=FileReadString(handle);
            int expected=m_sequence+1;
            string payload=seq+"|"+id+"|"+event+"|"+accountValue+"|"+serverValue+"|"+
               symbolValue+"|"+timeframeValue+"|"+barValue+"|"+magicValue+"|"+
               requestedValue+"|"+filledValue+"|"+slValue+"|"+tpValue+"|"+
               orderValue+"|"+dealValue+"|"+retcodeValue+"|"+correlation+"|"+
               timeValue+"|"+previousHash;
            string calculatedHash=HashJournalPayload(payload);
            bool fieldsValid=(id!="" && event!="" && accountValue==m_account &&
               serverValue==m_server && symbolValue==m_symbol &&
               timeframeValue==m_timeframe && magicValue==(string)m_magic &&
               barValue!="" && requestedValue!="" && filledValue!="" &&
               slValue!="" && tpValue!="" && orderValue!="" &&
               dealValue!="" && retcodeValue!="" && correlation!="" &&
               timeValue!="" && previousHash==m_head_hash &&
               savedHash!="" && calculatedHash!="" && calculatedHash==savedHash);
            if(seq!=(string)expected || !fieldsValid ||
               !ApplyLoaded(id,event,correlation,
                            (datetime)StringToInteger(barValue),
                            StringToDouble(requestedValue),
                            StringToDouble(filledValue),
                            StringToDouble(slValue),StringToDouble(tpValue),
                            (ulong)StringToInteger(orderValue),
                            (ulong)StringToInteger(dealValue),
                            (uint)StringToInteger(retcodeValue)))
              {
               FileClose(handle);
               m_healthy=false;
               m_locked=true;
               return(false);
              }
            m_sequence=expected;
            m_head_hash=savedHash;
           }
        }
      FileSeek(handle,0,SEEK_END);
      FileClose(handle);
      m_healthy=true;
      RefreshLock();
      return(true);
     }

   bool Healthy(void) const { return(m_healthy); }
   bool Locked(void) const { return(m_locked); }

   string CreateIntentId(const datetime bar_time)
     {
      return(StringFormat("%I64d-%I64u-%s-%d-%I64d-%I64u",
             (long)AccountInfoInteger(ACCOUNT_LOGIN),m_magic,m_symbol,
             (int)m_period,(long)bar_time,GetMicrosecondCount()));
     }

   bool RecordIntent(const string id,const string correlation,
                     const datetime bar_time,const double volume,
                     const double sl,const double tp)
     {
      if(id=="" || correlation=="" || volume<=0.0 || sl<=0.0 || tp<=0.0 ||
         bar_time<=0 || FindIntent(id)>=0 || m_locked)
         return(false);
      return(AppendRecord(id,"INTENT_RECORDED",correlation,bar_time,
                          volume,0.0,sl,tp,0,0,0));
     }

   bool Transition(const string id,const string event,const ulong order_ticket,
                   const ulong deal_ticket,const uint retcode)
     {
      int index=FindIntent(id);
      if(index<0 || !IsAllowed(m_items[index].state,event))
         return(false);
      return(AppendRecord(id,event,m_items[index].correlation,
                          m_items[index].signal_bar,
                          m_items[index].requested_volume,
                          m_items[index].filled_volume,
                          m_items[index].stop_loss,m_items[index].take_profit,
                          order_ticket,deal_ticket,retcode));
     }

   bool RecordFillProgress(const string id,const double cumulative,
                           const ulong order_ticket,const ulong deal_ticket)
     {
      int index=FindIntent(id);
      if(index<0 || !MathIsValidNumber(cumulative) || cumulative<=0.0 ||
         order_ticket==0 || deal_ticket==0)
         return(false);
      double requested=m_items[index].requested_volume;
      double previous=m_items[index].filled_volume;
      double tolerance=0.00000001;
      if(cumulative+tolerance<previous || cumulative>requested+tolerance)
         return(false);
      if(MathAbs(cumulative-previous)<=tolerance)
        {
         // An exact transaction replay must retain both broker identifiers.
         // Same volume with a different deal/order is conflicting evidence,
         // not an idempotent duplicate; fail closed and keep the intent locked.
         if(order_ticket!=m_items[index].order_ticket ||
            deal_ticket!=m_items[index].deal_ticket)
            return(false);
         return(true);
        }
      bool complete=(cumulative>=requested-tolerance);
      string event=complete ? "FILLED" :
                   (m_items[index].state=="CANCELLED_PARTIAL" ?
                    "CANCELLED_PARTIAL" : "PARTIALLY_FILLED");
      if(!IsAllowed(m_items[index].state,event))
         return(false);
      double persisted=complete ? requested : cumulative;
      return(AppendRecord(id,event,m_items[index].correlation,
                          m_items[index].signal_bar,requested,persisted,
                          m_items[index].stop_loss,m_items[index].take_profit,
                          order_ticket,deal_ticket,0));
     }

   double RequestedVolume(const string id)
     {
      int index=FindIntent(id);
      if(index<0)
         return(0.0);
      return(m_items[index].requested_volume);
     }

   string FindByOrderTicket(const ulong order_ticket)
     {
      if(order_ticket==0)
         return("");
      for(int i=ArraySize(m_items)-1;i>=0;i--)
         if(m_items[i].order_ticket==order_ticket &&
            !IsTerminal(m_items[i].state) &&
            m_items[i].state!="CANCELLED_PARTIAL")
            return(m_items[i].id);
      return("");
     }

   string UnresolvedCorrelation(void)
     {
      for(int i=ArraySize(m_items)-1;i>=0;i--)
         if(!IsTerminal(m_items[i].state))
            return(m_items[i].correlation);
      return("");
     }

   string FindByCorrelation(const string correlation)
     {
      for(int i=ArraySize(m_items)-1;i>=0;i--)
         if(m_items[i].correlation==correlation && !IsTerminal(m_items[i].state))
            return(m_items[i].id);
      return("");
     }

   bool RecordReconciliationEvidence(const string id,const bool history_available,
                                     const bool matched)
     {
      int index=FindIntent(id);
      if(index<0)
         return(false);
      string event=!history_available ? "RECONCILIATION_HISTORY_UNAVAILABLE" :
                   (matched ? "RECONCILIATION_MATCHED" : "RECONCILIATION_NO_MATCH");
      return(AppendRecord(id,event,m_items[index].correlation,
                          m_items[index].signal_bar,
                          m_items[index].requested_volume,
                          m_items[index].filled_volume,
                          m_items[index].stop_loss,m_items[index].take_profit,
                          0,0,0));
     }
  };

#endif

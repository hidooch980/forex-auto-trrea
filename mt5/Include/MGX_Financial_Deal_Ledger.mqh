//+------------------------------------------------------------------+
//| MGX account-scoped financial deal evidence ledger                 |
//| Local terminal CSV; no network, broker requests or order routing. |
//+------------------------------------------------------------------+
#ifndef MGX_FINANCIAL_DEAL_LEDGER_MQH
#define MGX_FINANCIAL_DEAL_LEDGER_MQH

class CMGXFinancialDealLedger
  {
private:
   string m_file_name;
   string m_account;
   string m_server;
   string m_currency;
   string m_head_hash;
   int m_sequence;
   bool m_healthy;

   string HashPayload(const string payload)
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
      string hash="";
      for(int i=0;i<32;i++)
         hash+=StringFormat("%02X",(uint)digest[i]);
      return(hash);
     }

   string DealPayload(const string sequence,const string account,
                      const string server,const string currency,
                      const string deal,const string order,
                      const string position,const string symbol,
                      const string magic,const string dealType,
                      const string entry,const string reason,
                      const string volume,const string price,
                      const string profit,const string commission,
                      const string swap,const string fee,
                      const string timeMsc,const string dealTime,
                      const string comment,const string previousHash)
     {
      return(sequence+"|"+account+"|"+server+"|"+currency+"|"+deal+"|"+
         order+"|"+position+"|"+symbol+"|"+magic+"|"+dealType+"|"+entry+"|"+
         reason+"|"+volume+"|"+price+"|"+profit+"|"+commission+"|"+swap+"|"+
         fee+"|"+timeMsc+"|"+dealTime+"|"+comment+"|"+previousHash);
     }

public:
   CMGXFinancialDealLedger(void)
     {
      m_file_name="";
      m_account="";
      m_server="";
      m_currency="";
      m_head_hash="GENESIS";
      m_sequence=0;
      m_healthy=false;
     }

   bool Open(const string account,const string server,const string currency)
     {
      if(account=="" || server=="" || currency=="")
         return(false);
      m_account=account;
      m_server=server;
      m_currency=currency;
      string safeServer=server;
      StringReplace(safeServer,"/","_");
      StringReplace(safeServer,"\\","_");
      StringReplace(safeServer,":","_");
      StringReplace(safeServer," ","_");
      m_file_name=StringFormat("MGX_FINANCIAL_DEALS_UTF8_%s_%s.csv",account,safeServer);
      int handle=FileOpen(m_file_name,FILE_READ|FILE_WRITE|FILE_CSV|FILE_UTF8,',');
      if(handle==INVALID_HANDLE)
         return(false);
      if(FileSize(handle)>0)
        {
         FileSeek(handle,0,SEEK_SET);
         string seenDeals[];
         while(!FileIsEnding(handle))
           {
            string sequence=FileReadString(handle);
            if(sequence=="")
               break;
            string savedAccount=FileReadString(handle);
            string savedServer=FileReadString(handle);
            string savedCurrency=FileReadString(handle);
            string deal=FileReadString(handle);
            string order=FileReadString(handle);
            string position=FileReadString(handle);
            string symbol=FileReadString(handle);
            string magic=FileReadString(handle);
            string dealType=FileReadString(handle);
            string entry=FileReadString(handle);
            string reason=FileReadString(handle);
            string volume=FileReadString(handle);
            string price=FileReadString(handle);
            string profit=FileReadString(handle);
            string commission=FileReadString(handle);
            string swap=FileReadString(handle);
            string fee=FileReadString(handle);
            string timeMsc=FileReadString(handle);
            string dealTime=FileReadString(handle);
            string comment=FileReadString(handle);
            string previousHash=FileReadString(handle);
            string savedHash=FileReadString(handle);
            for(int seen=0;seen<ArraySize(seenDeals);seen++)
               if(seenDeals[seen]==deal)
                 {
                  FileClose(handle);
                  m_healthy=false;
                  return(false);
                 }
            int seenCount=ArraySize(seenDeals);
            if(ArrayResize(seenDeals,seenCount+1)!=seenCount+1)
              {
               FileClose(handle);
               m_healthy=false;
               return(false);
              }
            seenDeals[seenCount]=deal;
            int expected=m_sequence+1;
            string payload=DealPayload(sequence,savedAccount,savedServer,
               savedCurrency,deal,order,position,symbol,magic,dealType,entry,
               reason,volume,price,profit,commission,swap,fee,timeMsc,
               dealTime,comment,previousHash);
            string calculated=HashPayload(payload);
            if(sequence!=(string)expected || savedAccount!=m_account ||
               savedServer!=m_server || savedCurrency!=m_currency ||
               deal=="" || timeMsc=="" || dealTime=="" ||
               previousHash!=m_head_hash || savedHash=="" ||
               calculated=="" || calculated!=savedHash)
              {
               FileClose(handle);
               m_healthy=false;
               return(false);
              }
            m_sequence=expected;
            m_head_hash=savedHash;
           }
        }
      FileSeek(handle,0,SEEK_END);
      FileClose(handle);
      m_healthy=true;
      return(true);
     }

   bool Healthy(void) const { return(m_healthy); }

   bool PersistSelectedDeal(const ulong dealTicket)
     {
      if(!m_healthy || dealTicket==0 || !HistoryDealSelect(dealTicket))
         return(false);
      long orderValue=HistoryDealGetInteger(dealTicket,DEAL_ORDER);
      long positionValue=HistoryDealGetInteger(dealTicket,DEAL_POSITION_ID);
      long magicValue=HistoryDealGetInteger(dealTicket,DEAL_MAGIC);
      long typeValue=HistoryDealGetInteger(dealTicket,DEAL_TYPE);
      long entryValue=HistoryDealGetInteger(dealTicket,DEAL_ENTRY);
      long reasonValue=HistoryDealGetInteger(dealTicket,DEAL_REASON);
      long timeMscValue=HistoryDealGetInteger(dealTicket,DEAL_TIME_MSC);
      long timeValue=HistoryDealGetInteger(dealTicket,DEAL_TIME);
      double volumeValue=HistoryDealGetDouble(dealTicket,DEAL_VOLUME);
      double priceValue=HistoryDealGetDouble(dealTicket,DEAL_PRICE);
      double profitValue=HistoryDealGetDouble(dealTicket,DEAL_PROFIT);
      double commissionValue=HistoryDealGetDouble(dealTicket,DEAL_COMMISSION);
      double swapValue=HistoryDealGetDouble(dealTicket,DEAL_SWAP);
      double feeValue=HistoryDealGetDouble(dealTicket,DEAL_FEE);
      string symbolValue=HistoryDealGetString(dealTicket,DEAL_SYMBOL);
      string commentValue=HistoryDealGetString(dealTicket,DEAL_COMMENT);
      if(timeMscValue<=0 || timeValue<=0 ||
         !MathIsValidNumber(volumeValue) || volumeValue<0.0 ||
         !MathIsValidNumber(priceValue) || !MathIsValidNumber(profitValue) ||
         !MathIsValidNumber(commissionValue) || !MathIsValidNumber(swapValue) ||
         !MathIsValidNumber(feeValue))
         return(false);

      string dealText=(string)dealTicket;
      string orderText=(string)orderValue;
      string positionText=(string)positionValue;
      string magicText=(string)magicValue;
      string typeText=(string)typeValue;
      string entryText=(string)entryValue;
      string reasonText=(string)reasonValue;
      string volumeText=DoubleToString(volumeValue,8);
      string priceText=DoubleToString(priceValue,16);
      string profitText=DoubleToString(profitValue,8);
      string commissionText=DoubleToString(commissionValue,8);
      string swapText=DoubleToString(swapValue,8);
      string feeText=DoubleToString(feeValue,8);
      string timeMscText=(string)timeMscValue;
      string timeText=(string)timeValue;

      int handle=FileOpen(m_file_name,FILE_READ|FILE_WRITE|FILE_CSV|FILE_UTF8,',');
      if(handle==INVALID_HANDLE)
         return(false);
      int sequence=0;
      string previousHash="GENESIS";
      bool found=false;
      bool identical=false;
      string seenDeals[];
      if(FileSize(handle)>0)
        {
         FileSeek(handle,0,SEEK_SET);
         while(!FileIsEnding(handle))
           {
            string savedSequence=FileReadString(handle);
            if(savedSequence=="")
               break;
            string savedAccount=FileReadString(handle);
            string savedServer=FileReadString(handle);
            string savedCurrency=FileReadString(handle);
            string savedDeal=FileReadString(handle);
            string savedOrder=FileReadString(handle);
            string savedPosition=FileReadString(handle);
            string savedSymbol=FileReadString(handle);
            string savedMagic=FileReadString(handle);
            string savedType=FileReadString(handle);
            string savedEntry=FileReadString(handle);
            string savedReason=FileReadString(handle);
            string savedVolume=FileReadString(handle);
            string savedPrice=FileReadString(handle);
            string savedProfit=FileReadString(handle);
            string savedCommission=FileReadString(handle);
            string savedSwap=FileReadString(handle);
            string savedFee=FileReadString(handle);
            string savedTimeMsc=FileReadString(handle);
            string savedTime=FileReadString(handle);
            string savedComment=FileReadString(handle);
            string savedPrevious=FileReadString(handle);
            string savedHash=FileReadString(handle);
            for(int seen=0;seen<ArraySize(seenDeals);seen++)
               if(seenDeals[seen]==savedDeal)
                 {
                  FileClose(handle);
                  m_healthy=false;
                  return(false);
                 }
            int seenCount=ArraySize(seenDeals);
            if(ArrayResize(seenDeals,seenCount+1)!=seenCount+1)
              {
               FileClose(handle);
               m_healthy=false;
               return(false);
              }
            seenDeals[seenCount]=savedDeal;
            int expected=sequence+1;
            string payload=DealPayload(savedSequence,savedAccount,savedServer,
               savedCurrency,savedDeal,savedOrder,savedPosition,savedSymbol,
               savedMagic,savedType,savedEntry,savedReason,savedVolume,
               savedPrice,savedProfit,savedCommission,savedSwap,savedFee,
               savedTimeMsc,savedTime,savedComment,savedPrevious);
            string calculated=HashPayload(payload);
            if(savedSequence!=(string)expected || savedAccount!=m_account ||
               savedServer!=m_server || savedCurrency!=m_currency ||
               savedDeal=="" || savedTimeMsc=="" || savedTime=="" ||
               savedPrevious!=previousHash || savedHash=="" ||
               calculated=="" || calculated!=savedHash)
              {
               FileClose(handle);
               m_healthy=false;
               return(false);
              }
            sequence=expected;
            previousHash=savedHash;
            if(savedDeal==dealText)
              {
               found=true;
               identical=(savedOrder==orderText && savedPosition==positionText &&
                  savedSymbol==symbolValue && savedMagic==magicText &&
                  savedType==typeText && savedEntry==entryText &&
                  savedReason==reasonText && savedVolume==volumeText &&
                  savedPrice==priceText && savedProfit==profitText &&
                  savedCommission==commissionText && savedSwap==swapText &&
                  savedFee==feeText && savedTimeMsc==timeMscText &&
                  savedTime==timeText && savedComment==commentValue);
              }
           }
        }
      if(found)
        {
         FileClose(handle);
         return(identical); // Exact replay only; conflicting ticket payload fails closed.
        }

      int nextSequence=sequence+1;
      string sequenceText=(string)nextSequence;
      string payload=DealPayload(sequenceText,m_account,m_server,m_currency,
         dealText,orderText,positionText,symbolValue,magicText,typeText,
         entryText,reasonText,volumeText,priceText,profitText,commissionText,
         swapText,feeText,timeMscText,timeText,commentValue,previousHash);
      string recordHash=HashPayload(payload);
      if(recordHash=="")
        {
         FileClose(handle);
         m_healthy=false;
         return(false);
        }
      FileSeek(handle,0,SEEK_END);
      ResetLastError();
      uint written=FileWrite(handle,sequenceText,m_account,m_server,m_currency,
         dealText,orderText,positionText,symbolValue,magicText,typeText,
         entryText,reasonText,volumeText,priceText,profitText,commissionText,
         swapText,feeText,timeMscText,timeText,commentValue,previousHash,recordHash);
      FileFlush(handle);
      int error=GetLastError();
      FileClose(handle);
      if(written==0 || error!=0)
        {
         m_healthy=false;
         return(false);
        }
      m_sequence=nextSequence;
      m_head_hash=recordHash;
      return(true);
     }
  };

#endif

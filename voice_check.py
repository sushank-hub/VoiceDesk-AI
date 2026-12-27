"""Check actual local Whisper on the supplied original synthetic call clips."""
import json,time
from pathlib import Path
from voicedesk.audio import transcribe
from voicedesk.catalog import ROOT,SAMPLES
def wer(reference,hypothesis):
 import re
 a=re.findall(r"[a-z0-9]+",reference.lower());b=re.findall(r"[a-z0-9]+",hypothesis.lower())
 row=list(range(len(b)+1))
 for i,x in enumerate(a,1):
  new=[i]
  for j,y in enumerate(b,1):new.append(min(row[j]+1,new[-1]+1,row[j-1]+(x!=y)))
  row=new
 return row[-1]/max(1,len(a))
if __name__=="__main__":
 rows=[]
 for name,f in SAMPLES.items():
  start=time.perf_counter()
  result=transcribe((ROOT/"data"/f["audio"]).read_bytes())
  rows.append({"sample":name,"actual_transcript":result["text"],"reference":f["reference_transcript"],"word_error_rate":wer(f["reference_transcript"],result["text"]),"seconds":round(time.perf_counter()-start,2)})
 out={"asr":"actual local Whisper, English synthetic voice clips","mean_wer":sum(r["word_error_rate"] for r in rows)/len(rows),"rows":rows}
 path=ROOT/"reports"/"live_asr.json";path.write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))

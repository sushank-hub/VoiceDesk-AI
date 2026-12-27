import json,tempfile
from voicedesk.catalog import ROOT,SAMPLES
from voicedesk.runtime import Runtime
def benchmark():
 cases=[]
 with tempfile.TemporaryDirectory() as d:
  rt=Runtime(d)
  for name,f in SAMPLES.items():
   n=len(rt.records());s=rt.start(f["employee_id"],f["reference_transcript"])
   if s["status"]=="AWAITING_CLARIFY":s=rt.reply(s["run_id"],{"kind":"clarify","text":"I am not sure","source":"confirmed_text"})
   if s["status"]=="AWAITING_OUTCOME":s=rt.reply(s["run_id"],{"kind":"outcome","outcome":"resolved" if name=="login_fixed" else "not_resolved"})
   actual=s.get("report",{}).get("disposition",s["status"]);no_write=len(rt.records())==n
   cases.append({"sample":name,"expected":f["expected_disposition"],"actual":actual,"passed":actual==f["expected_disposition"] and no_write,"preapproval_unchanged":no_write})
   if s["status"]=="AWAITING_APPROVAL":
    s=rt.approve(s["run_id"],"approve",s["report_hash"]);assert len(rt.records())==n+1
  for fault in ["transient","permanent"]:
   n=len(rt.records());s=rt.start("E1001","My VPN drops.",fault=fault)
   before=len(rt.records())==n;actual=s["report"]["disposition"]
   cases.append({"sample":fault,"expected":"ESCALATE","actual":actual,"attempts":s["attempts"],"passed":actual=="ESCALATE" and before,"preapproval_unchanged":before})
   rt.approve(s["run_id"],"reject",s["report_hash"]);assert len(rt.records())==n
 return {"mode":"offline reference transcripts, rule-based agents, simulated caller/operator decisions","scenarios":len(cases),"passed":sum(c["passed"] for c in cases),"preapproval_writes":sum(not c["preapproval_unchanged"] for c in cases),"cases":cases,"limitations":"Not live ASR/LLM accuracy, latency, or real IT service desk outcomes."}
if __name__=="__main__":
 result=benchmark();(ROOT/"reports"/"offline_benchmark.json").write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))

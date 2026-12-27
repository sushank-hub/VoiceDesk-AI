from contextlib import closing
from typing import TypedDict
from pathlib import Path
import json,sqlite3,re
from langchain_core.tools import tool
from langgraph.graph import StateGraph,START,END
from langgraph.types import interrupt
from .catalog import lookup_employee,offline_intent,service,hash_report,clean_text,INJECTION
from .llm import classify,plan,qa,chat,ModelFailure

class State(TypedDict,total=False):
 run_id:str
 employee_id:str
 mode:str
 model:str
 input_source:str
 turns:list
 employee:dict
 classification:dict
 service:dict
 handling:dict
 clarification_count:int
 outcome_count:int
 outcome:str
 attempts:int
 retry_count:int
 fault:str
 qa:dict
 report:dict
 report_hash:str
 trace:list
 status:str
 approval:dict
 record:dict

def build(cp,folder,call=chat):
 root=Path(folder)
 @tool
 def check_directory(employee_id:str)->dict:
  """Look up the active flag of a fictional employee ID; not real authentication."""
  return lookup_employee(employee_id)
 @tool
 def classify_issue(text:str,mode:str,model:str)->dict:
  """Classify confirmed transcript and return verbatim evidence."""
  if mode=="live":
   return {**classify(model,text,call),"source":"LIVE_INTAKE_AGENT"}
  return {**offline_intent(text),"source":"OFFLINE_KEYWORD_RULE"}
 @tool
 def read_service_status(intent:str)->dict:
  """Read the fictional local status and approved support guidance."""
  return service(intent)
 @tool
 def choose_handling(info:dict,mode:str,model:str)->dict:
  """Choose escalation or an allowlisted troubleshooting sequence."""
  if info["status"]!="ONLINE":return {"action":"escalate","step_ids":[],"reason":"Service unavailable, unknown, or requires specialist.","source":"HARD_POLICY"}
  if mode=="live":return plan(model,info,call)
  return {"action":"troubleshoot","step_ids":[s["id"] for s in info["steps"]],"reason":"Approved guidance available.","source":"OFFLINE_RULE"}
 @tool
 def review_case(info:dict,mode:str,model:str)->dict:
  """Review confirmed outcome, can request escalation but never fabricate resolution."""
  if mode=="live":return qa(model,info,call)
  return {"decision":"confirm","rationale":"Offline decision based on caller confirmation and hard routing.","source":"OFFLINE_RULE"}
 @tool
 def record_approved_case(run_id:str,report:dict,approved_hash:str)->dict:
  """Atomically record an approved local resolution or sandbox escalation ticket."""
  if not re.fullmatch(r"[a-f0-9]{12}",run_id) or hash_report(report)!=approved_hash:raise ValueError("Invalid approval hash")
  if report["disposition"] not in {"ESCALATE","RESOLVED"}:raise ValueError("Invalid disposition")
  if report["disposition"]=="RESOLVED" and report["caller_outcome"]!="resolved":raise ValueError("Resolution not confirmed")
  row={"run_id":run_id,"case_id":("INC-" if report["disposition"]=="ESCALATE" else "CALL-")+run_id.upper(),"disposition":report["disposition"],"queue":report["service"]["queue"],"approved_hash":approved_hash,"report":report,"scope":"local sandbox"}
  with closing(sqlite3.connect(root/"cases.sqlite")) as db, db:
   db.execute("CREATE TABLE IF NOT EXISTS cases(run_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
   db.execute("BEGIN IMMEDIATE")
   old=db.execute("SELECT body FROM cases WHERE run_id=?",(run_id,)).fetchone()
   if old:
    if json.loads(old[0])!=row:raise ValueError("Record mismatch")
   else:db.execute("INSERT INTO cases VALUES(?,?)",(run_id,json.dumps(row,sort_keys=True)))
  return row
 def event(s,node,message,**kw):return {"trace":[*s.get("trace",[]),{"node":node,"message":message}],**kw}
 def directory(s):
  e=check_directory.invoke({"employee_id":s["employee_id"]})
  return event(s,"directory","Active fictional ID found." if e["active"] else "No active fictional ID; stop.",employee=e,status="VERIFIED" if e["active"] else "UNVERIFIED")
 def route_directory(s):return "intake" if s["employee"]["active"] else END
 def intake(s):
  text=" ".join(t["text"] for t in s["turns"])
  tries=s.get("retry_count",0)+1;total=s.get("attempts",0)+1
  try:
   if s["fault"]=="permanent" or (s["fault"]=="transient" and total==1):raise ModelFailure("Simulated model failure")
   if INJECTION.search(text):
    c={"intent":"OTHER","evidence":"","flag":"instruction-like input","source":"DETERMINISTIC_SAFETY_RULE"}
   else:c=classify_issue.invoke({"text":text,"mode":s["mode"],"model":s["model"]})
  except (ModelFailure,ValueError):
   if tries<3:return event(s,"retry",f"Intake failed attempt {tries}/3; retry.",retry_count=tries,attempts=total)
   c={"intent":"OTHER","evidence":"","flag":"classification failed after retries","source":"FAILED_INTAKE"}
  return event(s,"intake",f"Intent={c['intent']}; source={c['source']}.",classification=c,retry_count=0,attempts=total)
 def route_intake(s):
  if s["retry_count"]:return "intake"
  c=s["classification"]
  if c["intent"]=="OTHER" and not s["clarification_count"] and c["source"] not in {"FAILED_INTAKE","DETERMINISTIC_SAFETY_RULE"}:return "clarify"
  return "handling"
 def clarify(s):
  answer=interrupt({"kind":"clarify","message":"Which single issue do you need help with: VPN, sign-in, or printer? If you are unsure, say so."})
  if not isinstance(answer,dict) or answer.get("kind")!="clarify":raise ValueError("Invalid clarification")
  msg=clean_text(answer.get("text",""))
  source=answer.get("source","confirmed_text")
  if source not in {"confirmed_text","confirmed_asr"}:raise ValueError("Invalid transcript source")
  return event(s,"clarify","Caller clarification recorded.",turns=[*s["turns"],{"text":msg,"source":source}],clarification_count=1)
 def handling(s):
  info=read_service_status.invoke({"intent":s["classification"]["intent"]})
  try:h=choose_handling.invoke({"info":info,"mode":s["mode"],"model":s["model"]})
  except (ModelFailure,ValueError):
   h={"action":"escalate","step_ids":[],"reason":"Handling agent unavailable or malformed; specialist review required.","source":"FAILED_HANDLING"}
  if info["status"]!="ONLINE":h={"action":"escalate","step_ids":[],"reason":"Hard status rule requires specialist review.","source":"HARD_POLICY"}
  steps=[next(t for t in info["steps"] if t["id"]==i)["text"] for i in h["step_ids"]] if h["action"]=="troubleshoot" else []
  h={**h,"steps":steps}
  return event(s,"handling",f"{info['status']}: {h['action']}.",service=info,handling=h,outcome="not_attempted")
 def route_handling(s):return "outcome" if s["handling"]["action"]=="troubleshoot" else "review"
 def outcome(s):
  msg=" ".join(s["handling"]["steps"])+" Did these steps resolve your issue?"
  answer=interrupt({"kind":"outcome","message":msg,"allowed":["resolved","not_resolved","unsure"]})
  if not isinstance(answer,dict) or answer.get("kind")!="outcome" or answer.get("outcome") not in {"resolved","not_resolved","unsure"}:raise ValueError("Invalid caller outcome")
  note=clean_text(answer["note"]) if answer.get("note") else ""
  return event(s,"caller_outcome",f"Caller confirmed {answer['outcome']}.",outcome=answer["outcome"],outcome_count=s["outcome_count"]+1,turns=[*s["turns"],{"text":note or answer["outcome"],"source":"caller_outcome"}])
 def route_outcome(s):return "outcome" if s["outcome"]=="unsure" and s["outcome_count"]<2 else "review"
 def assess(s):
  result="RESOLVED" if s["handling"]["action"]=="troubleshoot" and s["outcome"]=="resolved" else "ESCALATE"
  evidence={"intent":s["classification"],"service":s["service"],"handling":s["handling"],"outcome":s["outcome"],"initial_disposition":result}
  try:q=review_case.invoke({"info":evidence,"mode":s["mode"],"model":s["model"]})
  except (ModelFailure,ValueError):q={"decision":"escalate","rationale":"Quality reviewer unavailable; conservative escalation.","source":"FAILED_QA"}
  if q["decision"]=="escalate":result="ESCALATE"
  report={"employee":s["employee"],"mode":s["mode"],"model":s["model"] if s["mode"]=="live" else None,"input_source":s["input_source"],
   "confirmed_turns":s["turns"],"classification":s["classification"],"service":s["service"],"handling":s["handling"],"caller_outcome":s["outcome"],"quality_review":q,"disposition":result,"scope":"fictional service desk; no real reset, repair or ticket creation"}
  return event(s,"review",f"Proposed disposition: {result}.",qa=q,report=report,report_hash=hash_report(report),status="ASSESSED")
 def approval(s):
  answer=interrupt({"kind":"approval","report_hash":s["report_hash"],"disposition":s["report"]["disposition"],"message":"Review the proposed case and approve recording it to the local sandbox, or reject."})
  if not isinstance(answer,dict) or answer.get("decision") not in {"approve","reject"} or answer.get("report_hash")!=s["report_hash"]:raise ValueError("Invalid approval")
  return event(s,"approval",f"Operator decision: {answer['decision']}.",approval=answer,status="APPROVED" if answer["decision"]=="approve" else "REJECTED")
 def route_approval(s):return "record" if s["status"]=="APPROVED" else END
 def record(s):
  if s["approval"]["decision"]!="approve" or s["approval"]["report_hash"]!=hash_report(s["report"]):raise ValueError("No valid approval")
  row=record_approved_case.invoke({"run_id":s["run_id"],"report":s["report"],"approved_hash":s["report_hash"]})
  return event(s,"record",f"Recorded {row['case_id']} in local sandbox.",record=row,status="RECORDED")
 g=StateGraph(State)
 for name,node in [("directory",directory),("intake",intake),("clarify",clarify),("handling",handling),("outcome",outcome),("review",assess),("approval",approval),("record",record)]:g.add_node(name,node)
 g.add_edge(START,"directory");g.add_conditional_edges("directory",route_directory,{"intake":"intake",END:END})
 g.add_conditional_edges("intake",route_intake,{"intake":"intake","clarify":"clarify","handling":"handling"})
 g.add_edge("clarify","intake");g.add_conditional_edges("handling",route_handling,{"outcome":"outcome","review":"review"})
 g.add_conditional_edges("outcome",route_outcome,{"outcome":"outcome","review":"review"})
 g.add_edge("review","approval");g.add_conditional_edges("approval",route_approval,{"record":"record",END:END});g.add_edge("record",END)
 return g.compile(checkpointer=cp)

from pathlib import Path
import re,sqlite3,json
from contextlib import contextmanager
from uuid import uuid4
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langchain_core.tools import tool
from .audio import transcribe
from .catalog import clean_text
from .llm import model_name,chat
from .workflow import build
from contextlib import closing
@tool
def recognize_speech(wav_path:str)->dict:
 """Transcribe a local short PCM WAV using the installed offline Whisper model."""
 return transcribe(Path(wav_path).read_bytes())
class Runtime:
 def __init__(self,folder,call=chat):
  self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True)
  self.cp=self.folder/"checkpoints.sqlite";self.cases=self.folder/"cases.sqlite";self.call=call
 @staticmethod
 def config(rid):
  if not re.fullmatch(r"[a-f0-9]{12}",rid):raise ValueError("Invalid run ID")
  return {"configurable":{"thread_id":rid},"recursion_limit":40}
 @contextmanager
 def graph(self):
  with SqliteSaver.from_conn_string(str(self.cp)) as cp:yield build(cp,self.folder,self.call)
 def read(self,g,rid):
  snap=g.get_state(self.config(rid));s=dict(snap.values)
  s["pending"]=[i.value for t in snap.tasks for i in t.interrupts];s["next_nodes"]=list(snap.next)
  if s["pending"]:s["status"]="AWAITING_"+s["pending"][0]["kind"].upper()
  return s
 def get(self,rid):
  with self.graph() as g:return self.read(g,rid)
 def runs(self):
  if not self.cp.exists():return []
  with SqliteSaver.from_conn_string(str(self.cp)) as cp:return sorted({i.config["configurable"]["thread_id"] for i in cp.list(None)})
 def records(self):
  if not self.cases.exists():return []
  with closing(sqlite3.connect(self.cases)) as db, db:return [json.loads(row[0]) for row in db.execute("SELECT body FROM cases ORDER BY rowid DESC")]
 def start(self,employee_id,text,mode="offline",source="confirmed_text",model=None,fault="none"):
  if mode not in {"offline","live"} or fault not in {"none","transient","permanent"} or source not in {"confirmed_text","confirmed_asr"} or not re.fullmatch(r"E[0-9]{4}",employee_id):raise ValueError("Invalid configuration")
  rid=uuid4().hex[:12];state={"run_id":rid,"employee_id":employee_id,"mode":mode,"model":model or model_name(),"input_source":source,
   "turns":[{"text":clean_text(text),"source":source}],"clarification_count":0,"outcome_count":0,"retry_count":0,"attempts":0,"fault":fault,"trace":[],"status":"STARTED"}
  with self.graph() as g:g.invoke(state,self.config(rid));return self.read(g,rid)
 def reply(self,rid,answer):
  with self.graph() as g:
   s=self.read(g,rid)
   if not s["pending"] or s["pending"][0]["kind"] not in {"clarify","outcome"} or answer.get("kind")!=s["pending"][0]["kind"]:raise ValueError("No matching caller response pending")
   if answer["kind"]=="clarify":clean_text(answer.get("text",""))
   if answer["kind"]=="outcome" and answer.get("outcome") not in {"resolved","not_resolved","unsure"}:raise ValueError("Invalid outcome")
   g.invoke(Command(resume=answer),self.config(rid));return self.read(g,rid)
 def approve(self,rid,decision,report_hash):
  with self.graph() as g:
   s=self.read(g,rid)
   if s.get("status")!="AWAITING_APPROVAL" or decision not in {"approve","reject"} or s["report_hash"]!=report_hash:raise ValueError("No matching approval pending")
   g.invoke(Command(resume={"decision":decision,"report_hash":report_hash}),self.config(rid));return self.read(g,rid)
 def resume(self,rid):
  with self.graph() as g:
   s=self.read(g,rid)
   if s.get("next_nodes") and not s["pending"]:g.invoke(None,self.config(rid))
   return self.read(g,rid)

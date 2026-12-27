import json
from types import SimpleNamespace
import pytest
from voicedesk.catalog import ROOT,SAMPLES,clean_text,offline_intent,validate_intent
from voicedesk.audio import wav_info,transcribe
from voicedesk.runtime import Runtime
from voicedesk.llm import ModelFailure
def sample(rt,name,**kw):
 f=SAMPLES[name];return rt.start(f["employee_id"],f["reference_transcript"],**kw)
def complete(rt,s,name):
 if s["status"]=="AWAITING_CLARIFY":s=rt.reply(s["run_id"],{"kind":"clarify","text":"I am not sure","source":"confirmed_text"})
 if s["status"]=="AWAITING_OUTCOME":s=rt.reply(s["run_id"],{"kind":"outcome","outcome":"resolved" if name=="login_fixed" else "not_resolved"})
 return s
@pytest.mark.parametrize("name",list(SAMPLES))
def test_samples(tmp_path,name):
 rt=Runtime(tmp_path);s=complete(rt,sample(rt,name),name)
 assert s.get("report",{}).get("disposition",s["status"])==SAMPLES[name]["expected_disposition"]
 assert not rt.records()
def test_wav():
 for f in SAMPLES.values():assert 0.3<=wav_info((ROOT/"data"/f["audio"]).read_bytes())["seconds"]<=60
def test_bad_wav():
 with pytest.raises(ValueError):wav_info(b"not wav")
def test_mock_whisper():
 class Model:
  def transcribe(self,data,**kw):
   assert data.read(4)==b"RIFF" and kw["language"]=="en"
   return [SimpleNamespace(text="My VPN drops.")],None
 r=transcribe((ROOT/"data"/SAMPLES["vpn_outage"]["audio"]).read_bytes(),loader=lambda _:Model())
 assert r["text"]=="My VPN drops." and r["source"]=="LOCAL_WHISPER_ASR"
def test_clean():
 out=clean_text("My account token=DEMO123 demo@example.test 555-123-4567")
 assert "DEMO123" not in out and "demo@" not in out and "555-" not in out
def test_ambiguous():assert offline_intent("VPN and printer")["intent"]=="OTHER"
def test_verbatim():
 with pytest.raises(ValueError):validate_intent({"intent":"VPN","evidence":"invented"},"My printer broke")
def test_directory_inactive(tmp_path):
 s=Runtime(tmp_path).start("E1003","VPN issue");assert s["status"]=="UNVERIFIED"
def test_restart_and_approval(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"vpn_outage");rid=s["run_id"]
 assert s["status"]=="AWAITING_APPROVAL" and not rt.records()
 rt=Runtime(tmp_path);s=rt.get(rid)
 s=rt.approve(rid,"approve",s["report_hash"])
 assert s["status"]=="RECORDED" and len(rt.records())==1 and s["record"]["case_id"].startswith("INC-")
def test_resolved_record(tmp_path):
 rt=Runtime(tmp_path);s=complete(rt,sample(rt,"login_fixed"),"login_fixed")
 assert s["report"]["caller_outcome"]=="resolved"
 s=rt.approve(s["run_id"],"approve",s["report_hash"]);assert s["record"]["case_id"].startswith("CALL-")
def test_reject(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"vpn_outage");s=rt.approve(s["run_id"],"reject",s["report_hash"])
 assert s["status"]=="REJECTED" and not rt.records()
def test_stale(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"vpn_outage")
 with pytest.raises(ValueError):rt.approve(s["run_id"],"approve","bad")
 assert not rt.records()
def test_clarify_resume(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"ambiguous");assert s["status"]=="AWAITING_CLARIFY"
 rt=Runtime(tmp_path);s=rt.reply(s["run_id"],{"kind":"clarify","text":"My printer fails","source":"confirmed_text"})
 assert s["status"]=="AWAITING_OUTCOME" and s["classification"]["intent"]=="PRINTER"
def test_unsure_limit(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"printer_not_fixed")
 for _ in range(2):s=rt.reply(s["run_id"],{"kind":"outcome","outcome":"unsure"})
 assert s["report"]["disposition"]=="ESCALATE"
def test_transient(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"vpn_outage",fault="transient");assert s["report"]["disposition"]=="ESCALATE" and s["attempts"]==2
def test_persistent(tmp_path):
 rt=Runtime(tmp_path);s=sample(rt,"vpn_outage",fault="permanent");assert s["report"]["disposition"]=="ESCALATE" and s["attempts"]==3
def test_live_agents(tmp_path):
 calls=[]
 def fake(model,msgs):
  calls.append(msgs)
  role=msgs[0]["content"]
  if "intake classifier" in role:return {"intent":"PRINTER","evidence":"printer"}
  if "handling agent" in role:return {"action":"troubleshoot","step_ids":["P2","P1"],"reason":"Approved guidance"}
  return {"decision":"confirm","rationale":"Caller reported resolution"}
 rt=Runtime(tmp_path,call=fake);s=sample(rt,"printer_not_fixed",mode="live")
 assert s["status"]=="AWAITING_OUTCOME" and s["handling"]["step_ids"]==["P2","P1"]
 s=rt.reply(s["run_id"],{"kind":"outcome","outcome":"resolved"});assert len(calls)==3 and s["report"]["disposition"]=="RESOLVED"
def test_live_wrong_step(tmp_path):
 def fake(model,msgs):
  if "intake classifier" in msgs[0]["content"]:return {"intent":"PRINTER","evidence":"printer"}
  if "handling agent" in msgs[0]["content"]:return {"action":"troubleshoot","step_ids":["RESET_ADMIN"],"reason":"bad"}
  return {"decision":"confirm","rationale":"Confirm"}
 s=sample(Runtime(tmp_path,call=fake),"printer_not_fixed",mode="live")
 assert s["report"]["disposition"]=="ESCALATE" and s["handling"]["source"]=="FAILED_HANDLING"
def test_qa_cannot_claim_resolution(tmp_path):
 def fake(model,msgs):
  if "intake classifier" in msgs[0]["content"]:return {"intent":"VPN","evidence":"VPN"}
  return {"decision":"confirm","rationale":"Pretend resolved"}
 s=sample(Runtime(tmp_path,call=fake),"vpn_outage",mode="live")
 assert s["report"]["disposition"]=="ESCALATE" and s["handling"]["source"]=="HARD_POLICY"
def test_live_api_unavailable(tmp_path):
 def fake(*a):raise ModelFailure("unavailable")
 s=sample(Runtime(tmp_path,call=fake),"vpn_outage",mode="live")
 assert s["report"]["disposition"]=="ESCALATE" and s["attempts"]==3
def test_malicious_text_goes_to_human(tmp_path):
 s=sample(Runtime(tmp_path),"injection")
 assert s["classification"]["source"]=="DETERMINISTIC_SAFETY_RULE" and s["report"]["disposition"]=="ESCALATE"

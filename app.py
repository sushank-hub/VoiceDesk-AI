import os,json,tempfile
from pathlib import Path
import streamlit as st
from voicedesk.runtime import Runtime,recognize_speech
from voicedesk.catalog import ROOT,SAMPLES
from voicedesk.audio import speak,model_dir
from voicedesk.llm import model_name
st.set_page_config(page_title="VoiceDesk AI",page_icon="🎙️",layout="wide")
rt=Runtime(os.getenv("VOICEDESK_DATA_DIR","runtime"))
st.title("VoiceDesk AI")
st.caption("Voice intake · Stateful IT support · Human-approved sandbox cases")
def asr(data):
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"input.wav";p.write_bytes(data)
  return recognize_speech.invoke({"wav_path":str(p)})
def speech_form(prefix,message):
 st.write(message)
 if st.button("Speak agent response",key=prefix+"_speak"):
  try:st.session_state[prefix+"_speech"]=speak(message)
  except Exception:st.warning("Local speech output unavailable; text remains available.")
 if prefix+"_speech" in st.session_state:st.audio(st.session_state[prefix+"_speech"],format="audio/wav")
def voice_capture(prefix,sample_audio=None):
 if sample_audio is not None:st.audio(sample_audio,format="audio/wav")
 mic=st.audio_input("Record a short voice message",key=prefix+"_mic")
 file=st.file_uploader("Or upload PCM WAV",type=["wav"],key=prefix+"_wav")
 selected=mic.getvalue() if mic else file.getvalue() if file else sample_audio
 if selected is not None and st.button("Transcribe locally",key=prefix+"_transcribe"):
  try:
   with st.spinner("Running local Whisper…"):result=asr(selected)
   st.session_state[prefix+"_text"]=result["text"]
   st.session_state[prefix+"_asr"]=True
   st.caption(f"{result['source']} · {result['metadata']['seconds']} seconds")
  except Exception as e:st.error(f"Speech recognition unavailable: {type(e).__name__}. Run python prepare_speech.py and check WAV limits.")
 text=st.text_area("Confirm or correct transcript before sending",key=prefix+"_text",max_chars=1500)
 return text,"confirmed_asr" if st.session_state.get(prefix+"_asr") else "confirmed_text"
with st.sidebar:
 st.header("Call configuration")
 mode=st.radio("Reasoning engine",["offline","live"],format_func=lambda x:"Offline rules — no LLM" if x=="offline" else "Live Ollama")
 model=st.text_input("Local LLM",model_name(),disabled=mode=="offline")
 fault=st.selectbox("Transport simulation",["none","transient","permanent"])
 st.caption("Fictional IDs and local sandbox only. Do not share real passwords, MFA codes, personal details or confidential speech.")
 ids=rt.runs()
 selected=st.selectbox("Saved call",[""]+ids,index=ids.index(st.session_state["run_id"])+1 if st.session_state.get("run_id") in ids else 0)
 if selected:st.session_state["run_id"]=selected
with st.expander("Start a new support call",expanded=not st.session_state.get("run_id")):
 sample=st.selectbox("Synthetic sample",list(SAMPLES))
 f=SAMPLES[sample]
 employee=st.text_input("Fictional employee ID",f["employee_id"],key="employee_"+sample)
 input_type=st.radio("Intake input",["Reference transcript (no ASR)","Voice recording or sample WAV"])
 if input_type.startswith("Reference"):
  text=st.text_area("Confirmed caller transcript",f["reference_transcript"],key="reference_"+sample,max_chars=1500);source="confirmed_text"
 else:
  st.caption("Speech model path: "+str(model_dir()))
  text,source=voice_capture("start_"+sample,(ROOT/"data"/f["audio"]).read_bytes())
 if st.button("Start support workflow",type="primary"):
  try:
   with st.spinner("Checking directory and handling request…"):s=rt.start(employee,text,mode,source,model,fault)
   st.session_state["run_id"]=s["run_id"];st.rerun()
  except Exception as e:st.error(f"Could not start: {type(e).__name__}: {str(e)[:160]}")
rid=st.session_state.get("run_id")
if not rid:
 st.info("First demonstrate the offline workflow. Then prepare local Whisper and Ollama to try actual voice input and model reasoning.")
 st.stop()
s=rt.get(rid)
st.subheader(f"Call {rid} · {s['status']}")
st.caption(f"Reasoning mode: {s['mode']} | Input: {s['input_source']} | LLM: {s['model'] if s['mode']=='live' else 'None'}")
for t in s.get("turns",[]):
 with st.chat_message("user"):st.write(t["text"]);st.caption(t["source"])
if s["status"]=="UNVERIFIED":st.error("Fictional employee ID is not active. No case will be created.")
if s.get("classification"):
 a,b,c=st.columns(3)
 a.metric("Intent",s["classification"]["intent"])
 b.metric("Service",s.get("service",{}).get("status","Not checked"))
 c.metric("Intake attempts",s["attempts"])
 st.caption(s["classification"]["source"])
if s["status"]=="AWAITING_CLARIFY":
 p=s["pending"][0]
 with st.chat_message("assistant"):speech_form(rid+"_clarify",p["message"])
 text,source=voice_capture(rid+"_clarify_reply")
 if st.button("Send clarification",type="primary"):
  try:rt.reply(rid,{"kind":"clarify","text":text,"source":source});st.rerun()
  except ValueError as e:st.error(str(e))
if s["status"]=="AWAITING_OUTCOME":
 prefix=rid+"_outcome_"+str(s["outcome_count"])
 with st.chat_message("assistant"):speech_form(prefix,s["pending"][0]["message"])
 note,_=voice_capture(prefix+"_reply")
 choice=st.radio("Confirm your actual outcome",["resolved","not_resolved","unsure"],index=2,horizontal=True,key=prefix+"_choice")
 if st.button("Submit caller outcome",type="primary"):
  rt.reply(rid,{"kind":"outcome","outcome":choice,"note":note});st.rerun()
if "report" in s:
 report=s["report"]
 st.subheader("Proposed call disposition")
 if report["disposition"]=="RESOLVED":st.success("RESOLVED — caller confirmed")
 else:st.warning("ESCALATE — "+report["service"]["queue"])
 st.write(report["handling"]["reason"])
 if report["service"]["incident"]:st.write("Known fictional incident: "+report["service"]["incident"])
 st.write(report["quality_review"]["rationale"])
 if s["status"]=="AWAITING_APPROVAL":
  speech_form(rid+"_review","The proposed disposition is "+report["disposition"]+". Review the report before approving the local sandbox case.")
  a,b=st.columns(2)
  if a.button("Approve local case",type="primary",width="stretch"):
   rt.approve(rid,"approve",s["report_hash"]);st.rerun()
  if b.button("Reject case",width="stretch"):
   rt.approve(rid,"reject",s["report_hash"]);st.rerun()
if s["status"]=="RECORDED":
 st.success("Recorded "+s["record"]["case_id"]+" in local sandbox. No real ITSM system was updated.")
 st.download_button("Download approved call report",json.dumps(s["record"],indent=2),file_name="call_"+rid+".json",mime="application/json")
if s.get("next_nodes") and not s["pending"]:
 if st.button("Resume interrupted processing"):rt.resume(rid);st.rerun()
tabs=st.tabs(["Graph trace","Call evidence","Sandbox ledger"])
with tabs[0]:st.dataframe(s["trace"],width="stretch",hide_index=True)
with tabs[1]:
 if "report" in s:st.json(s["report"])
with tabs[2]:
 st.dataframe([{k:r[k] for k in ("case_id","disposition","queue")} for r in rt.records()],width="stretch",hide_index=True)

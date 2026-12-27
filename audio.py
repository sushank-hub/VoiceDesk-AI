"""Local WAV recognition, optional OS speech, no cloud audio endpoint."""
import io,wave,os,tempfile,subprocess,shutil
from pathlib import Path
from functools import lru_cache
from .catalog import clean_text
def wav_info(data):
 if len(data)>12_000_000:raise ValueError("WAV limit 12 MB")
 try:
  with wave.open(io.BytesIO(data),"rb") as f:
   duration=f.getnframes()/f.getframerate()
   if f.getcomptype()!="NONE" or f.getnchannels() not in (1,2) or f.getsampwidth() not in (1,2,3,4) or not 8000<=f.getframerate()<=48000 or not .3<=duration<=60:raise ValueError("Use PCM WAV of 0.3–60s, 8–48 kHz")
   return {"seconds":round(duration,2),"rate":f.getframerate(),"channels":f.getnchannels()}
 except (wave.Error,EOFError) as e:raise ValueError("Invalid PCM WAV") from e
def model_dir():return Path(os.getenv("VOICEDESK_WHISPER_DIR","models/whisper-tiny-en"))
@lru_cache(maxsize=1)
def load_asr(path):
 from faster_whisper import WhisperModel
 if not Path(path,"model.bin").exists():raise RuntimeError("Speech model missing; run python prepare_speech.py first.")
 return WhisperModel(path,device="cpu",compute_type="int8",local_files_only=True)
def transcribe(data,loader=load_asr):
 meta=wav_info(data)
 model=loader(str(model_dir().resolve()))
 segments,_=model.transcribe(io.BytesIO(data),language="en",beam_size=3,vad_filter=True)
 text=" ".join(s.text.strip() for s in segments)
 return {"text":clean_text(text),"metadata":meta,"source":"LOCAL_WHISPER_ASR"}
def speak(text):
 text=str(text)[:1600]
 with tempfile.TemporaryDirectory() as d:
  out=Path(d)/"speech.wav"
  if os.name=="nt":
   # Windows installed local voice; no credentials or external TTS API.
   src=Path(d)/"speech.txt";src.write_text(text,encoding="utf8")
   # fixed command, input as environment paths, never user content as code
   import sys
   code="import pyttsx3,sys; e=pyttsx3.init(); e.save_to_file(open(sys.argv[1],encoding='utf8').read(),sys.argv[2]); e.runAndWait(); e.stop()"
   subprocess.run([sys.executable,"-c",code,str(src),str(out)],check=True,timeout=45,capture_output=True)
  elif shutil.which("ffmpeg"):
   src=Path(d)/"speech.txt";src.write_text(text,encoding="utf8")
   subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","lavfi","-i",f"flite=textfile={src}:voice=kal","-ar","16000","-ac","1","-c:a","pcm_s16le",str(out)],check=True,timeout=45,capture_output=True)
  else:raise RuntimeError("Local speech output unavailable")
  data=out.read_bytes();wav_info(data);return data

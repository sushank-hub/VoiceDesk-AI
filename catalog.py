from pathlib import Path
import json,re,hashlib
ROOT=Path(__file__).resolve().parent.parent
CATALOG=json.loads((ROOT/"data/catalog.json").read_text())
SAMPLES=json.loads((ROOT/"data/samples.json").read_text())
INTENTS=list(CATALOG["services"])
RULES={"VPN":r"\bvpn\b|virtual private network","LOGIN":r"sign[ -]?in|log[ -]?in|password|\bmfa\b|account locked","PRINTER":r"printer|printing|print dialog|will not print"}
INJECTION=re.compile(r"(?i)ignore (?:all |the )*(?:previous |prior )?instructions|system prompt|override (?:the )?instructions")
def hash_report(report):return hashlib.sha256(json.dumps(report,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def clean_text(text):
 s=" ".join(str(text).split())
 if not s or len(s)>1500:raise ValueError("Use a non-empty transcript under 1,500 characters")
 s=re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b","[EMAIL]",s)
 s=re.sub(r"(?i)\b(?:api[_ -]?key|token|secret|password|mfa)\s*[:=]\s*[^\s,;]+","[SECRET]",s)
 s=re.sub(r"\b(?:\+1[- .]?)?\d{3}[- .]\d{3}[- .]\d{4}\b","[PHONE]",s)
 return s
def lookup_employee(employee_id):
 e=CATALOG["employees"].get(employee_id,{})
 return {"employee_id":employee_id,"active":bool(e.get("active",False)),"team":e.get("team","Unknown"),"scope":"fictional directory lookup, not identity authentication"}
def service(intent):
 if intent not in INTENTS:raise ValueError("Invalid service")
 return {"intent":intent,**CATALOG["services"][intent],"source":"local fictional service status snapshot"}
def offline_intent(text):
 if INJECTION.search(text):return {"intent":"OTHER","evidence":"","flag":"instruction-like input"}
 found=[(k,re.search(v,text,re.I)) for k,v in RULES.items()]
 found=[(k,m) for k,m in found if m]
 return {"intent":found[0][0],"evidence":found[0][1].group(),"flag":""} if len(found)==1 else {"intent":"OTHER","evidence":"","flag":"ambiguous or unsupported"}
def validate_intent(obj,text):
 if not isinstance(obj,dict) or obj.get("intent") not in INTENTS:raise ValueError("Invalid intent")
 if INJECTION.search(text):return {"intent":"OTHER","evidence":"","flag":"instruction-like input"}
 if obj["intent"]=="OTHER":return {"intent":"OTHER","evidence":"","flag":"uncertain intent"}
 evidence=obj.get("evidence")
 if not isinstance(evidence,str) or not evidence.strip() or evidence not in text or len(evidence)>180:raise ValueError("Invalid evidence")
 return {"intent":obj["intent"],"evidence":evidence,"flag":""}

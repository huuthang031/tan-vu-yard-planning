"""Application configuration and shared data helpers."""
import json, re
from datetime import date, datetime
from zoneinfo import ZoneInfo

def cfgload(config_path):
 try:
  x=json.loads(config_path.read_text(encoding='utf8'))
  if isinstance(x,list): x={'satellite_yards':x,'excluded_locations':['CV/TV']}
 except: x={'satellite_yards':['TV1','TV2','TV3'],'excluded_locations':['CV/TV']}
 x.setdefault('satellite_yards',['TV1','TV2','TV3']); x.setdefault('excluded_locations',['CV/TV']); x.setdefault('source_mode','supabase'); return x

def savejson(p,x):
 p.parent.mkdir(parents=True,exist_ok=True); t=p.with_suffix('.tmp'); t.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8'); t.replace(p)

def todayvn():
 try:return datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date()
 except:return date.today()

def teu(v):
 m=re.match(r'\s*(\d{2})',str(v))
 if not m:return 0
 n=int(m.group(1)); return 1 if n==20 else 2 if n in (40,42,45) else 0

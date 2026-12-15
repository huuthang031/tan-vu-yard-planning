import os, re, json, hashlib, html
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from app.supabase_inventory import get_yard_inventory, inventory_to_dataframe
from app.settings import teu

ROOT=Path(__file__).resolve().parent
CFG=ROOT/"data"/"yard_config.json"
st.set_page_config(page_title="Tan Vu Yard Planning",page_icon="⚓",layout="wide",initial_sidebar_state="expanded")
st.markdown("""
<style>
[data-testid="stSidebar"]{background:#10243a}
[data-testid="stSidebar"] *{color:#f3f6fb}
.block-container{padding-top:1.1rem;padding-bottom:2rem}
div[data-testid="stMetric"]{background:#f4f7fb;border:1px solid #dbe4ef;padding:13px;border-radius:10px}
div[data-testid="stMetric"]{display:flex;flex-direction:column;align-items:center;text-align:center!important;justify-content:center;min-height:112px}
div[data-testid="stMetric"] [data-testid="stMetricLabel"],
div[data-testid="stMetric"] label{width:100%;justify-content:center;text-align:center!important}
div[data-testid="stMetric"] [data-testid="stMetricValue"]{width:100%;justify-content:center;text-align:center!important;margin:0 auto}
div[data-testid="stMetric"] [data-testid="stMetricDelta"]{justify-content:center;text-align:center!important}
div[data-testid="stMetric"] [data-testid="stMetricLabel"] p{width:100%;text-align:center!important}

div[data-testid="stMetric"] label{color:#52657a}
h1,h2,h3{color:#17324d}
 .stTabs [data-baseweb="tab"]{font-weight:600}
 @media (max-width: 768px){
   .block-container{padding: .65rem .7rem 1.2rem!important}
   [data-testid="stSidebar"]{min-width:0}
   .tv-overview{padding:16px!important;border-radius:13px!important;margin-bottom:12px!important}
   .tv-overview h2{font-size:1.18rem!important;line-height:1.3}
   div[data-testid="stMetric"]{padding:10px!important;border-radius:11px!important;min-height:94px!important;align-items:center!important;text-align:center!important}
   div[data-testid="stMetric"] [data-testid="stMetricValue"],div[data-testid="stMetric"] [data-testid="stMetricLabel"]{justify-content:center!important;text-align:center!important;width:100%!important}
   div[data-testid="stMetric"] label{font-size:.78rem!important}
   div[data-testid="stMetric"] [data-testid="stMetricValue"]{font-size:1.35rem!important}
   [data-testid="stHorizontalBlock"]{flex-wrap:wrap!important;gap:.55rem!important}
   [data-testid="stHorizontalBlock"]>[ data-testid="column"]{flex:1 1 100%!important;width:100%!important;min-width:0!important}
   [data-testid="stDataFrame"]{width:100%!important;max-width:100%!important}
   [data-testid="stDataFrame"] [role="gridcell"],[data-testid="stDataFrame"] [role="columnheader"]{font-size:12px!important}
   h1{font-size:1.65rem!important}
   h2{font-size:1.3rem!important}
   h3{font-size:1.08rem!important}
 }
 @media (min-width: 769px) and (max-width: 1100px){
   .block-container{padding-left:1.25rem;padding-right:1.25rem}
   div[data-testid="stMetric"]{padding:10px}
 }
/* Màu chữ xanh navy đậm cho các bảng */ 
.tv-report td{color:#173b68}
[data-testid="stDataFrame"] [role="gridcell"],[data-testid="stDataFrame"] [role="columnheader"]{color:#173b68!important;font-weight:700!important}
</style>
""",unsafe_allow_html=True)

def readcfg():
    try: c=json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:c={}
    if isinstance(c,list):c={"satellite_yards":c}
    c.setdefault("satellite_yards",["TV1","TV2","TV3"]);c.setdefault("excluded_locations",["CV/TV"])
    return c
cfg=readcfg()
@st.cache_data(ttl=300,show_spinner="Đang tải snapshot tồn bãi từ Supabase…")
def load_snapshot():
    snap=get_yard_inventory()
    return snap,inventory_to_dataframe(snap).fillna("")
def norm_cont(x):return re.sub(r"[\s-]","",str(x or "").upper()).strip()

def extract_container_ids_from_excel(file_bytes):
    """Trích mã container từ mọi sheet/cột, không phụ thuộc hàng tiêu đề."""
    import io
    import requests
    book=pd.ExcelFile(io.BytesIO(file_bytes))
    values=[]
    for sheet in book.sheet_names:
        frame=pd.read_excel(book,sheet_name=sheet,header=None,dtype=str).fillna("")
        for value in frame.astype(str).values.ravel():
            text=value.upper()
            values.append(text)
    # Nhận diện theo mẫu ISO container; chấp nhận khoảng trắng/dấu gạch chen.
    found=set()
    for value in values:
        for match in re.findall(r"(?<![A-Z0-9])[A-Z]{4}\s*-?\s*\d{7}(?!\d)",value):
            cleaned=norm_cont(match)
            if re.fullmatch(r"[A-Z]{4}\d{7}",cleaned):
                found.add(cleaned)
    # AI tùy chọn: khi có OPENAI_API_KEY, gửi các ô văn bản (không gửi toàn bộ file)
    # để AI tìm mã bị trình bày lạ; regex luôn chạy làm phương án dự phòng.
    api_key=os.getenv("OPENAI_API_KEY","").strip()
    if not api_key:
        try: api_key=str(st.secrets.get("OPENAI_API_KEY","")).strip()
        except Exception: api_key=""
    if api_key and values:
        sample=[v[:180] for v in values if v.strip()][:500]
        try:
            response=requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization":f"Bearer {api_key}","Content-Type":"application/json"},
                json={"model":"gpt-4o-mini","temperature":0,
                      "messages":[{"role":"system","content":"Bạn là bộ trích xuất mã container từ dữ liệu Excel nhiều bố cục. Chỉ trả JSON dạng {\\\"containers\\\":[\\\"ABCD1234567\\\"]}. Chuẩn mã container gồm 4 chữ cái và 7 chữ số. Không suy đoán mã không có trong dữ liệu."},
                                 {"role":"user","content":"Trích mã container có thật trong các ô Excel sau, chuẩn hóa bỏ dấu cách/dấu gạch:\\n"+json.dumps(sample,ensure_ascii=False)}]},
                timeout=25)
            if response.ok:
                content=response.json()["choices"][0]["message"]["content"]
                parsed=json.loads(re.search(r"\{.*\}",content,re.S).group(0))
                for item in parsed.get("containers",[]):
                    code=norm_cont(item)
                    if re.fullmatch(r"[A-Z]{4}\d{7}",code):found.add(code)
        except Exception:
            pass
    return sorted(found),book.sheet_names
def pos_parts(x):
    m=re.match(r"^(.+)-(\d+)-(\d+)-(\d+)$",str(x or "").strip().upper())
    if not m:return None
    return m.group(1),int(m.group(2)),int(m.group(3)),int(m.group(4))
def normalize(df):
    d=df.copy();d.columns=[str(c).strip() for c in d.columns]
    aliases={
      "Container":["container","container_no","container_number","cntr","cntrno","id"],
      "Hướng":["direction","move_type","import_export","inout","traffic","dir"],
      "Hãng":["operator","opr","line","shipping_line","carrier"],
      "Kích cỡ":["size","length","container_size","iso_size","sizetype","sz","iso"],
      "Lịch trình tàu":["vessel","ship","vessel_name","ship_name","vsl"],
      "Cảng Dỡ":["pod","discharge_port","destination","port_of_discharge","fpod"],
      "Trọng lượng":["weight","gross_weight","weight_kg","wt"],
      "F/E":["fe","full_empty","full_empty_flag","container_status"],
      "Loại Hàng":["cargo","cargo_type","cargo_class","cargo_code","commodity"],
      "Vùng":["zone","yard_zone","area","region"]
    }
    for target,cands in aliases.items():
      if target not in d or d[target].astype(str).str.strip().eq("").all():
       lookup={re.sub(r"[^a-z0-9]","",str(c).lower()):c for c in d.columns}
       for candidate in cands:
        key=re.sub(r"[^a-z0-9]","",candidate.lower())
        if key in lookup:d[target]=d[lookup[key]];break
    for c in ["Container","Hướng","Hãng","Kích cỡ","Lịch trình tàu","Cảng Dỡ","Trọng lượng","F/E","Loại Hàng","Vùng","Vị trí trên bãi","pos"]:
      if c not in d:d[c]=""
      d[c]=d[c].fillna("").astype(str).str.strip()
    if d["Vị trí trên bãi"].eq("").all() and d["pos"].ne("").any():d["Vị trí trên bãi"]=d["pos"]
    if d["Lịch trình tàu"].eq("").all():
      for c in ["Tên tàu","vsl"]: 
       if c in d and d[c].ne("").any():d["Lịch trình tàu"]=d[c];break
    d["_key"]=d["Container"].map(norm_cont)
    d["_dir"]=d["Hướng"].str.lower().replace({"i":"import","imp":"import","in":"import","nhap":"import","o":"export","exp":"export","out":"export","xuat":"export"})
    d["_fe"]=d["F/E"].str.upper().replace({"FULL":"F","EMPTY":"E","1":"F","0":"E"})
    d["_cargo"]=d["Loại Hàng"].str.upper().replace({"REEFER":"RF","REFRIGERATED":"RF","COLD":"RF","R":"RF"})
    d["_teu"]=d["Kích cỡ"].map(teu)
    d["_parts"]=d["Vị trí trên bãi"].map(pos_parts)
    d["_block"]=d["_parts"].map(lambda x:x[0] if x else "")
    d["_bay"]=d["_parts"].map(lambda x:x[1] if x else None)
    d["_row"]=d["_parts"].map(lambda x:x[2] if x else None)
    d["_tier"]=d["_parts"].map(lambda x:x[3] if x else None)
    return d
if "load_error" not in st.session_state:
 st.session_state.load_error=""
 st.session_state.last_update_time=""
 try:st.session_state.snapshot,st.session_state.raw=load_snapshot();st.session_state.data=normalize(st.session_state.raw);st.session_state.last_update_time=datetime.now().strftime("%d/%m/%Y %H:%M:%S")
 except Exception as e:st.session_state.load_error=str(e);st.session_state.snapshot={};st.session_state.raw=pd.DataFrame();st.session_state.data=pd.DataFrame()
def refresh():
 load_snapshot.clear()
 try:
  st.session_state.snapshot,st.session_state.raw=load_snapshot();st.session_state.data=normalize(st.session_state.raw);st.session_state.load_error=""
  st.session_state.last_update_time=datetime.now().strftime("%d/%m/%Y %H:%M:%S")
 except Exception as e:st.session_state.load_error=str(e)
def color_for(v):
 h=int(hashlib.md5(str(v).encode()).hexdigest()[:8],16)
 palette=["#167D5A","#3478C5","#D97706","#8B5CF6","#C24165","#0F9BA8","#5B6B2B","#B45309","#475569","#BE185D","#2563EB","#15803D"]
 return palette[h%len(palette)]
d=st.session_state.get("data",pd.DataFrame())
snap=st.session_state.get("snapshot",{})
stamp=next((snap.get(k) for k in ("created_at","timestamp","generated_at","updated_at","captured_at","snapshot_at") if isinstance(snap,dict) and snap.get(k)),"") if isinstance(snap,dict) else ""
with st.sidebar:
 st.markdown("## ⚓ TAN VU YARD")
 page=st.radio("Điều hướng",["Tổng quan","Thống kê tồn bãi","Kiểm tra hàng xuất","Giám sát bãi","Lọc job tàu","Dữ liệu tồn bãi","Cấu hình"],label_visibility="visible")
 st.divider()
 if st.button("⟳ Cập nhật tồn bãi",use_container_width=True,type="primary"):refresh();st.rerun()
 st.caption("Cập nhật dữ liệu lúc: "+(st.session_state.get("last_update_time") or "Chưa ghi nhận"))
 st.caption("Thời gian snapshot nguồn: "+(str(stamp) if stamp else "Không có timestamp"))
 st.caption("Cache dữ liệu: 5 phút")
 if st.session_state.load_error:st.error(st.session_state.load_error)
 st.markdown("---")
 st.caption("Tan Vu Yard Planning · Web")
st.title("Tan Vu Yard Planning")

if d.empty:
 st.error("Không tải được dữ liệu tồn bãi.")
 st.code(st.session_state.load_error or "Snapshot rỗng")
 st.info("Kiểm tra SUPABASE_URL, SUPABASE_KEY, bucket và snapshot active loại yard.")
 st.stop()
# báo cáo/nhóm bãi
excl={str(x).strip().upper() for x in cfg.get("excluded_locations",["CV/TV"])}
sat={str(x).strip().upper() for x in cfg.get("satellite_yards",["TV1","TV2","TV3"])}
loc=d["Vị trí trên bãi"].str.upper()
base=d[~loc.isin(excl)].copy()
main=base[~base["Vùng"].str.upper().isin(sat)&~base["_block"].str.upper().isin(sat)].copy()
def metric_row(frame):
 return {"Container":len(frame),"TEU":int(frame["_teu"].sum()),"Nhập":int(frame["_dir"].eq("import").sum()),"Xuất":int(frame["_dir"].eq("export").sum()),"Vỏ":int(frame["_fe"].eq("E").sum()),"Lạnh":int(frame["_cargo"].eq("RF").sum())}
if page=="Tổng quan":
 m=metric_row(main)
 st.markdown("""<style>
 .tv-overview{background:linear-gradient(120deg,#10243a 0%,#235b83 55%,#347fb0 100%);border-radius:18px;padding:22px 26px;margin:0 0 18px;color:white;box-shadow:0 8px 24px #17324d22}
 .tv-overview h2{color:white;margin:0;font-size:1.55rem}.tv-overview p{color:#e2effa;margin:5px 0 0}
 .tv-section{font-size:1.1rem;font-weight:850;color:#17324d;margin:0 0 10px}
 div[data-testid="stMetric"]{background:linear-gradient(145deg,#fff,#eef6ff);border:1px solid #cfe0f2;border-radius:15px;padding:15px 17px;box-shadow:0 5px 16px #163a5b12}
 [data-testid="stDataFrame"]{border:1px solid #dbe5f0;border-radius:12px;overflow:hidden}
 [data-testid="stDataFrame"] [role="columnheader"]{background:#eaf2fb!important;color:#183b5b!important;font-weight:800!important}
 </style>""",unsafe_allow_html=True)
 st.markdown('<div class="tv-overview"><h2>⚓ Tổng quan khai thác bãi</h2></div>',unsafe_allow_html=True)
 # Chỉ quy đổi các KPI Nhập/Xuất/Vỏ/Lạnh sang TEU; KPI tổng Container và TEU giữ nguyên.
 kpi_teu={
  "Container":m["Container"],
  "TEU":m["TEU"],
  "Nhập":int(main.loc[main["_dir"].eq("import"),"_teu"].sum()),
  "Xuất":int(main.loc[main["_dir"].eq("export"),"_teu"].sum()),
  "Vỏ":int(main.loc[main["_fe"].eq("E"),"_teu"].sum()),
  "Lạnh":int(main.loc[main["_cargo"].eq("RF"),"_teu"].sum())
 }
 kpi_cols=st.columns(6)
 kpi_colors=["#e8f3ff","#e8fbf2","#fff3e5","#ffecec","#f2eaff","#e5faff"]
 for col,label,bg in zip(kpi_cols,["Container","TEU","Nhập (TEU)","Xuất (TEU)","Vỏ (TEU)","Lạnh (TEU)"],kpi_colors):
  key=label.replace(" (TEU)","")
  with col:
   st.markdown(f'<div style="background:{bg};border:1px solid #d9e5f0;border-radius:14px;padding:4px 10px">',unsafe_allow_html=True)
   st.metric(label,f"{kpi_teu[key]:,}")
   st.markdown("</div>",unsafe_allow_html=True)
 snapshot_obj=st.session_state.get("snapshot",{})
 zone_stats=snapshot_obj.get("zones",[]) if isinstance(snapshot_obj,dict) else []
 configured={str(x).strip().upper() for x in cfg.get("satellite_yards",[]) if str(x).strip()}
 zone_by={str(z.get("zone","")).strip().upper():z for z in zone_stats if isinstance(z,dict) and str(z.get("zone","")).strip().upper() in configured}
 zone_rows=[]
 for zone,zv in sorted(zone_by.items()):
  c20=int(zv.get("c20",0) or 0);c40=int(zv.get("c40",0) or 0)
  total=int(zv.get("total",c20+c40) or 0)
  zone_rows.append({"Khu vực nối dài":zone,"Container":total,"TEU":c20+2*c40})
 reg=pd.DataFrame(zone_rows,columns=["Khu vực nối dài","Container","TEU"])
 left,right=st.columns([1.05,.95],gap="large")
 with left:
  st.markdown('<div class="tv-section">📍 Tồn tại bãi nối dài đã cấu hình</div>',unsafe_allow_html=True)
  if reg.empty:
   st.info("Không có thống kê snapshot khớp các khu vực bãi nối dài đang cấu hình: "+(", ".join(sorted(configured)) if configured else "(chưa cấu hình)"))
  else:
   st.dataframe(reg.style.set_properties(**{"text-align":"center","font-weight":"bold"}).set_table_styles([{"selector":"th","props":[("text-align","center"),("background-color","#dbeafe"),("color","#17324d"),("font-weight","bold")]},{"selector":"td","props":[("border-color","#dbe5f0")]}]),use_container_width=True,hide_index=True,height=min(350,48+38*len(reg)))
 with right:
  st.markdown('<div class="tv-section">🍩 Cơ cấu Nhập · Xuất · Vỏ · Lạnh</div>',unsafe_allow_html=True)
  composition={"Nhập":m["Nhập"],"Xuất":m["Xuất"],"Vỏ":m["Vỏ"],"Lạnh":m["Lạnh"]}
  pie=pd.DataFrame({"Nhóm":list(composition.keys()),"Container":list(composition.values())})
  pie_colors={"Nhập":"#3b82f6","Xuất":"#f97316","Vỏ":"#8b5cf6","Lạnh":"#06b6d4"}
  fig=go.Figure(go.Pie(labels=pie["Nhóm"],values=pie["Container"],hole=.60,sort=False,
   marker=dict(colors=[pie_colors[x] for x in pie["Nhóm"]],line=dict(color="white",width=3)),
   textinfo="label+percent",textfont=dict(size=12),hovertemplate="%{label}<br>%{value:,} cont<extra></extra>"))
  fig.update_layout(height=315,margin=dict(l=5,r=5,t=5,b=5),legend=dict(orientation="h",yanchor="bottom",y=-.08,xanchor="center",x=.5),paper_bgcolor="rgba(0,0,0,0)")
  st.plotly_chart(fig,use_container_width=True,config={"displayModeBar":False})
 st.markdown("<br>",unsafe_allow_html=True)
 top_left,top_right=st.columns(2,gap="large")
 rank_colors=["#fff1b8","#e8edf3","#fbe0c2"]+["#f4f7fb"]*7
 with top_left:
  st.markdown('<div class="tv-section">🏆 Top 10 hãng tàu có vỏ nhiều nhất</div>',unsafe_allow_html=True)
  empties=main[main["_fe"].eq("E")].copy()
  empties["_carrier"]=empties["Hãng"].fillna("").astype(str).str.strip().replace("", "Chưa xác định")
  carrier=empties.groupby("_carrier").agg(Container=("Container","count"),TEU=("_teu","sum")).sort_values(["Container","TEU"],ascending=False).head(10).reset_index().rename(columns={"_carrier":"Hãng tàu","Container":"Số cont vỏ","TEU":"TEU vỏ"})
  if carrier.empty: st.info("Không có dữ liệu container vỏ để xếp hạng.")
  else:
   carrier.insert(0,"Hạng",["🥇","🥈","🥉"]+[str(i) for i in range(4,len(carrier)+1)])
   carrier["Tỷ trọng"]=(carrier["Số cont vỏ"]/max(1,len(empties))*100).map(lambda x:f"{x:.1f}%")
   sty=carrier.style.set_properties(**{"text-align":"center","font-weight":"600"}).set_table_styles([{"selector":"th","props":[("text-align","center"),("background-color","#dbeafe"),("color","#17324d"),("font-weight","bold")]},{"selector":"td","props":[("border-color","#dbe5f0")]}]).apply(lambda x:[f"background-color:{rank_colors[min(x.name,9)]}" for _ in x],axis=1)
   st.dataframe(sty,use_container_width=True,hide_index=True,height=min(430,48+36*len(carrier)))
   st.caption(f"📦 Tổng vỏ: {len(empties):,} cont · {int(empties['_teu'].sum()):,} TEU")
 with top_right:
  st.markdown('<div class="tv-section">🚢 Top 10 tàu theo class Export nhiều nhất</div>',unsafe_allow_html=True)
  inbound=main[main["_dir"].eq("export")].copy()
  inbound["_vessel"]=inbound["Lịch trình tàu"].fillna("").astype(str).str.strip().replace("", "Chưa xác định")
  vessel=inbound.groupby("_vessel").agg(Container=("Container","count"),TEU=("_teu","sum")).sort_values(["Container","TEU"],ascending=False).head(10).reset_index().rename(columns={"_vessel":"Tên tàu","Container":"Cont Export","TEU":"TEU Export"})
  if vessel.empty: st.info("Không có dữ liệu nhập tàu để xếp hạng.")
  else:
   vessel.insert(0,"Hạng",["🥇","🥈","🥉"]+[str(i) for i in range(4,len(vessel)+1)])
   vessel["Tỷ trọng"]=(vessel["Cont Export"]/max(1,len(inbound))*100).map(lambda x:f"{x:.1f}%")
   sty=vessel.style.set_properties(**{"text-align":"center","font-weight":"600"}).set_table_styles([{"selector":"th","props":[("text-align","center"),("background-color","#d1fae5"),("color","#064e3b"),("font-weight","bold")]},{"selector":"td","props":[("border-color","#dbe5f0")]}]).apply(lambda x:[f"background-color:{rank_colors[min(x.name,9)]}" for _ in x],axis=1)
   st.dataframe(sty,use_container_width=True,hide_index=True,height=min(430,48+36*len(vessel)))
   st.caption(f"⚓ Tổng class Export: {len(inbound):,} cont · {int(inbound['_teu'].sum()):,} TEU")
 st.caption("Dashboard tổng hợp từ snapshot Supabase. Chi tiết container xem tại các module tương ứng.")

elif page=="Thống kê tồn bãi":
 st.subheader("Báo cáo tồn bãi tại cảng Tân Vũ")
 cargo_norm=d["_cargo"].astype(str).str.upper()
 fe_norm=d["_fe"].astype(str).str.upper()
 dir_norm=d["_dir"].astype(str).str.lower()
 cold=cargo_norm.isin(["RF","REEFER","REEFER & DENGEROUS","REEFER AND DANGEROUS","DANGEROUS REEFER"])
 excluded_mask=loc.isin(excl)|d["Vùng"].str.upper().isin(excl)|d["_block"].str.upper().isin(excl)
 satellite_mask=d["Vùng"].str.upper().isin(sat)|d["_block"].str.upper().isin(sat)|loc.isin(sat)
 detail_main=d[~excluded_mask&~satellite_mask].copy()
 detail_all=d[~excluded_mask].copy()
 # Zone summaries are separate aggregate counts; never interpret them as individual containers.
 snapshot_obj=st.session_state.get("snapshot",{})
 zone_stats=snapshot_obj.get("zones",[]) if isinstance(snapshot_obj,dict) else []
 zone_by={str(z.get("zone","")).strip().upper():z for z in zone_stats if isinstance(z,dict)}
 excluded_codes={str(x).strip().upper() for x in excl}
 satellite_codes={str(x).strip().upper() for x in sat}
 def zcounts(z):
  c20=int(z.get("c20",0) or 0);c40=int(z.get("c40",0) or 0)
  return int(z.get("total",c20+c40) or 0),c20+2*c40
 def zsubset(codes):
  return [z for code,z in zone_by.items() if code in codes]
 # Treat zone aggregates as supplementary statistical inventory, excluding exclusions and satellites from main yard.
 main_zones=[z for code,z in zone_by.items() if code not in excluded_codes|satellite_codes]
 included_zones=[z for code,z in zone_by.items() if code not in excluded_codes]
 satellite_zones=[z for code,z in zone_by.items() if code in satellite_codes]
 def zone_sum(zlist):
  return sum(zcounts(z)[0] for z in zlist),sum(zcounts(z)[1] for z in zlist)
 def frame_counts(frame):
  return len(frame),int(frame["_teu"].sum())
 def combined_counts(frame,zlist):
  n,teu_value=frame_counts(frame);zn,zt=zone_sum(zlist)
  return n+zn,teu_value+zt
 # Classification groups on detailed records; statistical zones supplement totals without fabricated cross-tab.
 imp=detail_main[fe_norm.loc[detail_main.index].eq("F")&dir_norm.loc[detail_main.index].eq("import")&~cold.loc[detail_main.index]]
 exp=detail_main[fe_norm.loc[detail_main.index].eq("F")&dir_norm.loc[detail_main.index].eq("export")&~cold.loc[detail_main.index]]
 empt=detail_main[fe_norm.loc[detail_main.index].eq("E")]
 reef=detail_main[fe_norm.loc[detail_main.index].eq("F")&cold.loc[detail_main.index]]
 # Supplement category aggregates using only source-provided zone cross-statistics.
 # Zone "empty" and "full" fields provide F/E status; dirs/cargos are source marginals.
 # For zones lacking joint cross-tab, assign the zone's E count to empty; remaining full
 # counts are assigned by import/export dir proportions, avoiding double counting.
 z_import=z_export=z_empty=z_cold=0
 z_import_teu=z_export_teu=z_empty_teu=z_cold_teu=0
 for z in main_zones:
  zn,zt=zcounts(z); full=int(z.get("full",0) or 0); empty=int(z.get("empty",0) or 0)
  dirs=z.get("dirs",{}) or {}; cargos=z.get("cargos",{}) or {}
  zi=int(dirs.get("Import",dirs.get("import",0)) or 0)
  ze=int(dirs.get("Export",dirs.get("export",0)) or 0)
  z_empty+=min(empty,zn); z_empty_teu+=min(empty,zn)* (zt/zn if zn else 0)
  fulln=max(0,zn-min(empty,zn))
  # Allocate full count across Import/Export by their relative source totals.
  denom=zi+ze
  ai=min(fulln,round(fulln*zi/denom)) if denom else 0
  ae=min(fulln-ai,ze) if denom else 0
  z_import+=ai;z_export+=ae
  # Zone summary has no category-by-size joint cross-tab; use average TEU per zone as neutral allocation.
  avg=zt/zn if zn else 0
  z_import_teu+=ai*avg;z_export_teu+=ae*avg
  z_cold_n=int(cargos.get("RF",0) or 0)+int(cargos.get("REEFER",0) or 0)
  z_cold+=z_cold_n;z_cold_teu+=z_cold_n*avg
 def frame_teu(frame):return int(frame["_teu"].sum())
 def group_pair(frame,zn=0,zt=0):return len(frame)+zn,frame_teu(frame)+round(zt)
 groups=[
  ("Cont hàng nhập",group_pair(imp,z_import,z_import_teu)),
  ("Cont hàng xuất",group_pair(exp,z_export,z_export_teu)),
  ("Cont vỏ",group_pair(empt,z_empty,z_empty_teu)),
  ("Cont lạnh",group_pair(reef,z_cold,z_cold_teu))
 ]
 # Totals are source-detail + zone aggregates, not the sum of marginal categories.
 main_total=combined_counts(detail_main,main_zones)
 all_total=combined_counts(detail_all,included_zones)
 ext_total=zone_sum(satellite_zones)
 # Fixed exact-size report table.
 def td(text,style="",colspan=1,rowspan=1):
  attrs=(f' colspan="{colspan}"' if colspan>1 else "")+(f' rowspan="{rowspan}"' if rowspan>1 else "")
  return f'<td{attrs} style="border:1px solid #111;padding:0 5px;{style}">{text}</td>'
 def tr(cells,h=32):return f'<tr style="height:{h}px">{"".join(cells)}</tr>'
 red="color:#173b68;font-weight:700;";blue="color:#173b68;font-weight:700;"
 def fmt(v):return f"{int(round(v)):,}"
 def statrow(label,pair,bold=False,redtext=False,span=2):
  stl=("color:#173b68;font-weight:700;" if bold else "color:#173b68;font-weight:400;")
  number_style=("color:#c62828;font-weight:700;" if redtext else "color:#173b68;font-weight:400;")+"white-space:nowrap;"
  return tr([td(label,stl,span),td(fmt(pair[0]),number_style),td(fmt(pair[1]),number_style)],32)
 date_text=pd.Timestamp.now().strftime("%d/%m/%Y")
 rows=[tr([td("BÁO CÁO TỒN BÃI TẠI CẢNG TÂN VŨ","font-size:18px;font-weight:400;",4)],37),
       tr([td("",colspan=2),td("Cont","color:#173b68;font-weight:700;"),td("Teu","color:#173b68;font-weight:700;")],31),
       tr([td(date_text,"color:#173b68;font-weight:700;"),td("Tổng tồn bãi","color:#173b68;font-weight:700;"),td(fmt(main_total[0]),"color:#c62828;font-weight:700;white-space:nowrap;"),td(fmt(main_total[1]),"color:#c62828;font-weight:700;white-space:nowrap;")],32)]
 for i,(label,pair) in enumerate(groups):
  cells=[]
  if i==0:cells.append(td("Tổng tồn Tân Vũ","color:#173b68;font-weight:700;",rowspan=4))
  cells.extend([td(label,"color:#173b68;font-weight:400;"),td(fmt(pair[0]),"color:#173b68;font-weight:400;white-space:nowrap;"),td(fmt(pair[1]),"color:#173b68;font-weight:400;white-space:nowrap;")])
  rows.append(tr(cells,32))
 rows.append(tr([td("Lượng tồn chi tiết theo từng vùng","font-weight:400;",4)],31))
 rows.append(statrow("Tồn tại bãi Tân Vũ cộng các bãi nối dài",all_total,True,True))
 for yard in ["TV1","TV2","TV3"]:
  z=zone_by.get(yard,{})
  pair=zcounts(z) if z else (0,0)
  rows.append(statrow("Tồn tại bãi "+yard,pair,span=2))
 rows.append(statrow("Tổng bãi nối dài",ext_total,True,True))
 report_html='<div style="width:100%;max-width:556px;min-width:0;overflow:visible"><table class="tv-report" style="border:1px solid #111;table-layout:fixed;border-collapse:collapse;width:100%;min-width:0;max-width:556px;font-family:Arial,sans-serif;font-size:clamp(12px,3.6vw,16px);line-height:1.15;text-align:center;color:#111"><colgroup><col style="width:37.05%"><col style="width:33.45%"><col style="width:12.95%"><col style="width:16.55%"></colgroup><tbody>'+''.join(rows)+'</tbody></table></div>'
 st.markdown(report_html,unsafe_allow_html=True)

elif page=="Dữ liệu tồn bãi":
 st.subheader("Tra cứu tồn bãi")
 query=st.text_input("Nhập số container / tàu / vị trí / POD / hãng")
 view=d
 if query:view=view[view.astype(str).apply(lambda col:col.str.contains(re.escape(query),case=False,na=False)).any(axis=1)]
 st.write(f"Đang hiển thị **{len(view):,}** bản ghi")
 st.dataframe(view.drop(columns=[x for x in view if x.startswith("_")],errors="ignore"),use_container_width=True,height=650)
 st.download_button("Xuất dữ liệu CSV",view.drop(columns=[x for x in view if x.startswith("_")],errors="ignore").to_csv(index=False).encode("utf-8-sig"),"yard_inventory.csv","text/csv")
elif page=="Kiểm tra hàng xuất":
 st.subheader("Kiểm tra hàng xuất · Sơ đồ mặt cắt")
 mode=st.radio("Danh sách kiểm tra",["Dán danh sách container","Chọn tàu xuất","Chọn file Excel"],horizontal=True)
 target_keys=set();external_missing=[];target=pd.DataFrame()
 if mode=="Dán danh sách container":
  pasted=st.text_area("Dán mã container (hỗ trợ nhiều mã trên dòng, cách nhau bằng dấu phẩy/khoảng trắng)",height=130,placeholder="ABCD1234567\nEFGH7654321")
  wanted={norm_cont(x) for x in re.findall(r"[A-Z]{4}\s*-?\s*\d{7}",pasted.upper())}
  target_keys=wanted;target=d[d["_key"].isin(wanted)].copy();external_missing=sorted(wanted-set(target["_key"]))
 elif mode=="Chọn tàu xuất":
  ships=sorted(d.loc[d["_dir"].eq("export"),"Lịch trình tàu"].replace("","Không rõ").unique())
  chosen=st.multiselect("Chọn lịch trình tàu",ships)
  target=d[d["_dir"].eq("export")&d["Lịch trình tàu"].isin(chosen)].copy();target_keys=set(target["_key"])
 else:
  excel_file=st.file_uploader("Chọn file Excel danh sách container",type=["xlsx","xls"],key="export_check_excel")
  if excel_file is not None:
   try:
    found,sheets=extract_container_ids_from_excel(excel_file.getvalue())
    st.caption("Đã quét toàn bộ sheet: "+", ".join(sheets))
    st.info(f"Nhận diện được **{len(found):,} mã container**. Kiểm tra danh sách trước khi xác nhận.")
    if found:
     st.dataframe(pd.DataFrame({"Container nhận diện":found}),use_container_width=True,height=min(280,36+len(found)*len(found)))
     confirm_excel=st.checkbox("Xác nhận dùng danh sách container đã nhận diện",key="confirm_excel_container_list")
     if confirm_excel:
      wanted=set(found)
      target_keys=wanted
      target=d[d["_key"].isin(wanted)&d["_dir"].eq("export")].copy()
      external_missing=sorted(wanted-set(target["_key"]))
    else:
     st.warning("Không tìm thấy mã container hợp lệ trong file. Hãy kiểm tra file hoặc thử sheet khác.")
   except Exception as e:
    st.error(f"Không đọc được Excel: {e}")
 if target_keys:
  st.success(f"Danh sách yêu cầu: {len(target_keys):,} · Có trong snapshot: {target['_key'].nunique():,} · Không thấy trong tồn bãi: {len(external_missing):,}")
  if external_missing:st.warning("Container không tìm thấy: "+", ".join(external_missing[:80]))
  color_by=st.selectbox("Tô màu theo",["Cảng Dỡ","Kích cỡ","Lịch trình tàu","Hãng"])
  show_weight=st.checkbox("Hiển thị trọng lượng thay nhãn (mặc định tắt)",value=False)
  only_selected=st.checkbox("Chỉ vẽ bay có container cần kiểm tra",value=True)
  detail=st.checkbox("Hiển thị nhãn container trong ô",value=True)
  # Bảng SUM HTML tự co theo nội dung, không tạo thanh cuộn riêng.
  sum_source=target.copy()
  sum_source["_sum_group"]=sum_source[color_by].replace("", "Không rõ").fillna("Không rõ").astype(str)
  sum_source["_sum_location"]=sum_source["_block"].replace("", pd.NA)
  sum_source["_sum_location"]=sum_source["_sum_location"].fillna(sum_source["Vùng"].replace("", "Chưa xác định"))
  sum_source["_sum_location"]=sum_source["_sum_location"].fillna("Chưa xác định").astype(str)
  sum_pivot=sum_source.pivot_table(index="_sum_location",columns="_sum_group",values="_key",aggfunc=pd.Series.nunique,fill_value=0)
  if not sum_pivot.empty:
   sum_pivot=sum_pivot.reindex(sorted(sum_pivot.index.astype(str)),axis=0)
   sum_pivot=sum_pivot.reindex(sorted(sum_pivot.columns.astype(str)),axis=1)
   sum_pivot["Tổng"]=sum_pivot.sum(axis=1)
   sum_pivot.loc["TỔNG"]=sum_pivot.sum(axis=0)
   sum_title=f"SUM · Phân bổ theo {color_by}"
   if mode=="Chọn tàu xuất":
    ship_title=", ".join(map(str,chosen)) if chosen else "Chưa chọn tàu"
    sum_title+=f" · Tàu: {ship_title}"
   st.markdown(f"#### {sum_title}")
   table_css="border-collapse:collapse;width:max-content;max-width:none;font-size:13px;white-space:nowrap;"
   cell_css="border:1px solid #d9dee5;padding:8px 12px;text-align:center;"
   html_table=f'<div style="width:100%;overflow:visible"><table style="{table_css}"><thead><tr>'
   html_table+=f'<th style="{cell_css}background:#f1f3f5;color:#495057;font-weight:700">Block / Vùng</th>'
   for group_name in sum_pivot.columns:
    if str(group_name)=="Tổng":
     bg="#e8f5e9";fg="#1b4332"
    else:
     bg=color_for(str(group_name));fg="#ffffff"
    html_table+=f'<th style="{cell_css}background:{bg};color:{fg};font-weight:700">{html.escape(str(group_name))}</th>'
   html_table+='</tr></thead><tbody>'
   for loc,row in sum_pivot.iterrows():
    is_total=str(loc)=="TỔNG"
    html_table+='<tr>'
    label_style=cell_css+('background:#e8f5e9;color:#1b4332;font-weight:700;' if is_total else 'background:#fff;color:#495057;font-weight:500;')
    html_table+=f'<th style="{label_style}">{html.escape(str(loc))}</th>'
    for value in row:
     shown="" if pd.isna(value) or value==0 else f"{int(value):,}"
     data_style=cell_css+('background:#e8f5e9;color:#1b4332;font-weight:700;' if is_total else 'background:#fff;color:#343a40;')
     html_table+=f'<td style="{data_style}">{shown}</td>'
    html_table+='</tr>'
   html_table+='</tbody></table></div>'
   st.markdown(html_table,unsafe_allow_html=True)
   st.caption("Block/vùng xếp theo hàng; nhóm phân loại xếp theo cột. Tiêu đề nhóm đồng bộ màu với sơ đồ; số 0 để trống.")
  target_blocks=set(target["_block"].dropna())
  yard=d[d["_parts"].notna()].copy()
  if only_selected:yard=yard[yard["_block"].isin(target_blocks)]
  blocks=sorted(yard["_block"].unique())
  # Vẽ sơ đồ dạng mặt cắt bãi theo phong cách Desktop: bay ghép, lưới ô, wrap theo chiều rộng.
  import streamlit.components.v1 as components
  yard=d[d["_parts"].notna()].copy()
  if only_selected:
   target_blocks=set(target["_block"].dropna())
   yard=yard[yard["_block"].isin(target_blocks)]
  blocks=sorted(yard["_block"].unique())
  if st.button("↻ Làm mới sơ đồ",key="refresh_schematic"):
   st.rerun()
  svg_parts=[]
  svg_width=1500
  cell_w=22
  cell_h=19
  bay_gap=36
  block_label_w=48
  bay_pairs_per_line=8
  block_sections=[]
  for block in blocks:
   bd=yard[yard["_block"].eq(block)].copy()
   btarget=target[target["_block"].eq(block)].copy()
   max_bay=int(pd.to_numeric(bd["_bay"],errors="coerce").max() or 1)
   max_row=max(1,int(pd.to_numeric(bd["_row"],errors="coerce").max() or 1))
   max_tier=max(1,int(pd.to_numeric(bd["_tier"],errors="coerce").max() or 1))
   if only_selected:
    pairs=sorted({((int(v)-1)//2)*2+1 for v in btarget["_bay"].dropna()})
    # Khi container mục tiêu là 40', bổ sung cặp footprint kế tiếp để thấy dấu gạch chéo.
    for _,rr in bd.iterrows():
     if re.search(r"40",str(rr.get("Kích cỡ",""))) and int(rr["_bay"]) in set(btarget["_bay"].dropna().astype(int)):
      pairs.append(((int(rr["_bay"])+1)//2)*2+1)
    pairs=sorted(set(pairs))
   else:
    pairs=list(range(1,max_bay+1,2))
   if not pairs:continue
   # bay cell records map; chọn mục tiêu ưu tiên nếu dữ liệu vị trí trùng.
   record_map={}
   for _,rr in bd.iterrows():
    if pd.isna(rr["_row"]) or pd.isna(rr["_tier"]) or pd.isna(rr["_bay"]):continue
    key=(int(rr["_bay"]),int(rr["_row"]),int(rr["_tier"]))
    if key not in record_map or rr["_key"] in target_keys:record_map[key]=rr
   target_cells={(int(rr["_bay"]),int(rr["_row"]),int(rr["_tier"])):rr for _,rr in btarget.iterrows()
                 if pd.notna(rr["_bay"]) and pd.notna(rr["_row"]) and pd.notna(rr["_tier"])}
   footprint=set()
   for _,rr in bd.iterrows():
    if not re.search(r"40",str(rr.get("Kích cỡ",""))):continue
    try:
     source_bay,rrr,ttt=int(rr["_bay"]),int(rr["_row"]),int(rr["_tier"])
     display_pair=((source_bay+1)//2)*2+1
     if display_pair in pairs:footprint.add((display_pair,rrr,ttt))
    except:pass
   bay_w=max_row*cell_w
   pair_w=bay_w+bay_gap
   pairs_per_line=max(1,min(bay_pairs_per_line,int((svg_width-block_label_w-16)//pair_w)))
   lines=[pairs[i:i+pairs_per_line] for i in range(0,len(pairs),pairs_per_line)]
   line_h=max_tier*cell_h+43
   section_h=len(lines)*line_h+28
   block_sections.append((block,bd,btarget,pairs,record_map,target_cells,footprint,max_row,max_tier,bay_w,pair_w,lines,line_h,section_h))
  total_h=sum(sec[-1]+22 for sec in block_sections)+30
  # Tính chiều rộng theo số bay và khoảng cách riêng của từng block.
  content_svg_width=max([block_label_w+len(line)*sec[10]+24 for sec in block_sections for line in sec[11]] or [500])
  svg_width=max(500,min(1500,content_svg_width))
  svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{content_svg_width}" viewBox="0 0 {content_svg_width} {max(250,total_h)}" role="img">']
  svg.append('<style>text{font-family:Arial,sans-serif}.block{font-size:16px;font-weight:bold;fill:#17324d}.baylabel{font-size:12px;font-weight:bold;fill:#17324d}.rowlabel{font-size:10px;fill:#34495e}.celltext{font-size:8px;font-weight:bold;fill:#fff}.grid{stroke:#30343b;stroke-width:.75}</style>')
  yy=14
  for sec in block_sections:
   (block,bd,btarget,pairs,record_map,target_cells,footprint,max_row,max_tier,bay_w,pair_w_local,lines,line_h,section_h)=sec
   svg.append(f'<text class="block" x="8" y="{yy+max_tier*cell_h/2+4}">{html.escape(str(block))}</text>')
   for li,line in enumerate(lines):
    line_y=yy+li*line_h
    svg.append(f'<line x1="5" y1="{line_y+line_h-3}" x2="{content_svg_width-8}" y2="{line_y+line_h-3}" stroke="#9aa5b1" stroke-dasharray="4 3" stroke-width=".8"/>')
    for pi,pair in enumerate(line):
     x0=block_label_w+pi*pair_w_local
     svg.append(f'<text class="baylabel" text-anchor="middle" x="{x0+bay_w/2}" y="{line_y+13}">{pair:02d} ({pair+1:02d})</text>')
     for tier in range(1,max_tier+1):
      for row in range(1,max_row+1):
       xx=x0+(row-1)*cell_w; yycell=line_y+20+(max_tier-tier)*cell_h
       rec=record_map.get((pair,row,tier))
       if rec is None: rec=record_map.get((pair+1,row,tier))
       is_target=bool(rec is not None and str(rec["_key"]) in target_keys)
       is_foot=(pair,row,tier) in footprint
       fill="#ffffff";label=""
       if rec is not None:
        fill=color_for(str(rec.get(color_by,"Không rõ") or "Không rõ")) if is_target else "#a8adb3"
        if is_target and detail:
         # Nhãn trong ô luôn lấy theo trường đang chọn để tô màu.
         label=str((rec.get("Trọng lượng","") or "") if show_weight else (rec.get(color_by,"") or ""))
         if show_weight:
          label=label.replace(",","").replace(" ","")
          if label.endswith(".0"): label=label[:-2]
          label=label[:5]
         elif color_by=="Cảng Dỡ":
          # POD chỉ hiển thị các ký tự thứ 3 đến thứ 5.
          label=label[2:5]
         else:
          label=label[:5]
        elif is_target:label="✓"
       if is_foot and rec is None:
        fill="#fff"
       svg.append(f'<rect class="grid" x="{xx:.1f}" y="{yycell:.1f}" width="{cell_w}" height="{cell_h}" fill="{fill}"/>')
       if is_foot:
        svg.append(f'<path d="M{xx},{yycell} l{cell_w},{cell_h} M{xx+cell_w},{yycell} l-{cell_w},{cell_h}" stroke="#30343b" stroke-width=".65"/>')
       if label:
        svg.append(f'<text class="celltext" text-anchor="middle" x="{xx+cell_w/2}" y="{yycell+cell_h/2+3}">{html.escape(label)}</text>')
     row_y=line_y+20+max_tier*cell_h+12
     for row in range(1,max_row+1):
      svg.append(f'<text class="rowlabel" text-anchor="middle" x="{x0+(row-.5)*cell_w}" y="{row_y}">{row:02d}</text>')
   yy+=section_h+12
  svg.append('</svg>')
  svg_markup="".join(svg)
  zoom_html=f"""
  <style>
    html,body{{margin:0;padding:0}}
    #yardViewport{{width:100%;height:{max(250,total_h)}px;overflow-x:auto;overflow-y:visible;border:1px solid #e2e8f0;touch-action:pan-x pan-y;background:white;cursor:grab;overscroll-behavior:auto}}
    #yardCanvas{{transform-origin:0 0;width:{content_svg_width}px;height:{max(250,total_h)}px}}
    #yardCanvas svg{{display:block;width:{content_svg_width}px;height:{max(250,total_h)}px;max-width:none}}
    #zoomHint{{font:12px Arial;color:#475569;padding:5px 2px}}
  </style>
  <div id="zoomHint">PC: Ctrl + lăn chuột để zoom, kéo chuột để di chuyển · Mobile: chụm/mở 2 ngón để zoom, kéo 1 ngón để di chuyển</div>
  <div id="yardViewport"><div id="yardCanvas">{svg_markup}</div></div>
  <script>
  (() => {{
    const viewport=document.getElementById('yardViewport');
    const canvas=document.getElementById('yardCanvas');
    const svg=canvas.querySelector('svg');
    const baseW={content_svg_width}, baseH={max(250,total_h)};
    let scale=1, pinchStart=0, scaleStart=1, lastX=0,lastY=0,dragging=false;
    let touchMode='idle',touchStartX=0,touchStartY=0;
    const minScale=.5,maxScale=3;
    function applyScale(next,cx,cy) {{
      next=Math.max(minScale,Math.min(maxScale,next));
      const rect=viewport.getBoundingClientRect();
      const px=(cx===undefined?rect.width/2:cx-rect.left);
      const py=(cy===undefined?rect.height/2:cy-rect.top);
      const contentX=(viewport.scrollLeft+px)/scale;
      const contentY=(viewport.scrollTop+py)/scale;
      scale=next;
      canvas.style.width=(baseW*scale)+'px';
      canvas.style.height=(baseH*scale)+'px';\n      viewport.style.height=(baseH*scale)+'px';\n      if(window.frameElement)window.frameElement.style.height=(baseH*scale+70)+'px';
      svg.style.width=(baseW*scale)+'px';
      svg.style.height=(baseH*scale)+'px';
      viewport.scrollLeft=contentX*scale-px;
      viewport.scrollTop=contentY*scale-py;
    }}
    viewport.addEventListener('wheel',e=>{{
      if(!e.ctrlKey)return;
      e.preventDefault();
      applyScale(scale*(e.deltaY<0?1.12:1/1.12),e.clientX,e.clientY);
    }},{{passive:false}});
    viewport.addEventListener('touchstart',e=>{{
      if(e.touches.length===2){{
        touchMode='pinch';
        pinchStart=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);
        scaleStart=scale;
      }} else {{
        touchMode='one';
      }}
    }},{{passive:true}});
    viewport.addEventListener('touchmove',e=>{{
      if(e.touches.length===2&&touchMode==='pinch'&&pinchStart>0){{
        e.preventDefault();
        const dist=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);
        const cx=(e.touches[0].clientX+e.touches[1].clientX)/2;
        const cy=(e.touches[0].clientY+e.touches[1].clientY)/2;
        applyScale(scaleStart*dist/pinchStart,cx,cy);
      }}
      // Một ngón tay để trình duyệt tự cuộn viewport; khi tới mép, cuộn trang cha tiếp tục.
    }},{{passive:false}});
    viewport.addEventListener('touchend',e=>{{
      if(e.touches.length<2)pinchStart=0;
      if(e.touches.length===0)touchMode='idle';
      else if(e.touches.length===1)touchMode='one';
    }});
    viewport.addEventListener('mousedown',e=>{{if(e.button!==0)return;dragging=true;lastX=e.clientX;lastY=e.clientY;viewport.style.cursor='grabbing';}});
    window.addEventListener('mousemove',e=>{{if(!dragging||e.buttons!==1)return;viewport.scrollLeft-=e.clientX-lastX;viewport.scrollTop-=e.clientY-lastY;lastX=e.clientX;lastY=e.clientY;}});
    window.addEventListener('mouseup',()=>{{dragging=false;viewport.style.cursor='grab';}});
  }})();
  </script>
  """
  components.html(zoom_html,height=max(380,total_h+70),scrolling=False)
  st.caption("Ô vuông là vị trí thực tế theo Row/Tier. Viền vàng: container thuộc danh sách kiểm tra. Hover ô để xem thông tin chi tiết.")
  st.subheader("Danh sách container kiểm tra")
  st.dataframe(target.drop(columns=[x for x in target if x.startswith("_")],errors="ignore"),use_container_width=True)
  st.download_button("Tải danh sách kiểm tra CSV",target.drop(columns=[x for x in target if x.startswith("_")],errors="ignore").to_csv(index=False).encode("utf-8-sig"),"export_check.csv","text/csv")
 else:
  st.info("Chọn tàu/POD hoặc dán danh sách container để bắt đầu kiểm tra.")
elif page=="Giám sát bãi":
 from app.yard_monitor import render as render_yard_monitor
 render_yard_monitor(d)
elif page=="Lọc job tàu":
 from app.vessel_jobs import render as render_vessel_jobs
 render_vessel_jobs()
elif page=="Cấu hình":
 st.subheader("Cấu hình thống kê")
 with st.form("cfg"):
  yards=st.text_input("Bãi nối dài/vệ tinh (phân cách dấu phẩy)",",".join(cfg.get("satellite_yards",["TV1","TV2","TV3"])))
  excluded=st.text_input("Vùng/vị trí loại trừ",",".join(cfg.get("excluded_locations",["CV/TV"])))
  st.caption("Cấu hình này điều khiển phân tách tồn Tân Vũ và bãi vệ tinh trong báo cáo.")
  if st.form_submit_button("Lưu cấu hình"):
   cfg["satellite_yards"]=[x.strip().upper() for x in yards.split(",") if x.strip()]
   cfg["excluded_locations"]=[x.strip().upper() for x in excluded.split(",") if x.strip()]
   CFG.parent.mkdir(parents=True,exist_ok=True);CFG.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding="utf-8")
   st.success("Đã lưu cấu hình.")
 st.subheader("Màu theo hãng")
 carrier_colors=cfg.get("carrier_colors",{})
 if not isinstance(carrier_colors,dict): carrier_colors={}
 with st.form("carrier_color_config"):
  edited_colors={}
  remove_colors=[]
  for idx,(carrier,color) in enumerate(sorted(carrier_colors.items())):
   c1,c2,c3=st.columns([3,2,1])
   with c1: st.text_input("Hãng",value=carrier,key=f"carrier_name_{idx}",disabled=True)
   with c2: edited_colors[carrier]=st.color_picker("Màu",value=color if str(color).startswith("#") else "#b8bec6",key=f"carrier_color_{idx}")
   with c3:
    if st.checkbox("Xóa",key=f"carrier_delete_{idx}"): remove_colors.append(carrier)
  new_carrier=st.text_input("Thêm hãng mới",key="new_carrier_color_name")
  new_color=st.color_picker("Màu hãng mới",value="#3478C5",key="new_carrier_color_value")
  if st.form_submit_button("Lưu màu hãng"):
   updated={str(k).strip().upper():v for k,v in edited_colors.items() if str(k).strip() and k not in remove_colors}
   if new_carrier.strip(): updated[new_carrier.strip().upper()]=new_color
   cfg["carrier_colors"]=updated
   CFG.parent.mkdir(parents=True,exist_ok=True);CFG.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding="utf-8")
   st.success("Đã lưu cấu hình màu hãng.")
 st.caption("Khi chọn nhóm màu 'Hãng' ở Giám sát bãi, hãng có cấu hình dùng màu riêng; hãng chưa cấu hình và container không thuộc tàu được chọn giữ màu trung tính.")
 st.subheader("Thông tin kết nối")
 st.write("Supabase URL, key và bucket được đọc từ biến môi trường / secrets của máy chủ.")
 st.code("SUPABASE_URL\nSUPABASE_KEY\nSUPABASE_BUCKET")

"""Module độc lập giám sát sơ đồ bãi class Export."""
import re, html, hashlib
from pathlib import Path
import pandas as pd
import streamlit as st

def _color(value):
    palette=["#167D5A","#3478C5","#D97706","#8B5CF6","#C24165","#0F9BA8","#5B6B2B","#B45309","#475569","#BE185D","#2563EB","#15803D"]
    return palette[int(hashlib.md5(str(value).encode()).hexdigest()[:8],16)%len(palette)]

def _vessel_map():
    path=Path(__file__).resolve().parents[1]/"data"/"matau.txt"
    result={}
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            parts=line.strip().split("|",1)
            if len(parts)==2 and parts[0].strip():
                result[parts[0].strip().upper()]=parts[1].strip()
    except Exception:
        pass
    return result

def render(d):
    st.subheader("Giám sát bãi · Class Export")
    export=d[d["_dir"].astype(str).str.lower().eq("export")].copy()
    if export.empty:
        st.info("Snapshot hiện không có container class Export.")
        return
    cmap=_vessel_map()
    export["_vcode"]=export["Lịch trình tàu"].astype(str).str.strip().str.upper()
    export["_vessel_name"]=export["_vcode"].map(cmap).fillna(export["_vcode"]).replace("", "Chưa rõ tàu")
    export["_pod"]=export["Cảng Dỡ"].astype(str).str.strip().replace("", "Không rõ")
    export["_parts"]=export["Vị trí trên bãi"].map(lambda x: re.match(r"^(.+)-(\d+)-(\d+)-(\d+)$",str(x or "").strip().upper()))
    export=export[export["_parts"].notna()].copy()
    if export.empty:
        st.warning("Không tìm thấy vị trí bãi hợp lệ (Block-Bay-Row-Tier) cho hàng Export.")
        return
    export["_block"]=export["_parts"].map(lambda m:m.group(1))
    export["_bay"]=export["_parts"].map(lambda m:int(m.group(2)))
    export["_row"]=export["_parts"].map(lambda m:int(m.group(3)))
    export["_tier"]=export["_parts"].map(lambda m:int(m.group(4)))
    by=st.radio("Phân màu theo",["Tàu","POD"],horizontal=True,key="yard_monitor_color")
    only=st.checkbox("Chỉ hiển thị block/bay có container Export",True,key="yard_monitor_only")
    labels=st.checkbox("Hiện nhãn trong ô (tàu/POD + size)",True,key="yard_monitor_labels")
    export["_paint"]=export["_vessel_name"] if by=="Tàu" else export["_pod"]
    blocks=sorted(export["_block"].unique())
    st.caption(f"{len(export):,} container Export · {len(blocks)} block có vị trí · ánh xạ mã tàu từ data/matau.txt")
    import streamlit.components.v1 as components
    cw,ch,gap=25,22,9
    parts=['<div id="yardWrap" style="font-family:Arial;border:1px solid #dbe3ec;padding:8px;background:#fff">']
    for block in blocks:
        bd=export[export["_block"].eq(block)]
        bays=sorted(bd["_bay"].unique())
        pairs=sorted(set(((int(b)-1)//2*2+1 for b in bays))) if only else list(range(1,max(bays)+1,2))
        maxrow=max(1,int(bd["_row"].max()));maxtier=max(1,int(bd["_tier"].max()))
        parts.append(f'<h3 style="margin:10px 0;color:#17324d">{html.escape(str(block))}</h3><div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px">')
        for pair in pairs:
            parts.append('<div style="display:inline-block">')
            parts.append(f'<div style="text-align:center;font-weight:bold;font-size:12px;margin-bottom:4px">{pair:02d} ({pair+1:02d})</div>')
            parts.append('<div style="display:flex;border:1px solid #333">')
            for row in range(1,maxrow+1):
                parts.append('<div style="display:flex;flex-direction:column">')
                for tier in range(maxtier,0,-1):
                    cell=bd[((bd["_bay"]==pair)|(bd["_bay"]==pair+1))&(bd["_row"]==row)&(bd["_tier"]==tier)]
                    rec=cell.iloc[0] if not cell.empty else None
                    fill="#f8fafc";txt=""
                    if rec is not None:
                        fill=_color(rec["_paint"])
                        if labels:
                            txt=(str(rec["_vcode"])[:8] if by=="Tàu" else str(rec["_pod"])[:5])+" "+str(rec.get("Kích cỡ",""))[:3]
                    parts.append(f'<div title="{html.escape(str(rec.get("Container","")) if rec is not None else "")}" style="width:{cw}px;height:{ch}px;box-sizing:border-box;border:1px solid #48515b;background:{fill};color:white;font-size:7px;display:flex;align-items:center;justify-content:center;overflow:hidden;white-space:nowrap">{html.escape(txt)}</div>')
                parts.append(f'<div style="font-size:10px;text-align:center">{row:02d}</div></div>')
            parts.append('</div></div>')
        parts.append('</div>')
    parts.append('</div>')
    zoom_doc="""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{margin:0;font-family:Arial}#tools{position:sticky;top:0;background:#f1f5f9;padding:6px;z-index:5}
    button{padding:5px 12px;margin-right:5px}#vp{height:calc(100vh - 45px);overflow:auto;border:1px solid #cbd5e1;touch-action:pan-x pan-y}
    #canvas{transform-origin:0 0;width:max-content}#canvas svg{max-width:none}</style></head><body>
    <div id="tools"><button onclick="zoom(1.2)">＋ Zoom</button><button onclick="zoom(1/1.2)">－ Thu nhỏ</button><button onclick="reset()">100%</button><span id="pct">100%</span></div>
    <div id="vp"><div id="canvas">""" + "".join(parts) + """</div></div>
    <script>
    let s=1;const vp=document.getElementById('vp'),cv=document.getElementById('canvas');
    function zoom(f){let old=s;s=Math.max(.35,Math.min(3,s*f));cv.style.zoom=s;document.getElementById('pct').textContent=Math.round(s*100)+'%';}
    function reset(){s=1;cv.style.zoom=1;vp.scrollLeft=0;vp.scrollTop=0;document.getElementById('pct').textContent='100%';}
    vp.addEventListener('wheel',e=>{if(e.ctrlKey){e.preventDefault();zoom(e.deltaY<0?1.1:1/1.1)}},{passive:false});
    </script></body></html>"""
    components.html(zoom_doc,height=700,scrolling=False)
    groups=export.groupby("_paint").size().sort_values(ascending=False)
    st.markdown("#### Chú giải màu / số lượng")
    legend=[]
    for name,count in groups.items():
        legend.append({"Nhóm":name,"Container":int(count),"Màu":_color(name)})
    st.dataframe(pd.DataFrame(legend),use_container_width=True,hide_index=True)

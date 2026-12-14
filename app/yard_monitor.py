"""Giám sát bãi: sơ đồ toàn bãi, làm nổi bật tàu được chọn."""
import re, html, hashlib, json
from pathlib import Path
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

def _color(value):
    palette=["#167D5A","#3478C5","#D97706","#8B5CF6","#C24165","#0F9BA8","#5B6B2B","#B45309","#475569","#BE185D","#2563EB","#15803D","#0891B2","#9333EA"]
    return palette[int(hashlib.md5(str(value).encode("utf-8")).hexdigest()[:8],16)%len(palette)]

def _load_vessel_codes():
    mapping={}
    path=Path(__file__).resolve().parents[1]/"data"/"matau.txt"
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "|" not in line: continue
            code,name=line.split("|",1)
            code=code.strip().upper(); name=name.strip().upper()
            if code and name:
                mapping[name]=code
                mapping[re.sub(r"[^A-Z0-9]","",name)]=code
    except Exception:
        pass
    return mapping

def _vessel_code(value,mapping):
    name=str(value or "").strip().upper()
    return mapping.get(name,mapping.get(re.sub(r"[^A-Z0-9]","",name),name[:6]))

def render(d):
    st.subheader("Giám sát bãi")
    if d.empty or "_parts" not in d:
        st.info("Không có dữ liệu tồn bãi để dựng sơ đồ."); return
    yard=d[d["_parts"].notna()].copy()
    if yard.empty:
        st.info("Snapshot không có dữ liệu vị trí container."); return

    # Mặc định chỉ dựng các block có ít nhất một container class Export.
    only_export_blocks=st.checkbox("Chỉ xem hàng xuất",value=True,key="monitor_only_export_blocks")
    if only_export_blocks:
        export_rows=d[d.get("_dir",pd.Series(index=d.index,dtype=str)).astype(str).str.lower().eq("export")]
        export_blocks=set(export_rows["_block"].dropna().astype(str).str.strip()) if "_block" in export_rows.columns else set()
        yard=yard[yard["_block"].astype(str).str.strip().isin(export_blocks)].copy()
        if yard.empty:
            st.info("Không có block nào chứa container class Export trong dữ liệu hiện tại."); return

    vessel_col="Lịch trình tàu"
    vessel_code_map=_load_vessel_codes()
    size_col="Kích cỡ"
    pod_col="Cảng Dỡ"
    weight_col="Trọng lượng"
    carrier_col="Hãng"
    for col in [vessel_col,size_col,pod_col,weight_col,carrier_col]:
        if col not in yard.columns: yard[col]=""

    cfg_path=Path(__file__).resolve().parents[1]/"data"/"yard_config.json"
    try: monitor_cfg=json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception: monitor_cfg={}
    def _norm_carrier(value):
        return re.sub(r"\\s+"," ",str(value or "").strip()).upper()
    carrier_colors={_norm_carrier(k):str(v).strip() for k,v in monitor_cfg.get("carrier_colors",{}).items() if str(v).strip()}
    group=st.selectbox("Phân nhóm màu container tàu đã chọn",["Hãng","Kích cỡ","Cảng Dỡ","Trọng lượng"],index=0,key="monitor_color_group")
    group_col={"Hãng":carrier_col,"Kích cỡ":size_col,"Cảng Dỡ":pod_col,"Trọng lượng":weight_col}[group]
    if group=="Hãng":
        selected=[]
        selected_set=set()
        yard["_selected"]=True
    else:
        dir_series=yard["_dir"].astype(str).str.strip().str.lower() if "_dir" in yard.columns else pd.Series("",index=yard.index)
        export_mask=dir_series.eq("export")
        vessel_source=yard.loc[export_mask] if only_export_blocks else yard
        vessel_values=sorted({str(x).strip() for x in vessel_source[vessel_col].dropna() if str(x).strip() and str(x).strip().lower() not in {"nan","none"}})
        if only_export_blocks and "monitor_vessels" in st.session_state:
            st.session_state["monitor_vessels"]=[v for v in st.session_state["monitor_vessels"] if v in vessel_values]
        selected=st.multiselect("Chọn tàu cần giám sát",vessel_values,key="monitor_vessels")
        selected_set=set(selected)
        yard["_selected"]=yard[vessel_col].astype(str).str.strip().isin(selected_set) if selected_set else False
        if only_export_blocks:
            yard["_selected"]=yard["_selected"] & export_mask.loc[yard.index]
    yard["_group"]=yard[group_col].fillna("").astype(str).str.strip().replace("","Không rõ")
    yard["_carrier_key"]=yard[carrier_col].fillna("").astype(str).map(_norm_carrier)
    yard["_carrier_color"]=yard["_carrier_key"].map(carrier_colors)
    st.caption(f"{len(yard):,} container có vị trí · {yard['_block'].nunique():,} block · {len(selected):,} tàu đang chọn. Mặc định hiển thị toàn bộ sơ đồ bãi.")

    # Chuẩn hóa vị trí, lấy cấu hình tối đa từ dữ liệu tồn bãi của từng block.
    for col in ["_bay","_row","_tier"]:
        yard[col]=pd.to_numeric(yard[col],errors="coerce")
    yard=yard.dropna(subset=["_block","_bay","_row","_tier"]).copy()
    if yard.empty:
        st.warning("Không có bản ghi đủ Block/Bay/Row/Tier."); return
    yard[["_bay","_row","_tier"]]=yard[["_bay","_row","_tier"]].astype(int)
    blocks=sorted(yard["_block"].astype(str).unique())
    cell_w=34; cell_h=34; bay_gap=18; block_label_w=42; block_gap=18
    sections=[]
    for block in blocks:
        bd=yard[yard["_block"].astype(str).eq(block)].copy()
        max_bay=max(1,int(bd["_bay"].max())); max_row=max(1,int(bd["_row"].max())); max_tier=max(1,int(bd["_tier"].max()))
        pairs=list(range(1,max_bay+1,2)); pair_w=max_row*cell_w+bay_gap; pair_h=max_tier*cell_h+42
        record_map={}
        for _,r in bd.iterrows(): record_map.setdefault((int(r["_bay"]),int(r["_row"]),int(r["_tier"])),r)
        footprint=set()
        for _,r in bd.iterrows():
            size=str(r.get(size_col,"")).upper()
            if "40" in size or "45" in size: footprint.add((int(r["_bay"])+1,int(r["_row"]),int(r["_tier"])))
        parts=[f'<g class="blockTile" data-pairw="{pair_w}" data-pairh="{pair_h}"><text class="blk" x="5" y="17">{html.escape(block)}</text>']
        for pair in pairs:
            pg=[f'<g class="bayPair">']
            x0=block_label_w
            pg.append(f'<text class="bay" text-anchor="middle" x="{x0+max_row*cell_w/2}" y="13">{pair:02d} ({pair+1:02d})</text>')
            for tier in range(1,max_tier+1):
                for row in range(1,max_row+1):
                    xx=x0+(row-1)*cell_w; yc=20+(max_tier-tier)*cell_h
                    rec=record_map.get((pair,row,tier))
                    if rec is None: rec=record_map.get((pair+1,row,tier))
                    selected_rec=bool(rec is not None and bool(rec["_selected"]))
                    if rec is None:
                        fill="#f8fafc"
                    elif group=="Hãng":
                        configured_color=rec.get("_carrier_color")
                        fill=str(configured_color) if pd.notna(configured_color) and str(configured_color).strip() else "#b8bec6"
                    else:
                        fill=_color(rec["_group"]) if selected_rec else "#b8bec6"
                    pg.append(f'<rect x="{xx}" y="{yc}" width="{cell_w}" height="{cell_h}" fill="{fill}" stroke="#374151" stroke-width=".8"/>')
                    if (pair,row,tier) in footprint: pg.append(f'<path d="M{xx},{yc} l{cell_w},{cell_h} M{xx+cell_w},{yc} l-{cell_w},{cell_h}" stroke="#4b5563" stroke-width=".7"/>')
                    if rec is not None:
                        vessel=_vessel_code(rec.get(vessel_col,""),vessel_code_map); size=str(rec.get(size_col,"") or "").strip(); pod=str(rec.get(pod_col,"") or "").strip()
                        for txt,yy,fs in [(vessel,yc+cell_h*.29,max(5,min(9,cell_w/max(4,len(vessel))*1.5))),(size,yc+cell_h*.56,max(4.5,min(7.5,cell_w/max(3,len(size))*1.55))),(pod,yc+cell_h*.83,max(4,min(7,cell_w/max(3,len(pod))*1.45)))]:
                            pg.append(f'<text text-anchor="middle" font-family="Arial" font-weight="bold" fill="#fff" font-size="{fs:.1f}" x="{xx+cell_w/2}" y="{yy}">{html.escape(txt)}</text>')
                        pg.append(f'<title>{html.escape(vessel+" | "+size+" | "+pod)}</title>')
            row_y=20+max_tier*cell_h+12
            for row in range(1,max_row+1): pg.append(f'<text class="row" text-anchor="middle" x="{x0+(row-.5)*cell_w}" y="{row_y}">{row:02d}</text>')
            pg.append('</g>'); parts.extend(pg)
        parts.append('</g>'); sections.append("".join(parts))
    markup="".join(sections); initial_h=sum(180 for _ in sections)+20
    zoom_html=f"""
    <style>html,body{{margin:0;padding:0;width:100%;overflow:hidden}}#yardViewport{{width:100%;height:{initial_h}px;overflow:hidden;border:1px solid #e2e8f0;touch-action:pan-x pan-y;background:white;cursor:grab;box-sizing:border-box}}#yardCanvas{{width:100%}}#yardSvg{{display:block;width:100%;height:auto;max-width:none}}#zoomHint{{font:12px Arial;color:#475569;padding:5px 2px}}</style>
    <div id="zoomHint">PC: Ctrl + lăn chuột zoom, kéo để di chuyển · Mobile: chụm/mở 2 ngón zoom</div><div id="yardViewport"><svg id="yardSvg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 {initial_h}"><style>text{{font-family:Arial,sans-serif}}.blk{{font-size:16px;font-weight:bold;fill:#17324d}}.bay{{font-size:12px;font-weight:bold;fill:#17324d}}.row{{font-size:10px;fill:#34495e}}</style>{markup}</svg></div>
    <script>
    (()=>{{const vp=document.getElementById('yardViewport'),svg=document.getElementById('yardSvg'),blocks=[...svg.querySelectorAll('.blockTile')];let scale=1,drag=false,lx=0,ly=0,pinch=0,z0=1;
    function layout(){{const w=Math.max(260,vp.clientWidth-8),gap={block_gap};let y=8;blocks.forEach(b=>{{const pw=+b.dataset.pairw,ph=+b.dataset.pairh,avail=Math.max(1,Math.floor((w-48)/(pw+8))),pairs=[...b.querySelectorAll('.bayPair')];b.querySelector('.blk').setAttribute('x',5);let rows=Math.ceil(pairs.length/avail);pairs.forEach((p,i)=>p.setAttribute('transform',`translate(${{48+(i%avail)*(pw+8)}},${{24+Math.floor(i/avail)*(ph+5)}})`));b.setAttribute('transform',`translate(0,${{y}})`);b.setAttribute('data-height',24+rows*(ph+5));y+=24+rows*(ph+5)+gap;}});let total=y+8;svg.setAttribute('viewBox',`0 0 ${{w}} ${{total}}`);svg.style.height=(total*scale)+'px';vp.style.height=(total*scale)+'px';if(window.frameElement)window.frameElement.style.height=total*scale+45+'px';}}
    layout();new ResizeObserver(layout).observe(vp);
    vp.addEventListener('wheel',e=>{{if(e.ctrlKey){{e.preventDefault();scale=Math.max(.6,Math.min(2.2,scale*(e.deltaY<0?1.1:.9)));layout();}}}},{{passive:false}});
    vp.addEventListener('touchstart',e=>{{if(e.touches.length===2){{pinch=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);z0=scale}}}},{{passive:true}});
    vp.addEventListener('touchmove',e=>{{if(e.touches.length===2&&pinch){{e.preventDefault();let d=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);scale=Math.max(.6,Math.min(2.2,z0*d/pinch));layout();}}}},{{passive:false}});
    vp.addEventListener('touchend',e=>{{if(e.touches.length<2)pinch=0}});
    vp.addEventListener('mousedown',e=>{{drag=true;lx=e.clientX;ly=e.clientY}});window.addEventListener('mousemove',e=>{{if(drag&&e.buttons){{vp.scrollLeft-=e.clientX-lx;vp.scrollTop-=e.clientY-ly;lx=e.clientX;ly=e.clientY}}}});window.addEventListener('mouseup',()=>drag=false);
    }})();
    </script>
    """
    components.html(zoom_html,height=initial_h+45,scrolling=False)
    st.caption("Container thuộc tàu đã chọn được tô màu theo tiêu chí. Container còn lại hiển thị màu trung tính; sơ đồ luôn bao phủ toàn bộ bay của các block.")

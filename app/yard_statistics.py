"""Yard inventory statistics, reports, AV/DL and detailed inventory views."""
import re
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import *
from PySide6.QtWidgets import *
from widgets import Model, table, DryCarrierCellDelegate, AVTableDelegate
from settings import todayvn

class YardStatisticsMixin:
  def frames(self):
   ex={x.upper() for x in self.cfg.get('excluded_locations',[])};ys={x.upper() for x in self.cfg.get('satellite_yards',[])}
   good=self.df[~self.df['_pos'].isin(ex)].copy();sat=good[good['_pos'].isin(ys)].copy();tv=good[~good['_pos'].isin(ys)].copy();return good,tv,sat
  def _report_cell(self,row,col,text='',bold=False,color='#16324F',bg='#FFFFFF',align=Qt.AlignCenter):
   item=QTableWidgetItem(str(text))
   item.setTextAlignment(align | Qt.AlignVCenter)
   f=QFont('Times New Roman',12)
   f.setBold(bold);item.setFont(f);item.setForeground(QColor(color));item.setBackground(QColor(bg))
   self.report_table.setItem(row,col,item)
  def _render_yard_report(self,good,tv,sat,excluded):
    # Inventory totals are computed as: slots + zone aggregates - excluded zones.
    # Satellite zones are separated from main-yard totals; exclusion zones are omitted entirely.
    yards=[str(x).strip().upper() for x in self.cfg.get('satellite_yards',[]) if str(x).strip()]
    excluded_names={str(x).strip().upper() for x in self.cfg.get('excluded_locations',[]) if str(x).strip()}
    yards=list(dict.fromkeys(y for y in yards if y not in excluded_names))
    zone_by_name={}
    for z in getattr(self,'_zone_stats',[]) or []:
     if not isinstance(z,dict): continue
     name=str(z.get('zone','')).strip().upper()
     if name: zone_by_name[name]=z
    matched={y:zone_by_name[y] for y in yards if y in zone_by_name}
    excluded_zones={n:zone_by_name[n] for n in excluded_names if n in zone_by_name}
    def zcont(z): return int(float(z.get('total',0) or 0))
    def zteu(z): return int(float(z.get('c20',0) or 0))+2*int(float(z.get('c40',0) or 0))
    def zone_sum(mapping,fn): return sum(fn(z) for z in mapping.values())
    slot_all_cont=len(self.df); slot_all_teu=int(self.df['_teu'].sum())
    zone_all_cont=sum(zcont(z) for z in zone_by_name.values())
    zone_all_teu=sum(zteu(z) for z in zone_by_name.values())
    excluded_slot_cont=int(self.df['_pos'].astype(str).str.strip().str.upper().isin(excluded_names).sum())
    excluded_slot_teu=int(self.df.loc[self.df['_pos'].astype(str).str.strip().str.upper().isin(excluded_names),'_teu'].sum())
    excluded_zone_cont=zone_sum(excluded_zones,zcont); excluded_zone_teu=zone_sum(excluded_zones,zteu)
    sat_cont=zone_sum(matched,zcont); sat_teu=zone_sum(matched,zteu)
    # For configured satellite yards without zone aggregates, fall back to exact slot-position records.
    fallback_yards=[y for y in yards if y not in matched]
    fallback_sat=self.df[self.df['_pos'].astype(str).str.strip().str.upper().isin(fallback_yards)]
    sat_cont+=len(fallback_sat); sat_teu+=int(fallback_sat['_teu'].sum())
    all_cont=slot_all_cont+zone_all_cont-excluded_slot_cont-excluded_zone_cont
    all_teu=slot_all_teu+zone_all_teu-excluded_slot_teu-excluded_zone_teu
    tv_cont=all_cont-sat_cont; tv_teu=all_teu-sat_teu
    # Slot rows and non-satellite/non-excluded zone aggregates form the Tân Vũ category totals.
    main_slots=self.df[~self.df['_pos'].astype(str).str.strip().str.upper().isin(excluded_names|set(yards))].copy()
    main_zones={n:z for n,z in zone_by_name.items() if n not in excluded_names and n not in set(yards)}
    def slot_dir_count(frame,direction):
     return int(frame['_dir'].astype(str).str.lower().eq(direction).sum())
    import_cont=slot_dir_count(main_slots,'import')+sum(int((z.get('dirs') or {}).get('Import',0) or 0) for z in main_zones.values())
    export_cont=slot_dir_count(main_slots,'export')+sum(int((z.get('dirs') or {}).get('Export',0) or 0) for z in main_zones.values())
    empty_cont=int(main_slots['_fe'].astype(str).str.upper().eq('E').sum())+sum(int((z.get('dirs') or {}).get('Storage Empty',0) or 0) for z in main_zones.values())
    cold_cont=int(main_slots['_cargo'].astype(str).str.upper().eq('RF').sum())+sum(int((z.get('cargos') or {}).get('RF',0) or 0) for z in main_zones.values())
    # TEU category values from slots plus zone c20/c40 (RF/empty category totals are container counts).
    def zone_dir_teu(z,key):
     dirs=z.get('dirs') or {}; share=float(dirs.get(key,0) or 0); total=float(z.get('total',0) or 0)
     return (int(float(z.get('c20',0) or 0))+2*int(float(z.get('c40',0) or 0)))*(share/total if total else 0)
    import_teu=int(main_slots.loc[main_slots['_dir'].astype(str).str.lower().eq('import'),'_teu'].sum())+round(sum(zone_dir_teu(z,'Import') for z in main_zones.values()))
    export_teu=int(main_slots.loc[main_slots['_dir'].astype(str).str.lower().eq('export'),'_teu'].sum())+round(sum(zone_dir_teu(z,'Export') for z in main_zones.values()))
    empty_slots=main_slots[main_slots['_fe'].astype(str).str.upper().eq('E')]
    empty_teu=int(empty_slots['_teu'].sum())+round(sum(zone_dir_teu(z,'Storage Empty') for z in main_zones.values()))
    cold_slots=main_slots[main_slots['_cargo'].astype(str).str.upper().eq('RF')]
    cold_teu=int(cold_slots['_teu'].sum())+sum(int(float(z.get('c20',0) or 0))+2*int(float(z.get('c40',0) or 0)) for z in main_zones.values() if int((z.get('cargos') or {}).get('RF',0) or 0)>0)
    total_row=8+len(yards);t=self.report_table
    t.clearSpans();t.setRowCount(total_row+1)
    for r in range(t.rowCount()):
     for c in range(4):t.setItem(r,c,QTableWidgetItem(''))
     t.setRowHeight(r,32)
    t.setRowHeight(0,48)
    for c,width in enumerate((198,199,86,89)):t.setColumnWidth(c,width)
    t.setSpan(0,0,1,2);self._report_cell(0,0,'BÁO CÁO TỒN BÃI TẠI CẢNG TÂN VŨ')
    self._report_cell(0,2,'Cont');self._report_cell(0,3,'Teu')
    self._report_cell(1,0,todayvn().strftime('%d/%m/%Y'));self._report_cell(1,1,'Tổng tồn Tân Vũ',True)
    self._report_cell(1,2,f'{tv_cont:,}',True,'#E53935');self._report_cell(1,3,f'{tv_teu:,}',True,'#E53935')
    rows=[('Cont hàng nhập',import_cont,import_teu),('Cont hàng xuất',export_cont,export_teu),('Cont vỏ',empty_cont,empty_teu),('Cont lạnh',cold_cont,cold_teu)]
    t.setSpan(2,0,4,1);self._report_cell(2,0,'Tổng tồn TV',True)
    for r,(label,cont,teu) in enumerate(rows,2):
     self._report_cell(r,1,label);self._report_cell(r,2,f'{cont:,}');self._report_cell(r,3,f'{teu:,}')
    t.setSpan(6,0,1,4);self._report_cell(6,0,'Lượng tồn chi tiết theo từng vùng')
    t.setSpan(7,0,1,2);self._report_cell(7,0,'Tồn tại bãi Tân Vũ cộng các bãi nối dài',True)
    self._report_cell(7,2,f'{all_cont:,}',True,'#E53935');self._report_cell(7,3,f'{all_teu:,}',True,'#E53935')
    for row,y in enumerate(yards,8):
     if y in matched: cont,teu=zcont(matched[y]),zteu(matched[y]);suffix=''
     else:
      yd=fallback_sat[fallback_sat['_pos'].astype(str).str.strip().str.upper().eq(y)]
      cont,teu=len(yd),int(yd['_teu'].sum());suffix=''
     t.setSpan(row,0,1,2);self._report_cell(row,0,f'Tồn tại bãi {y} {suffix}')
     self._report_cell(row,2,f'{cont:,}');self._report_cell(row,3,f'{teu:,}')
    t.setSpan(total_row,0,1,2);self._report_cell(total_row,0,'Tổng bãi nối dài',True)
    self._report_cell(total_row,2,f'{sat_cont:,}',True,'#E53935');self._report_cell(total_row,3,f'{sat_teu:,}',True,'#E53935')
    t.setStyleSheet("QTableWidget#yardReport{background:white;border:1px solid #9AAABD;border-radius:9px;gridline-color:#AAB7C6;color:#16324F;font-family:'Times New Roman';font-size:12pt;} QTableWidget#yardReport::item{padding:2px 5px;border:1px solid #AAB7C6;} ")
    t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    t.setFixedHeight(sum(t.rowHeight(r) for r in range(t.rowCount()))+4)
    snapshot_stamp = getattr(self, '_snapshot_created_at', '') or getattr(self, '_snapshot_timestamp', '') or ''
    if snapshot_stamp:
     try:
      from datetime import datetime
      stamp = datetime.fromisoformat(str(snapshot_stamp).replace('Z','+00:00')).astimezone().strftime('%d/%m/%Y %H:%M')
     except Exception:
      stamp = str(snapshot_stamp)
    else:
     stamp = 'JSON không cung cấp thời điểm cập nhật'
    self.report_json_stamp.setText(f'JSON cập nhật: {stamp}')
    self.report_note.setText(f'Tân Vũ: {tv_cont:,} Cont / {tv_teu:,} Teu · Zone matched: {len(matched)} · Loại trừ {excluded_zone_cont+excluded_slot_cont:,} Cont theo cấu hình.')
  def _render_dry_carrier_table(self,good):
   # Báo cáo vỏ khô theo hãng: giữ nguyên điều kiện nghiệp vụ từ bản nguồn.
   # Chỉ tính F/E=E, ISO kết thúc G0, nhóm ISO 22/25=20; 42/45=40; L5=45.
   d=good[(good['_fe'].astype(str).str.strip().str.upper()=='E') &
          good['_iso'].astype(str).str.strip().str.upper().str.endswith('G0')].copy()
   iso=d['_iso'].astype(str).str.strip().str.upper()
   d['_size_num']=iso.str.extract(r'^(22|25|42|45|L5)',expand=False).map(
       lambda x: '20' if x in ('22','25') else '40' if x in ('42','45') else '45' if x=='L5' else '')
   d=d[d['_size_num'].isin(['20','40','45'])].copy()
   d['_carrier']=(d['_carrier'].fillna('').astype(str).str.replace(r'\s+',' ',regex=True)
                  .str.strip().str.upper().replace('', 'KHÔNG RÕ'))
   d['_pos_norm']=d['_pos'].fillna('').astype(str).str.strip().str.upper()
   yards=[str(x).strip().upper() for x in self.cfg.get('satellite_yards',[]) if str(x).strip()]
   yards=list(dict.fromkeys(yards))
   groups=['TÂN VŨ']+yards
   # Tân Vũ là phần còn lại sau khi tách các bãi nối dài đang bật.
   allowed=set(yards)
   def in_area(frame,area):
    if area=='TÂN VŨ': return frame[~frame['_pos_norm'].isin(allowed)]
    return frame[frame['_pos_norm'].eq(area)]
   sizes=('20','40','45')
   carriers=d.groupby('_carrier',dropna=False).size().index.tolist()
   def area_counts(frame):
    counts=frame['_size_num'].value_counts()
    vals={z:int(counts.get(z,0)) for z in sizes}
    vals['Cont']=sum(vals[z] for z in sizes)
    vals['Teu']=vals['20']+2*(vals['40']+vals['45'])
    return vals
   # Sort theo tổng TEU giảm dần, ổn định khi đồng hạng.
   carrier_totals={}
   for carrier in carriers:
    part=d[d['_carrier'].eq(carrier)]
    carrier_totals[carrier]=sum(area_counts(in_area(part,g))['Teu'] for g in groups)
   carriers=sorted(carriers,key=lambda x:(-carrier_totals[x],x))
   area_totals={g:area_counts(in_area(d,g)) for g in groups}
   grand={k:sum(area_totals[g][k] for g in groups) for k in ('20','40','45','Cont','Teu')}

   t=self.dry_table
   t.setItemDelegate(DryCarrierCellDelegate(t,t))
   t.setShowGrid(False)
   t.clear();t.clearSpans()
   ncols=2+len(groups)*5+5
   t.setColumnCount(ncols);t.setRowCount(3+len(carriers)+1)
   t.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
   t.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
   t.setEditTriggers(QAbstractItemView.NoEditTriggers)
   t.setSelectionMode(QAbstractItemView.NoSelection)
   t.setFocusPolicy(Qt.NoFocus)
   peach='#C9DEEF'; blue='#DCEAF5'; white='#FFFFFF'; black='#18324F'; total_bg='#DCE9D5'; zebra='#F2F7FB'
   widths=[48,68]
   for _ in groups: widths.extend([44,44,44,58,58])
   widths.extend([58,58,58,66,66])
   for c,w in enumerate(widths): t.setColumnWidth(c,w)
   def cell(r,c,value='',bold=False,bg=white,fs=11):
    # Giữ ô 0 rỗng giống mẫu báo cáo Excel.
    if isinstance(value,(int,float)) and value==0: value=''
    item=QTableWidgetItem('' if value is None else str(value))
    item.setTextAlignment(Qt.AlignCenter|Qt.AlignVCenter)
    font=QFont('Arial',fs);font.setBold(bold);item.setFont(font)
    item.setForeground(QColor(black));item.setData(Qt.BackgroundRole,QColor(bg));item.setBackground(QColor(bg))
    t.setItem(r,c,item)
   # Header 3 tầng.
   for c,label in ((0,'STT'),(1,'Hãng')):
    t.setSpan(0,c,3,1);cell(0,c,label,False,peach,11)
   col=2
   for group in groups:
    t.setSpan(0,col,1,5)
    cell(0,col,'Tồn Tân Vũ' if group=='TÂN VŨ' else f'Tồn {group}',False,peach,12)
    t.setSpan(1,col,1,3);cell(1,col,'SIZE',True,peach,11)
    t.setSpan(1,col+3,1,2);cell(1,col+3,'Tổng',False,peach,11)
    for j,z in enumerate(sizes):cell(2,col+j,z,True,peach,11)
    cell(2,col+3,'Cont',False,peach,11);cell(2,col+4,'Teu',False,peach,11)
    col+=5
   t.setSpan(0,col,1,5);cell(0,col,'TỔNG',True,peach,12)
   t.setSpan(1,col,1,3);cell(1,col,'SIZE',True,peach,11)
   t.setSpan(1,col+3,2,1);cell(1,col+3,'CONT',True,peach,11)
   t.setSpan(1,col+4,2,1);cell(1,col+4,'TEU',True,peach,11)
   for j,z in enumerate(sizes):cell(2,col+j,z,True,peach,11)
   # Dữ liệu theo hãng.
   for idx,carrier in enumerate(carriers,1):
    r=2+idx;bg=white if (idx-1)%2==0 else zebra
    cell(r,0,idx,False,bg);cell(r,1,carrier,False,bg)
    row_sum={z:0 for z in sizes};col=2
    part=d[d['_carrier'].eq(carrier)]
    for group in groups:
     vals=area_counts(in_area(part,group))
     for j,z in enumerate(sizes):
      cell(r,col+j,vals[z],False,bg);row_sum[z]+=vals[z]
     cell(r,col+3,vals['Cont'],False,bg);cell(r,col+4,vals['Teu'],False,bg)
     col+=5
    for j,z in enumerate(sizes):cell(r,col+j,row_sum[z],False,bg)
    row_cont=sum(row_sum.values());row_teu=row_sum['20']+2*(row_sum['40']+row_sum['45'])
    cell(r,col+3,row_cont,True,bg);cell(r,col+4,row_teu,True,bg)
   # Tổng cuối bảng.
   r=3+len(carriers);cell(r,0,'',True,total_bg);cell(r,1,'Tổng',True,total_bg)
   col=2
   for group in groups:
    vals=area_totals[group]
    for j,z in enumerate(sizes):cell(r,col+j,vals[z],True,total_bg)
    cell(r,col+3,vals['Cont'],True,total_bg);cell(r,col+4,vals['Teu'],True,total_bg)
    col+=5
   for j,z in enumerate(sizes):cell(r,col+j,grand[z],True,total_bg)
   cell(r,col+3,grand['Cont'],True,total_bg);cell(r,col+4,grand['Teu'],True,total_bg)
   for rr in range(t.rowCount()):t.setRowHeight(rr,28)
   t.setStyleSheet('QTableWidget#dryCarrierTable{background:#FFFFFF;border:1px solid #B7CBDC;color:#18324F;font-family:Arial;font-size:11pt;} QTableWidget#dryCarrierTable::item{padding:0px;border:0px;background:transparent;}')
   # Kích thước bảng bám sát nội dung, không kéo giãn thành vùng trắng lớn.
   table_width=sum(widths)+4
   t.setMinimumWidth(table_width);t.setMaximumWidth(table_width)
   t.setMinimumHeight(sum(t.rowHeight(rr) for rr in range(t.rowCount()))+4)
   t.setMaximumHeight(sum(t.rowHeight(rr) for rr in range(t.rowCount()))+4)
   total_cont=grand['Cont'];total_teu=grand['Teu']
   self.dry_title.setText(f'Tồn bãi vỏ ngày {todayvn():%d/%m/%Y}')
   self.dry_note.setText(f'Tổng tồn vỏ: {total_cont:,} Cont / {total_teu:,} Teu · {len(carriers)} hãng. Điều kiện: F/E = E, ISO kết thúc G0, cỡ 20/40/45; đã loại vị trí loại trừ theo cấu hình.')
  def _av_base(self, good):
   d=good[(good['_fe'].astype(str).str.upper()=='E') & good['_iso'].astype(str).str.upper().str.endswith('G0')].copy()
   d['_size_num']=d['_iso'].astype(str).str.extract(r'^(22|25|42|45|L5)',expand=False).map(lambda x: '20' if x in ('22','25') else '40' if x in ('42','45') else '45' if x=='L5' else '')
   d=d[d['_size_num'].isin(['20','40','45'])].copy()
   d['_carrier']=d['_carrier'].fillna('').astype(str).str.replace(r'\s+',' ',regex=True).str.strip().str.upper().replace('', 'KHÔNG RÕ')
   d['_status']=d.get('Container status',pd.Series('',index=d.index)).fillna('').astype(str).str.strip().str.upper()
   d['_clean_raw']=d.get('Tình trạng vệ sinh',pd.Series('',index=d.index)).fillna('').astype(str).str.strip()
   clean=d['_clean_raw'].str.upper()
   d['_clean']=''
   d.loc[clean.str.startswith(('1.','3.')),'_clean']='Đã vệ sinh'
   d.loc[clean.str.startswith('2.'),'_clean']='Chưa vệ sinh'
   d['_class']=d['_status'].map({'AV':'AV','DL':'DL'}).fillna('Chưa phân loại')
   # Chỉ giữ bãi chính, loại cả bãi nối dài và vị trí loại trừ trước khi khử trùng.
   excluded={str(x).strip().upper() for x in self.cfg.get('excluded_locations',[]) if str(x).strip()}
   yards={str(x).strip().upper() for x in self.cfg.get('satellite_yards',[]) if str(x).strip()}
   d=d[~d['_pos'].astype(str).str.strip().str.upper().isin(excluded|yards)].copy()
   # Nếu trùng container, ưu tiên bản ghi có trạng thái vệ sinh rõ; đã vệ sinh ưu tiên cao nhất.
   d['_clean_priority']=d['_clean'].map({'Đã vệ sinh':2,'Chưa vệ sinh':1}).fillna(0)
   d=d.sort_values(['_clean_priority'],ascending=False).drop_duplicates('Container',keep='first')
   return d
  def _av_set_item(self, tw, row, col, value, bg, bold=False, color='#18324F', align=Qt.AlignCenter):
   item=QTableWidgetItem(str(value)); item.setTextAlignment(align|Qt.AlignVCenter); item.setBackground(QColor(bg)); item.setForeground(QColor(color)); item.setFont(QFont('Arial',9,QFont.Bold if bold else QFont.Normal)); tw.setItem(row,col,item)
  def _av_make_unified_table(self, d, common):
   """Render four AV/DL summaries in one fixed-column grid; no nested QTableWidgets."""
   tw=self.av_table
   # Widths are tuned to fit a normal desktop content area; on smaller screens
   # the ONE table scrolls horizontally instead of shrinking individual panels.
   av_widths=[52,43,43,43,43,43,43,50,50]
   small_widths=[52,39,39,39,46,46]
   sections=[('AV',9,av_widths,True),('DL',9,av_widths,True),('CHƯA PHÂN LOẠI',6,small_widths,False),('TỔNG HỢP ALL / TEU',6,small_widths,False)]
   gap=12
   starts=[]; widths=[]; col=0
   for i,(_,n,w,_) in enumerate(sections):
    starts.append(col); widths.extend(w); col+=n
    if i<len(sections)-1: widths.append(gap); col+=1
   nrows=4+len(common)+1
   tw.clearSpans(); tw.clear(); tw.setRowCount(nrows); tw.setColumnCount(len(widths))
   tw.setUpdatesEnabled(False)
   for c,w in enumerate(widths): tw.setColumnWidth(c,w)
   # Gap columns stay blank and visually separate the four panels.
   for r in range(nrows): tw.setRowHeight(r,28 if r<4 else 26)
   tw.setRowHeight(0,32); tw.setRowHeight(nrows-1,29)
   blue='#DCEAF5'; title_blue='#C9DEEF'; zebra='#F2F7FB'; white='#FFFFFF'; total_bg='#DCE9D5'; text='#234765'
   def setcell(r,c,v,bg,bold=False,align=Qt.AlignCenter,fg='#18324F'):
    self._av_set_item(tw,r,c,v,bg,bold,fg,align)
   def merged(r,c,rs,cs,v,bg=blue,bold=True):
    tw.setSpan(r,c,rs,cs); setcell(r,c,v,bg,bold)
   for idx,(title,n,w,is_split) in enumerate(sections):
    st=starts[idx]
    merged(0,st,1,n,title,title_blue,True)
    if is_split:
     merged(1,st,3,1,'HÃNG')
     merged(1,st+1,1,3,'Đã vệ sinh'); merged(1,st+4,1,3,'Chưa vệ sinh'); merged(1,st+7,1,2,'Tổng')
     merged(2,st+1,1,3,'SIZE'); merged(2,st+4,1,3,'SIZE')
     merged(2,st+7,2,1,'Cont'); merged(2,st+8,2,1,'TEU')
     for j,v in enumerate(('20','40','45','20','40','45'),1): setcell(3,st+j,v,blue,True,fg=text)
    else:
     merged(1,st,3,1,'HÃNG'); merged(1,st+1,1,5,'Tổng')
     merged(2,st+1,1,3,'SIZE'); merged(2,st+4,2,1,'Cont'); merged(2,st+5,2,1,'TEU')
     for j,v in enumerate(('20','40','45'),1): setcell(3,st+j,v,blue,True,fg=text)
    # Data rows and panel totals.
    frame=d if title=='TỔNG HỢP ALL / TEU' else d[d['_class'].eq(title if title in ('AV','DL') else 'Chưa phân loại')]
    grand=[0]*(n-1)
    for ri,line in enumerate(common):
     sub=frame[frame['_carrier'].eq(line)]
     if is_split:
      vals=[]
      for clean_name in ('Đã vệ sinh','Chưa vệ sinh'):
       vals.extend([int(((sub['_clean']==clean_name)&(sub['_size_num']==size)).sum()) for size in ('20','40','45')])
      cont=sum(vals); teu=vals[0]+2*vals[1]+2*vals[2]+vals[3]+2*vals[4]+2*vals[5]
     else:
      vals=[int((sub['_size_num']==size).sum()) for size in ('20','40','45')]
      cont=sum(vals); teu=vals[0]+2*vals[1]+2*vals[2]
     values=[line]+vals+[cont,teu]; bg=zebra if ri%2 else white
     for j,v in enumerate(values):
      txt='-' if isinstance(v,int) and v==0 else (f'{v:,}'.replace(',','.') if isinstance(v,int) else v)
      setcell(4+ri,st+j,txt,bg,j==0 or j>=n-2,Qt.AlignLeft if j==0 else Qt.AlignCenter)
     for j,v in enumerate(values[1:]): grand[j]+=v
    total=['Tổng']+grand
    for j,v in enumerate(total):
     # The first total cell is text ('Tổng'); format thousands only for numbers.
     if isinstance(v, (int, float)):
      txt='-' if v==0 else f'{v:,}'.replace(',','.')
     else:
      txt=str(v)
     setcell(4+len(common),st+j,txt,total_bg,True,Qt.AlignLeft if j==0 else Qt.AlignCenter,'#244B35')
   # Khe ngăn bảng chỉ là khoảng trắng, không vẽ đường kẻ dọc.
   gap_columns=[]
   for i in range(1,len(sections)):
    gap_col=starts[i]-1; gap_columns.append(gap_col)
    for r in range(nrows):
     it=QTableWidgetItem(''); it.setFlags(Qt.NoItemFlags); tw.setItem(r,gap_col,it)
   tw.setItemDelegate(AVTableDelegate(tw,gap_columns,tw))
   tw.setShowGrid(False)
   tw.setStyleSheet('QTableWidget#avUnifiedTable{background:#FFFFFF;border:1px solid #B7CBDC;color:#18324F;font-family:Arial;font-size:9pt;} QTableWidget#avUnifiedTable::item{padding:2px 3px;border:0px;background:transparent;}')
   tw.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel); tw.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
   # Không có thanh cuộn dọc bên trong bảng: hiển thị đủ từ header đến dòng Tổng.
   tw.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
   full_height=sum(tw.rowHeight(r) for r in range(tw.rowCount()))+tw.horizontalHeader().height()+tw.frameWidth()*2+6
   tw.setMinimumHeight(full_height); tw.setMaximumHeight(full_height); tw.resize(tw.width(),full_height)
   tw.setUpdatesEnabled(True); tw.show(); tw.updateGeometry(); tw.viewport().update(); tw.repaint()
  def render_av_reports(self, good):
   d=self._av_base(good); self._av_data=d
   common=sorted(d['_carrier'].dropna().astype(str).unique().tolist()); self._av_common_lines=common
   self._av_make_unified_table(d,common)
   self.av_summary_note.setText(f'Chỉ tính vỏ khô F/E=E, ISO kết thúc G0 tại bãi chính Tân Vũ. Đã loại bãi nối dài/vị trí loại trừ · {len(d):,} cont · AV {(d["_class"]=="AV").sum():,} · DL {(d["_class"]=="DL").sum():,} · Chưa phân loại {(d["_class"]=="Chưa phân loại").sum():,}.')
   self.av_carrier.blockSignals(True); self.av_carrier.clear(); self.av_carrier.addItem('Tất cả hãng'); self.av_carrier.addItems(common); self.av_carrier.blockSignals(False)
  def _av_summary_frame(self, frame, mode):
   lines=sorted(getattr(self,'_av_common_lines',[])); out=[]
   for line in lines:
    sub=frame[frame['_carrier']==line]
    if mode in ('AV','DL'):
     vals={f'{clean} {size}':int(((sub['_clean']==clean)&(sub['_size_num']==size)).sum()) for clean in ('Đã vệ sinh','Chưa vệ sinh') for size in ('20','40','45')}
     cont=sum(vals.values()); teu=vals['Đã vệ sinh 20']+2*vals['Đã vệ sinh 40']+2*vals['Đã vệ sinh 45']+vals['Chưa vệ sinh 20']+2*vals['Chưa vệ sinh 40']+2*vals['Chưa vệ sinh 45']
     out.append({'Hãng':line,**vals,'Cont':cont,'TEU':teu})
    else:
     vals={size:int((sub['_size_num']==size).sum()) for size in ('20','40','45')};out.append({'Hãng':line,**vals,'Cont':sum(vals.values()),'TEU':vals['20']+2*vals['40']+2*vals['45']})
   return pd.DataFrame(out)
  def _av_filtered(self):
   d=getattr(self,'_av_data',pd.DataFrame()).copy()
   if d.empty:return d
   st=self.av_status.currentText();cl=self.av_clean.currentText();sz=self.av_size.currentText();car=self.av_carrier.currentText()
   if st!='Tất cả':d=d[d['_class']==st]
   if cl!='Tất cả':d=d[d['_clean']==cl]
   if sz!='Tất cả':d=d[d['_size_num']==sz]
   if car!='Tất cả hãng':d=d[d['_carrier']==car]
   cols=['Container','_carrier','_size_num','_class','_clean_raw','Ngày Nhập Bãi','Số ngày lưu bãi','Vị trí trên bãi']
   cols=[x for x in cols if x in d.columns]
   return d[cols].rename(columns={'_carrier':'Hãng khai thác','_size_num':'Kích cỡ','_class':'Phân loại','_clean_raw':'Tình trạng vệ sinh','Ngày Nhập Bãi':'Ngày vào bãi','Số ngày lưu bãi':'Ngày tồn bãi','Vị trí trên bãi':'Vị trí'})
  def refresh_av_detail(self):
   if not hasattr(self,'av_detail_table') or not hasattr(self,'_av_data'):return
   d=self._av_filtered()
   self.av_detail_table.setModel(Model(d.reset_index(drop=True)))
   # Mở rộng QTableView theo đúng số dòng dữ liệu; tuyệt đối không để bảng tự
   # cuộn dọc bên trong. Thanh cuộn dọc duy nhất thuộc QScrollArea của toàn tab.
   self.av_detail_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
   self.av_detail_table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
   self.av_detail_table.verticalHeader().setDefaultSectionSize(29)
   rows=self.av_detail_table.model().rowCount()
   header=self.av_detail_table.horizontalHeader()
   header.setVisible(True)
   head_h=max(header.height(), header.sizeHint().height(), 30)
   frame=self.av_detail_table.frameWidth()*2
   full_h=head_h + rows*29 + frame + 12
   full_h=max(58, full_h)
   self.av_detail_table.setMinimumHeight(full_h)
   self.av_detail_table.setMaximumHeight(full_h)
   self.av_detail_table.setFixedHeight(full_h)
   self.av_detail_table.updateGeometry()
   # Buộc layout của group và trang cuộn tính lại sizeHint sau khi số dòng đổi.
   detail_l=self.av_detail_table.parentWidget().layout()
   if detail_l: detail_l.invalidate(); detail_l.activate()
   detailbox=self.av_detail_table.parentWidget().parentWidget()
   if detailbox: detailbox.updateGeometry()
   page=self.av_table.parentWidget()
   if page and page.layout(): page.layout().invalidate(); page.layout().activate()
   if hasattr(self,'av_page_scroll'):
    self.av_page_scroll.widget().adjustSize()
   self.av_detail_note.setText(f'{len(d):,} container phù hợp điều kiện lọc.')
  def copy_av_tables(self):
   if not hasattr(self,'av_table') or getattr(self,'_av_data',None) is None:return
   tw=self.av_table
   # Capture the complete report including columns outside the visible viewport.
   old_size=tw.size(); old_min=tw.minimumSize(); old_max=tw.maximumSize()
   content_width=sum(tw.columnWidth(c) for c in range(tw.columnCount()))+tw.frameWidth()*2+4
   content_height=sum(tw.rowHeight(r) for r in range(tw.rowCount()))+tw.frameWidth()*2+4
   tw.setMinimumSize(content_width,content_height); tw.setMaximumSize(content_width,content_height); tw.resize(content_width,content_height)
   pix=QPixmap(tw.size()); pix.fill(QColor('#FFFFFF')); painter=QPainter(pix); tw.render(painter); painter.end()
   QApplication.clipboard().setImage(pix.toImage())
   tw.setMinimumSize(old_min); tw.setMaximumSize(old_max); tw.resize(old_size); tw.updateGeometry()
   QMessageBox.information(self,'Copy bảng','Đã copy đầy đủ 4 bảng AV/DL thành ảnh.')
  def export_av_summary(self):
   if not hasattr(self,'_av_data'):return
   path,_=QFileDialog.getSaveFileName(self,'Xuất báo cáo AV/DL','Bao_cao_AV_DL.xlsx','Excel (*.xlsx)')
   if not path:return
   d=self._av_data
   try:
    with pd.ExcelWriter(path,engine='openpyxl') as writer:
     for key in ('AV','DL','Chưa phân loại','ALL'):
      x=d if key=='ALL' else d[d['_class']==key]
      mode=key if key in ('AV','DL') else 'ALL'
      self._av_summary_frame(x,mode).to_excel(writer,sheet_name=key[:31],index=False)
    QMessageBox.information(self,'Xuất Excel','Đã xuất 4 bảng tổng hợp AV/DL/Chưa phân loại/ALL.')
   except Exception as e:QMessageBox.critical(self,'Lỗi xuất Excel',str(e))
  def export_av_detail(self):
   d=self._av_filtered()
   if d.empty:QMessageBox.information(self,'Xuất chi tiết','Không có dữ liệu phù hợp.');return
   path,_=QFileDialog.getSaveFileName(self,'Xuất chi tiết AV/DL','Chi_tiet_AV_DL.xlsx','Excel (*.xlsx)')
   if not path:return
   try:d.to_excel(path,index=False);QMessageBox.information(self,'Xuất Excel','Đã xuất danh sách chi tiết.')
   except Exception as e:QMessageBox.critical(self,'Lỗi xuất Excel',str(e))
  def copy_dry_table(self):
   if not hasattr(self,'dry_table') or self.dry_table.rowCount()==0:
    QMessageBox.information(self,'Copy bảng','Chưa có dữ liệu vỏ khô để sao chép.');return
   QApplication.clipboard().setImage(self.dry_table.grab().toImage())
   QMessageBox.information(self,'Copy bảng thành ảnh','Đã copy bảng vỏ khô theo hãng thành ảnh vào clipboard.')
  def copy_yard_report(self):
   if not hasattr(self,'report_table') or self.report_table.rowCount()==0:
    QMessageBox.information(self,'Copy bảng','Chưa có dữ liệu báo cáo để sao chép.');return
   pix=self.report_table.grab()
   QApplication.clipboard().setImage(pix.toImage())
   QMessageBox.information(self,'Copy bảng thành ảnh','Đã copy toàn bộ bảng tồn bãi thành ảnh. Anh có thể dán trực tiếp vào Outlook, Word hoặc Excel.')
  def refreshstats(self):
   if self.df.empty:return
   good,tv,sat=self.frames()
   excluded=int(self.df['_pos'].isin({x.upper() for x in self.cfg.get('excluded_locations',[])}).sum())
   if hasattr(self,'sm'):
    for m,v in zip(self.sm,[f'{len(good):,} cont · {good["_teu"].sum():,.0f} Teus',f'{len(tv):,} cont · {tv["_teu"].sum():,.0f} Teus',f'{len(sat):,} cont · {sat["_teu"].sum():,.0f} Teus',f'{excluded:,} cont']):m.set(v)
   if self.sub=='Tổng quan':
    self._render_yard_report(good,tv,sat,excluded)
    return
   d=good.copy();s=self.sub
   if s=='Theo hãng tàu':
    d=d.groupby('_carrier').agg(Cont=('Container','count'),Teus=('_teu','sum')).reset_index().rename(columns={'_carrier':'Hãng khai thác'}).sort_values('Teus',ascending=False)
   elif s=='Theo kích cỡ':
    d=d.groupby('Kích cỡ').agg(Cont=('Container','count'),Teus=('_teu','sum')).reset_index().sort_values('Teus',ascending=False)
   elif s=='Theo trạng thái':
    col='Trạng thái Container' if 'Trạng thái Container' in d else 'F/E';d=d.groupby(col).agg(Cont=('Container','count'),Teus=('_teu','sum')).reset_index()
   elif s=='Vỏ khô theo hãng':
    self._render_dry_carrier_table(good)
    return
   elif s=='Thống kê AV/DL':
    self.render_av_page_now()
    return
   # Chi tiết tồn bãi is the full raw inventory, never the overview report.
   q=self.search.text().strip() if hasattr(self,'search') else ''
   if q and not d.empty:d=d[d.astype(str).apply(lambda c:c.str.contains(re.escape(q),case=False,na=False)).any(axis=1)]
   d=d.drop(columns=[c for c in d if c.startswith('_')],errors='ignore')
   self.stable.setModel(Model(d.reset_index(drop=True)))
   self.snote.setText(f'{len(d):,} dòng hiển thị. Tổng tồn bãi {len(good):,} cont / {good["_teu"].sum():,.0f} Teus.')

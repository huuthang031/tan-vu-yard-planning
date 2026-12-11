from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import pandas as pd
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QBrush, QPen, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QComboBox, QRadioButton, QButtonGroup, QPlainTextEdit, QFileDialog,
    QTableView, QHeaderView, QAbstractItemView, QGraphicsView, QGraphicsScene,
    QGraphicsRectItem, QGraphicsTextItem, QGraphicsItem, QMessageBox, QGroupBox, QSplitter,
    QFrame, QLineEdit, QFormLayout, QScrollArea, QListWidget, QListWidgetItem
)
from PySide6.QtCore import QAbstractTableModel
import hashlib

CONTAINER_RE = re.compile(r"(?<![A-Z0-9])[A-Z]{4}\s*-?\s*\d{7}(?![A-Z0-9])", re.I)
PORT_COLORS = [
    "#2563EB", "#16A34A", "#F59E0B", "#9333EA", "#DC2626",
    "#0891B2", "#EA580C", "#4F46E5", "#65A30D", "#DB2777",
    "#0F766E", "#7C3AED", "#B45309", "#0369A1", "#BE123C",
    "#15803D", "#A16207", "#6D28D9", "#0E7490", "#9F1239",
]
GRAY = "#A6A6A6"
EMPTY = "#FFFFFF"

def normalize_header(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper().replace("\\n", " ").replace("_", " ")
    return re.sub(r"[^A-Z0-9]", "", text)

def normalize_port_code(value):
    # POD in shipping lists can contain alphanumeric port codes, e.g. HKHK1.
    # Strip the first two country characters and retain the final 3-char port code.
    text = re.sub(r"[^A-Z0-9]", "", str(value or "").upper().strip())
    if not text or not re.search(r"[A-Z]", text):
        return ""
    if len(text) >= 5:
        text = text[-3:]
    return text if len(text) == 3 and re.search(r"[A-Z]", text) else ""

def find_header_columns(rows):
    """Find container and discharge-port columns, always preferring POD over DEST."""
    container_aliases = {
        "CONTAINER", "CONTAINERNO", "CONTAINERNUMBER", "CONTAINERID",
        "CONTNO", "CNTRNO", "EQUIPMENTNO", "EQUIPMENTNUMBER"
    }
    dest_aliases = {
        "DEST", "DESTINATION", "FINALDESTINATION", "PORTDESTINATION",
        "DESTPORT", "CANGDICH", "CANGDEN"
    }

    best_pod = None
    best_dest = None

    for row_idx, row in enumerate(rows[:60]):
        normalized = [normalize_header(v) for v in row]
        cc = [
            i for i, h in enumerate(normalized)
            if h in container_aliases or
            ("CONTAINER" in h and ("NO" in h or "NUMBER" in h))
        ]
        if not cc:
            continue

        # POD is the authoritative discharge-port field. Accept common
        # spreadsheet variants such as "POD CODE", "POD (DISCHARGE)",
        # "PORT OF DISCHARGE (POD)" and "DISCHARGE PORT".
        pod_candidates = []
        for i, h in enumerate(normalized):
            if not h:
                continue
            if (
                h == "POD" or h.startswith("POD") or
                "PORTOFDISCHARGE" in h or "DISCHARGEPORT" in h or
                "DISCHPORT" in h
            ):
                score = 100
                if h == "POD":
                    score += 30
                elif "PORTOFDISCHARGE" in h or "DISCHARGEPORT" in h:
                    score += 20
                elif "CODE" in h:
                    score += 10
                pod_candidates.append((score, i))

        if pod_candidates:
            # Highest quality POD header wins; never fall back to DEST
            # merely because DEST appears earlier in the worksheet.
            _, pod_col = max(pod_candidates)
            candidate = (row_idx, cc[0], pod_col, True)
            if best_pod is None or row_idx < best_pod[0]:
                best_pod = candidate
            continue

        dest_candidates = [
            i for i, h in enumerate(normalized)
            if h in dest_aliases or h.startswith("DEST")
        ]
        if dest_candidates and best_dest is None:
            best_dest = (row_idx, cc[0], dest_candidates[0], False)

    return best_pod or best_dest or (None, None, None, False)


def extract_containers_from_excel(path):
    sheets=pd.read_excel(path,sheet_name=None,dtype=str,header=None)
    found=set(); ports={}; total_rows=0; cancelled=0
    for sheet in sheets.values():
        rows=sheet.fillna("").astype(str).values.tolist()
        hr,cc,pc,has_pod=find_header_columns(rows)
        for ri,row in enumerate(rows):
            total_rows+=1
            cells=[str(v).strip() for v in row]
            if any("cancel" in v.casefold() for v in cells):
                cancelled+=1; continue
            if hr is not None and ri<=hr: continue
            candidates=[cells[cc]] if cc is not None and cc<len(cells) else cells
            row_containers=set()
            for cell in candidates:
                row_containers.update(re.sub(r"\s+|-","",m).upper() for m in CONTAINER_RE.findall(cell.upper()))
            if not row_containers: continue
            port=normalize_port_code(cells[pc]) if pc is not None and pc<len(cells) else ""
            found.update(row_containers)
            if port:
                for c in row_containers: ports[c]=port
    return found,ports,total_rows,cancelled

def load_yard(path):
    df=path.copy() if isinstance(path,pd.DataFrame) else pd.read_excel(path,sheet_name=0,dtype=str)
    df.columns=[str(c).strip() for c in df.columns]
    required=["Container","Lịch trình tàu","Hướng","Vị trí trên bãi","Cảng Dỡ"]
    missing=[c for c in required if c not in df.columns]
    if missing: raise ValueError("File thiếu cột bắt buộc: "+", ".join(missing))
    for col in required: df[col]=df[col].fillna("").astype(str).str.strip()
    if "Kích cỡ" not in df.columns: df["Kích cỡ"]=""
    parsed=df["Vị trí trên bãi"].str.upper().str.extract(r"^([A-Z0-9]+)-(\d+)-(\d+)-(\d+)$")
    parsed.columns=["Block","Bay","Row","Tier"]
    for c in ("Bay","Row","Tier"): parsed[c]=pd.to_numeric(parsed[c],errors="coerce")
    out=pd.concat([df,parsed],axis=1)
    return out

def build_colors(values):
    vals=sorted({str(v).strip() or "Không rõ" for v in values})
    return {v:PORT_COLORS[i%len(PORT_COLORS)] for i,v in enumerate(vals)}

def build_container_colors(values):
    """Gán RGB duy nhất cho từng container mục tiêu, không lặp mã màu."""
    containers = sorted({normalize_container(v) for v in values if normalize_container(v)})
    colors = {}
    used = set()
    golden_angle = 137.50776405003785
    for i, container in enumerate(containers):
        seed = int(hashlib.sha256(container.encode("utf-8")).hexdigest()[:8], 16)
        hue = (i * golden_angle + (seed % 997) * 0.013) % 360.0
        saturation = 0.86 + ((seed >> 8) % 12) / 100.0
        value = 0.82 + ((seed >> 16) % 17) / 100.0
        step = 0
        while True:
            rgb = colorsys.hsv_to_rgb(hue / 360.0, min(0.98, saturation), min(0.98, value))
            color = "#{:02X}{:02X}{:02X}".format(*(round(c * 255) for c in rgb))
            if color not in used:
                break
            step += 1
            hue = (hue + 0.731 * step) % 360.0
        used.add(color)
        colors[container] = color
    return colors

def normalize_container(v):
    return re.sub(r"\s+|-","",str(v or "").upper()).strip()

def vgm_column(df):
    aliases={"VGM","VERIFIEDGROSSMASS","VERIFIEDGROSSWEIGHT","GROSSWEIGHT","VGM重量"}
    for col in df.columns:
        if normalize_header(col) in aliases or normalize_header(col).startswith("VGM"):
            return col
    return None

def vgm_tonnes(value):
    text=str(value or "").strip().replace(",","")
    m=re.search(r"-?\d+(?:\.\d+)?",text)
    if not m: return None
    try:
        n=float(m.group())
        # VGM in yard files is commonly kg; convert to tonnes.
        return n/1000 if n > 100 else n
    except Exception:
        return None

def prepare_result(df, mode, selected_vessel="", pasted_text="", excel_path=None, detail_by="Cảng dỡ"):
    data=df.copy()
    data["_key"]=data["Container"].map(normalize_container)
    missing=[]; excel_ports={}; scanned=cancelled=0
    if mode in ("Tàu từ tồn bãi", "Nhiều tàu"):
        exports=data[data["Hướng"].str.casefold().eq("export") & data["Lịch trình tàu"].ne("")]
        selected_vessels = [str(v).strip() for v in (selected_vessel if isinstance(selected_vessel,(list,tuple,set)) else [selected_vessel]) if str(v).strip()]
        if not selected_vessels: raise ValueError("Chưa chọn tàu.")
        target=exports[exports["Lịch trình tàu"].isin(selected_vessels)].copy()
        if target.empty: raise ValueError("Các tàu đã chọn không có container Export trong tồn bãi.")
        target["_port_display"]=target["Cảng Dỡ"].map(normalize_port_code).replace("","Không rõ")
        dimension="Kích cỡ" if detail_by=="Kích cỡ" else "Cảng Dỡ"
        target["_display"]=target["_port_display"]
        if mode=="Nhiều tàu":
            target["_color_key"]=target["Lịch trình tàu"].fillna("").replace("","Không rõ")
        elif detail_by=="Kích cỡ":
            target["_color_key"]=target["Kích cỡ"].fillna("").astype(str).str.strip().replace("","Không rõ size")
        else:
            target["_color_key"]=target["_port_display"].fillna("").replace("","Không rõ")
        label=f"Lịch trình tàu: {', '.join(selected_vessels)}"
        target_keys=set(target["_key"])
        external=False
    elif mode=="File Excel":
        if not excel_path: raise ValueError("Chưa chọn file Excel danh sách.")
        conts,excel_ports,scanned,cancelled=extract_containers_from_excel(excel_path)
        if not conts: raise ValueError("Không tìm thấy mã container hợp lệ trong file Excel.")
        target=data[data["_key"].isin(conts)].copy()
        found=set(target["_key"]); missing=sorted(conts-found)
        target["_port_display"]=target["_key"].map(excel_ports).fillna("Không rõ").replace("","Không rõ")
        dimension="Kích cỡ" if detail_by=="Kích cỡ" else "Cảng Dỡ"
        target["_display"]=target["_port_display"]
        label=f"Danh sách Excel ({len(conts):,} container)"
        target_keys=set(target["_key"]); external=True
    else:
        conts={normalize_container(x) for x in CONTAINER_RE.findall(pasted_text.upper())}
        conts.discard("")
        if not conts: raise ValueError("Chưa tìm thấy mã container trong danh sách đã dán.")
        target=data[data["_key"].isin(conts)].copy()
        found=set(target["_key"]); missing=sorted(conts-found)
        target["_port_display"]=target["Cảng Dỡ"].map(normalize_port_code).replace("","Không rõ")
        # Pasted container-list mode is always grouped and colored by container size.
        dimension="Kích cỡ"
        target["_display"]=target["Kích cỡ"].fillna("").astype(str).str.strip().replace("","Không rõ size")
        label=f"Danh sách dán ({len(conts):,} container)"
        target_keys=set(target["_key"]); external=False
    # Select the detail shown in the table/diagram. Pasted lists use size colors only.
    if mode not in ("Tàu từ tồn bãi", "Nhiều tàu"):
        if mode == "Dán danh sách":
            target["_color_key"]=target["Kích cỡ"].fillna("").astype(str).str.strip().replace("","Không rõ size")
        else:
            target["_color_key"]=target.get("_port_display", target["Cảng Dỡ"].map(normalize_port_code)).fillna("").replace("","Không rõ")
    if dimension == "Kích cỡ":
        target["_display"]=target["Kích cỡ"].fillna("").astype(str).str.strip().replace("","Không rõ size")
    elif detail_by == "Trọng lượng":
        # Read the actual "Trọng Lượng" field, not VGM.
        weight_col=next((c for c in data.columns if normalize_header(c)=="TRONGLUONG"),None)
        if weight_col:
            def display_weight_tonnes(value):
                text=str(value or "").strip().replace(",","")
                match=re.search(r"-?\d+(?:\.\d+)?",text)
                if not match:
                    return ""
                weight=float(match.group())
                # Source values are commonly already in tonnes (e.g. 30.2).
                # If supplied as kg (e.g. 25120), convert to tonnes first.
                tonnes=weight/1000 if abs(weight)>=1000 else weight
                return str(int(tonnes + 0.5)) if tonnes>=0 else str(int(tonnes - 0.5))
            target["_weight_display"]=target[weight_col].map(display_weight_tonnes)
        else:
            target["_weight_display"]=""
        target["_display"]=target["_weight_display"].replace("","Chưa có trọng lượng")
    else:
        target["_display"]=target["_color_key"]
    # The report remains grouped by discharge port when displaying weight.
    target["_summary_display"] = target["Lịch trình tàu"] if mode == "Nhiều tàu" else (target["_port_display"] if detail_by != "Kích cỡ" else target["Kích cỡ"].fillna("").astype(str).str.strip().replace("", "Không rõ size"))
    target["_diagram_color_only"] = mode == "Nhiều tàu"
    # Deduplicate target by container for summary, retain all physical records for cell mapping.
    valid=target.dropna(subset=["Block","Bay","Row","Tier"]).copy()
    invalid=target[target[["Block","Bay","Row","Tier"]].isna().any(axis=1)].copy()
    if not target.empty:
        target["_display"]=target["_display"].fillna("").replace("","Không rõ" if dimension=="Cảng Dỡ" else "Không rõ size")
    return {
        "mode":mode,"label":label,"dimension":dimension,"target":target,
        "valid":valid,"invalid":invalid,"target_keys":target_keys,
        "missing":missing,"excel_ports":excel_ports,"scanned":scanned,
        "cancelled":cancelled,"external":external,"detail_by":detail_by
    }

def build_summary(result):
    d=result["valid"].copy()
    dim=result["dimension"]
    if d.empty:
        summary=pd.DataFrame(columns=["Tổng"])
    else:
        if result["mode"] == "Nhiều tàu":
            summary=pd.pivot_table(d,index="_summary_display",columns="Block",values="Container",aggfunc="count",fill_value=0).astype(int)
            summary.index.name="Lịch trình tàu"
            summary=summary.reindex(sorted(summary.index),axis=0)
            summary=summary.reindex(sorted(summary.columns),axis=1)
            summary["Tổng"]=summary.sum(axis=1)
            total=summary.sum(axis=0).to_frame().T; total.index=["Tổng"]
            summary=pd.concat([summary,total])
        else:
            summary=pd.pivot_table(d,index="Block",columns="_summary_display",values="Container",aggfunc="count",fill_value=0).astype(int)
            summary=summary.reindex(sorted(summary.index),axis=0)
            summary["Tổng"]=summary.sum(axis=1)
            total=summary.sum(axis=0).to_frame().T; total.index=["Tổng"]
            summary=pd.concat([summary,total])
    missing=result["missing"]
    if missing:
        missing_values={}
        if dim=="Kích cỡ":
            for _ in missing: missing_values["Không rõ size"]=missing_values.get("Không rõ size",0)+1
        else:
            for c in missing:
                p=result["excel_ports"].get(c,"") or "Không rõ"
                missing_values[p]=missing_values.get(p,0)+1
        if not summary.empty or missing_values:
            cols=sorted(set(summary.columns)-{"Tổng"} | set(missing_values))
            if summary.empty: summary=pd.DataFrame(columns=cols)
            summary=summary.reindex(columns=cols,fill_value=0)
            summary.loc["Bãi ngoài"]=0
            for k,v in missing_values.items(): summary.loc["Bãi ngoài",k]=v
            summary["Tổng"]=summary.sum(axis=1)
            total=summary.drop(index="Tổng",errors="ignore").sum(axis=0).to_frame().T
            total.index=["Tổng"]
            summary=pd.concat([summary.drop(index="Tổng",errors="ignore"),total])
    return summary.fillna(0).astype(int)


class PortColorHeader(QHeaderView):
    """Paint port header cells with the exact colors used by the yard diagram."""
    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setDefaultAlignment(Qt.AlignCenter)

    def paintSection(self, painter, rect, logicalIndex):
        if not rect.isValid():
            return
        model=self.model()
        title=model.headerData(logicalIndex, self.orientation(), Qt.DisplayRole) if model else ""
        brush=model.headerData(logicalIndex, self.orientation(), Qt.BackgroundRole) if model else None
        painter.save()
        if isinstance(brush, QBrush):
            painter.fillRect(rect, brush)
            painter.setPen(QColor("#FFFFFF"))
        else:
            painter.fillRect(rect, QColor("#E8EEF5"))
            painter.setPen(QColor("#243447"))
        painter.drawRect(rect.adjusted(0,0,-1,-1))
        painter.drawText(rect.adjusted(3,0,-3,0), Qt.AlignCenter, str(title))
        painter.restore()


class DataFrameModel(QAbstractTableModel):
    def __init__(self, frame=None, colors=None, parent=None):
        super().__init__(parent); self.frame=frame if frame is not None else pd.DataFrame()
        self.colors=colors or {}
    def rowCount(self,parent=None): return len(self.frame.index)
    def columnCount(self,parent=None): return len(self.frame.columns)
    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid(): return None
        value=self.frame.iloc[index.row(),index.column()]
        if role==Qt.DisplayRole:
            if pd.isna(value): return ""
            if pd.api.types.is_number(value):
                return "" if float(value) == 0 else f"{value:,.0f}"
            return str(value)
        if role==Qt.TextAlignmentRole: return int(Qt.AlignCenter)
        first_value=str(self.frame.iloc[index.row(),0])
        if role==Qt.BackgroundRole and first_value == "Tổng":
            return QBrush(QColor("#DCEAF7"))
        # In multi-vessel mode, color the schedule-name cell with the same
        # color used for that vessel in the yard diagram.
        if role==Qt.BackgroundRole and index.column()==0 and first_value in self.colors:
            return QBrush(QColor(self.colors[first_value]))
        if role==Qt.ForegroundRole and first_value == "Tổng":
            return QBrush(QColor("#17324D"))
        if role==Qt.ForegroundRole and index.column()==0 and first_value in self.colors:
            return QBrush(QColor("#FFFFFF"))
        return None
    def headerData(self,section,orientation,role=Qt.DisplayRole):
        if orientation==Qt.Horizontal and role==Qt.BackgroundRole:
            name=str(self.frame.columns[section])
            if name not in ("Block", "Tổng") and name in self.colors:
                return QBrush(QColor(self.colors[name]))
        if orientation==Qt.Horizontal and role==Qt.ForegroundRole:
            name=str(self.frame.columns[section])
            if name not in ("Block", "Tổng") and name in self.colors:
                return QBrush(QColor("#FFFFFF"))
        if role!=Qt.DisplayRole: return None
        return str(self.frame.columns[section]) if orientation==Qt.Horizontal else str(self.frame.index[section])


class BayGraphicsItem(QGraphicsItem):
    """Cached Bay renderer. Visual layout and per-cell hover details remain unchanged."""
    def __init__(self, x, y, width, cell_w, cell_h, max_row, max_tier, bay_number, cells, zoom):
        super().__init__()
        self.x0=x; self.y0=y; self.width=width
        self.cell_w=cell_w; self.cell_h=cell_h
        self.max_row=max_row; self.max_tier=max_tier
        self.bay_number=bay_number; self.cells=cells; self.zoom=zoom
        self.setAcceptHoverEvents(True)
        self.setToolTip(f"Bay {bay_number:02d}")
        self._pixmap=self._build_pixmap()

    def boundingRect(self):
        return QRectF(self.x0, self.y0-17, self.width, self.max_tier*self.cell_h+40)

    def _build_pixmap(self):
        # Chừa thêm pixel để nét viền phải không bị cắt ở mép pixmap.
        pix=QPixmap(max(1,self.width+2), max(1,self.max_tier*self.cell_h+40))
        pix.fill(Qt.transparent)
        painter=QPainter(pix)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        painter.setPen(QPen(QColor("#30343B"),0.7))
        for tier in range(1,self.max_tier+1):
            for row in range(1,self.max_row+1):
                xx=(row-1)*self.cell_w
                yy=17+(self.max_tier-tier)*self.cell_h
                rec=self.cells.get((row,tier))
                rect=QRectF(xx,yy,self.cell_w,self.cell_h)
                painter.fillRect(rect,QColor(rec["color"] if rec else EMPTY))
                painter.drawRect(rect)
                if rec and rec.get("slash"):
                    painter.setPen(QPen(QColor("#30343B"), 0.8))
                    center = rect.center()
                    # Vẽ đúng hai đường chéo giao nhau, không chia thành bốn nét nhỏ.
                    painter.drawLine(rect.topLeft(), rect.bottomRight())
                    painter.drawLine(rect.topRight(), rect.bottomLeft())
                    painter.setPen(QPen(QColor("#30343B"),0.7))
                if rec and rec.get("label"):
                    label=str(rec["label"])
                    font_px=max(4,min(9,int(8*self.zoom)))
                    font=QFont("Arial",font_px,QFont.Bold)
                    while font_px>4 and QFontMetrics(font).horizontalAdvance(label)>self.cell_w-4:
                        font_px-=1
                        font=QFont("Arial",font_px,QFont.Bold)
                    fm=QFontMetrics(font)
                    txt=label if fm.horizontalAdvance(label)<=self.cell_w-4 else fm.elidedText(label,Qt.ElideRight,max(3,self.cell_w-4))
                    painter.setFont(font)
                    painter.setPen(QColor("#30343B") if rec.get("tooltip", "").startswith("40-foot footprint") else QColor("#FFFFFF"))
                    painter.drawText(rect.adjusted(1,1,-1,-1),Qt.AlignCenter,txt)
                    painter.setPen(QPen(QColor("#30343B"),0.7))
        # Kẻ lại đường biên phải liên tục của bay, tránh mất nét do clipping.
        painter.setPen(QPen(QColor("#30343B"), 0.8))
        painter.drawLine(QPointF(self.max_row*self.cell_w, 17),
                        QPointF(self.max_row*self.cell_w, 17+self.max_tier*self.cell_h))
        # Số bay đặt phía trên sơ đồ; luôn ghi cả bay 20' và bay ghép 40'.
        painter.setPen(QColor("#17324D"))
        painter.setFont(QFont("Arial",max(7,int(8*self.zoom)),QFont.Bold))
        painter.drawText(
            QRectF(0,1,self.width,14),Qt.AlignCenter,
            f"{self.bay_number:02d} ({self.bay_number + 1:02d})"
        )
        # Số row chuyển xuống dưới lưới để không chiếm khoảng phía trên bay.
        painter.setPen(QColor("#34495E"))
        painter.setFont(QFont("Arial",max(6,int(7*self.zoom))))
        row_label_y=17+self.max_tier*self.cell_h+2
        for row in range(1,self.max_row+1):
            xx=(row-1)*self.cell_w
            painter.drawText(
                QRectF(xx,row_label_y,self.cell_w,14),Qt.AlignCenter,f"{row:02d}"
            )
        painter.end()
        return pix

    def paint(self,painter,option,widget=None):
        painter.drawPixmap(self.x0,self.y0-17,self._pixmap)

    def hoverMoveEvent(self,event):
        row=int((event.pos().x()-self.x0)//self.cell_w)+1
        tier=self.max_tier-int((event.pos().y()-self.y0)//self.cell_h)
        cell=self.cells.get((row,tier))
        self.setToolTip(cell.get("tooltip","") if cell else
                        f"Bay {self.bay_number:02d} · Row {row:02d} · Tier {tier}")
        super().hoverMoveEvent(event)


class YardDiagram(QGraphicsView):
    """Responsive yard diagram: wraps bays to available width and keeps block label once."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setBackgroundBrush(QBrush(QColor("#FFFFFF")))
        self.setDragMode(QGraphicsView.NoDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(300)
        self._all_yard = None
        self._result = None
        self._colors = {}
        self._zoom = 1.0
        self._drawing = False
        self._last_view_width = -1
        self.show_all_yard = False

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self._zoom *= 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self._zoom = max(0.55, min(2.0, self._zoom))
            self._render()
            event.accept()
            return
        super().wheelEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width=self.viewport().width()
        if self._result is not None and not self._drawing and abs(width-self._last_view_width)>24:
            self._render()

    def draw(self, all_yard, result, colors):
        self._all_yard = all_yard
        self._result = result
        self._colors = colors or {}
        # Cache normalized yard geometry once; vessel/scope changes reuse it.
        self._all_valid = all_yard.dropna(subset=["Block", "Bay", "Row", "Tier"]).copy()
        self._all_valid["Block"] = self._all_valid["Block"].astype(str)
        for c in ("Bay", "Row", "Tier"):
            self._all_valid[c] = self._all_valid[c].astype(int)
        self._render()

    def _render(self):
        if self._drawing:
            return
        self._drawing = True
        try:
            self.scene.clear()
            result = self._result
            if result is None:
                return
            target = result["target"]
            if target.empty and not self.show_all_yard:
                self.scene.addText("Không có container khớp tồn bãi.")
                self.scene.setSceneRect(0, 0, max(500, self.viewport().width()), 80)
                return

            keyset = result.get("target_keys", set())
            all_data = self._all_valid
            target_data = result["valid"]
            if not target_data.empty:
                target_data = target_data.copy()
                target_data["Block"] = target_data["Block"].astype(str)
                for c in ("Bay", "Row", "Tier"):
                    target_data[c] = target_data[c].astype(int)

            blocks = sorted((all_data if self.show_all_yard else target_data)["Block"].dropna().astype(str).unique())
            if not blocks:
                self.scene.addText("Không có vị trí Block/Bay hợp lệ để vẽ.")
                return

            # Zoom changes cell dimensions; available width remains the viewport width,
            # so zooming out naturally allows more Bays on each line.
            cell_w = max(18, int(27 * self._zoom))
            cell_h = max(14, int(19 * self._zoom))
            bay_gap = max(8, int(13 * self._zoom))
            block_gap = max(38, int(42 * self._zoom))
            bay_label_h = max(18, int(21 * self._zoom))
            block_label_w = max(42, int(52 * self._zoom))
            available = max(400, self.viewport().width() - 12)
            self._last_view_width = self.viewport().width()
            max_grid_width = max(cell_w, available - block_label_w - 14)
            y = 12

            all_by_block = {k: v for k, v in all_data.groupby("Block", sort=False)}
            target_by_block = {k: v for k, v in target_data.groupby("Block", sort=False)}
            for bi, block in enumerate(blocks):
                b_all = all_by_block.get(block, all_data.iloc[0:0])
                b_target = target_by_block.get(block, target_data.iloc[0:0])
                if self.show_all_yard:
                    # Show every physical bay pair from 01(02) through the
                    # highest bay number present in this block, including empty bays.
                    max_bay = int(b_all["Bay"].max()) if not b_all.empty else 0
                    bays = list(range(1, max_bay + 1, 2))
                else:
                    # Hiển thị bay theo cặp vật lý (01(02), 03(04), ...).
                    bays = sorted({
                        ((int(value) - 1) // 2) * 2 + 1
                        for value in b_target["Bay"].dropna().tolist()
                    })
                    # Với các cặp bay đang được hiển thị do có cont mục tiêu,
                    # mở rộng sang cặp kế nếu có bất kỳ cont 40' nào trong cặp.
                    # Nhờ vậy cont màu xám cùng bay cũng có footprint 40'.
                    if not b_all.empty:
                        target_pairs = set(bays)
                        for _, rr in b_all.iterrows():
                            if not re.search(r"40", str(rr.get("Kích cỡ", ""))):
                                continue
                            source_bay = int(rr["Bay"])
                            source_pair = ((source_bay - 1) // 2) * 2 + 1
                            if source_pair in target_pairs:
                                footprint_bay = ((source_bay + 1) // 2) * 2 + 1
                                bays.append(footprint_bay)
                    bays = sorted(set(bays))
                if not bays:
                    continue
                max_row = max(1, int(b_all["Row"].max())) if not b_all.empty else max(1, int(b_target["Row"].max()))
                max_tier = max(1, int(b_all["Tier"].max())) if not b_all.empty else max(1, int(b_target["Tier"].max()))
                bay_width = max_row * cell_w
                row_height = max_tier * cell_h + bay_label_h
                x = block_label_w
                row_y = y
                block_label_drawn = False

                all_by_bay = {k: v for k, v in b_all.groupby("Bay", sort=False)}
                target_by_bay = {k: v for k, v in b_target.groupby("Bay", sort=False)}
                for bay in bays:
                    if x > block_label_w and x + bay_width > block_label_w + max_grid_width:
                        row_y += row_height + 8
                        x = block_label_w
                    if not block_label_drawn:
                        label = self.scene.addText(block, QFont("Arial", max(8, int(9*self._zoom)), QFont.Bold))
                        label.setDefaultTextColor(QColor("#17324D"))
                        label.setPos(5, row_y + max_tier * cell_h / 2 - 8)
                        block_label_drawn = True

                    if self.show_all_yard:
                        bay_data = b_all[b_all["Bay"].isin([bay, bay + 1])]
                        bay_target = b_target[b_target["Bay"].isin([bay, bay + 1])]
                    else:
                        # Nạp dữ liệu của cả hai bay vật lý trong cặp đang vẽ,
                        # nhưng footprint chỉ được tạo riêng cho container mục tiêu.
                        bay_data = b_all[b_all["Bay"].isin([bay, bay + 1])]
                        bay_target = b_target[b_target["Bay"].isin([bay, bay + 1])]
                    # Map target records by physical cell. The yard source rows do not
                    # carry the external display dimension (_display), so retrieve it
                    # from the prepared target dataset before painting the cell.
                    target_by_cell = {}
                    for target_rec in bay_target.to_dict("records"):
                        trow=int(target_rec["Row"]); ttier=int(target_rec["Tier"])
                        tkey=normalize_container(target_rec.get("Container",""))
                        target_by_cell[(trow,ttier,tkey)] = target_rec

                    cellmap = {}
                    for rec in bay_data.to_dict("records"):
                        row=int(rec["Row"]); tier=int(rec["Tier"])
                        coord=(row,tier)
                        ckey=normalize_container(rec.get("Container",""))
                        is_target=ckey in keyset
                        target_rec=target_by_cell.get((row,tier,ckey)) if is_target else None
                        if coord not in cellmap or is_target:
                            cellmap[coord]=(rec,is_target,target_rec)

                    # A 40-foot container in pair N(N+1) occupies the next
                    # displayed pair N+2(N+3); mark matching Row/Tier cells.
                    footprint_coords = set()
                    for source_rec in b_all.to_dict("records"):
                        try:
                            source_bay = int(source_rec["Bay"])
                            source_row = int(source_rec["Row"])
                            source_tier = int(source_rec["Tier"])
                        except (TypeError, ValueError, KeyError):
                            continue
                        if not re.search(r"40", str(source_rec.get("Kích cỡ", ""))):
                            continue
                        # Trong chế độ lọc, vẽ footprint cho mọi cont 40'
                        # thuộc cặp bay đang hiển thị (kể cả cont nền màu xám).
                        # Không mở rộng footprint ra các block/bay không liên quan.
                        # Quy về bay hiển thị lẻ (01(02), 03(04), ...)
                        # để footprint không lệch một bay khi nguồn là bay chẵn.
                        footprint_bay = ((source_bay + 2 - 1) // 2) * 2 + 1
                        if bay == footprint_bay:
                            coord = (source_row, source_tier)
                            footprint_coords.add(coord)
                            if coord not in cellmap:
                                cellmap[coord] = ({"Container": "40' footprint", "Bay": bay,
                                                   "Row": source_row, "Tier": source_tier,
                                                   "Kích cỡ": "40'", "Lịch trình tàu": "",
                                                   "Hướng": "", "Cảng Dỡ": "",
                                                   "Vị trí trên bãi": ""}, False, None)
                    painted_cells={}
                    for (row,tier),(rec,is_target,target_rec) in cellmap.items():
                        fill=GRAY; cell_label=""
                        if rec.get("Container") == "40' footprint":
                            fill="#FFFFFF"
                            cell_label=""
                        if is_target:
                            display_rec=target_rec or rec
                            cell_label="" if result.get("mode")=="Nhiều tàu" else str(display_rec.get("_display","") or "")
                            container_key=normalize_container(display_rec.get("Container",""))
                            fill=self._colors.get(container_key,"#64748B")
                        tooltip=(
                            f"Container: {rec.get('Container','')}\\nTàu: {rec.get('Lịch trình tàu','')}\\n"
                            f"Hướng: {rec.get('Hướng','')}\\nCảng dỡ: {display_rec.get('Cảng Dỡ', rec.get('Cảng Dỡ','')) if is_target else rec.get('Cảng Dỡ','')}\\n"
                            f"Vị trí: {rec.get('Vị trí trên bãi','')}\\nKích cỡ: {rec.get('Kích cỡ','')}\\n"
                            f"Trọng lượng: {display_rec.get('_weight_display','')}" if is_target and result.get("detail_by")=="Trọng lượng" else
                            f"Container: {rec.get('Container','')}\\nTàu: {rec.get('Lịch trình tàu','')}\\nHướng: {rec.get('Hướng','')}\\n"
                            f"Cảng dỡ: {rec.get('Cảng Dỡ','')}\\nVị trí: {rec.get('Vị trí trên bãi','')}\\nKích cỡ: {rec.get('Kích cỡ','')}"
                        )
                        painted_cells[(row,tier)]={"color":fill,"label":cell_label,"tooltip":("40-foot footprint" if rec.get("Container") == "40' footprint" else tooltip),"slash":(row,tier) in footprint_coords}

                    item = BayGraphicsItem(
                        x,row_y,bay_width,cell_w,cell_h,max_row,max_tier,bay,painted_cells,self._zoom
                    )
                    # Rebuild cached drawing; bay pair labels are always visible
                    # in both filtered and full-yard display modes.
                    item._pixmap = item._build_pixmap()
                    self.scene.addItem(item)
                    x += bay_width + bay_gap

                y = row_y + row_height + block_gap
                if bi < len(blocks) - 1:
                    self.scene.addLine(4, y - 25, available, y - 25,
                                       QPen(QColor("#8793A1"), 1, Qt.DashLine))

            self.scene.setSceneRect(0, 0, available, y + 4)
            self.setMinimumHeight(min(320, int(y + 18)))
            self.setMaximumHeight(16777215)
            self.setFixedHeight(int(y + 18))
        finally:
            self._drawing = False

class ExportCheckPage(QWidget):
    """Standalone export-check page. No horizontal submenu."""
    def __init__(self, yard_path:Path, parent=None):
        super().__init__(parent)
        self.yard_path=Path(yard_path); self.yard_df=pd.DataFrame(); self.result=None
        self._build_ui()
        self.reload_yard()
    def _build_ui(self):
        self.setStyleSheet("QWidget{background:#F4F7FB;color:#243447;} QGroupBox{background:#FFFFFF;border:1px solid #D7DEE8;border-radius:6px;margin-top:8px;padding:8px;} QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 4px;color:#17324D;font-weight:700;} QLabel{color:#243447;} QLineEdit,QComboBox,QPlainTextEdit{background:#FFFFFF;color:#243447;border:1px solid #C8D2DF;padding:5px;} QPushButton{background:#E8EEF5;color:#17324D;border:1px solid #C8D2DF;border-radius:4px;padding:7px 12px;} QPushButton:hover{background:#DCE7F2;} QScrollArea{background:#F4F7FB;}")
        page_layout=QVBoxLayout(self)
        page_layout.setContentsMargins(0,0,0,0)
        page_layout.setSpacing(8)

        # Compact fixed control strip: source, vessel/file selector, refresh,
        # check action and live status all share one horizontal line.
        sourcebox=QGroupBox("Nguồn danh sách container")
        source_layout=QVBoxLayout(sourcebox)
        source_layout.setContentsMargins(10,8,10,8)
        source_layout.setSpacing(6)

        # Hàng 1: chọn nguồn và tiêu chí phân loại.
        source_row=QHBoxLayout()
        source_row.setSpacing(10)
        self.rb_vessel=QRadioButton("Chọn tàu từ tồn bãi")
        self.rb_excel=QRadioButton("Chọn file Excel")
        self.rb_paste=QRadioButton("Dán danh sách")
        self.rb_multi=QRadioButton("Chọn nhiều tàu")
        self.rb_vessel.setChecked(True)
        self.group=QButtonGroup(self)
        for b in (self.rb_vessel,self.rb_excel,self.rb_paste,self.rb_multi):
            self.group.addButton(b)
            source_row.addWidget(b)
        source_row.addStretch(1)
        self.detail_label=QLabel("Hiển thị chi tiết theo:")
        self.detail_by=QComboBox()
        self.detail_by.addItems(["Cảng dỡ","Trọng lượng","Kích cỡ"])
        source_row.addWidget(self.detail_label)
        source_row.addWidget(self.detail_by)
        source_layout.addLayout(source_row)

        # Hàng 2: vùng chọn tàu/file và các thao tác chính.
        selection_row=QHBoxLayout()
        selection_row.setSpacing(8)
        self.vessel_label=QLabel("Tàu:")
        self.single_vessel=QComboBox()
        self.single_vessel.setMinimumWidth(220)
        self.single_vessel.setMaximumWidth(340)
        self.vessel=QListWidget()
        self.vessel.setMinimumWidth(260)
        self.vessel.setMaximumWidth(340)
        self.vessel.setMaximumHeight(82)
        self.file_edit=QLineEdit()
        self.file_edit.setPlaceholderText("Chưa chọn file Excel...")
        self.file_btn=QPushButton("Chọn Excel")
        selection_row.addWidget(self.vessel_label)
        selection_row.addWidget(self.single_vessel,0)
        selection_row.addWidget(self.vessel,0)
        selection_row.addWidget(self.file_edit,1)
        selection_row.addWidget(self.file_btn,0)
        selection_row.addStretch(1)
        self.reload_btn=QPushButton("Làm mới tồn bãi")
        self.run_btn=QPushButton("KIỂM TRA")
        self.run_btn.setStyleSheet("background:#1769AA;color:white;font-weight:700;padding:7px 16px;border-radius:4px;")
        selection_row.addWidget(self.reload_btn)
        selection_row.addWidget(self.run_btn)
        source_layout.addLayout(selection_row)

        # Hàng 3: trạng thái riêng, không chen lấn với các nút.
        self.status=QLabel("Chưa kiểm tra")
        self.status.setStyleSheet("color:#40566F;font-weight:600;background:#F3F7FB;padding:5px 8px;border-radius:3px;")
        self.status.setMinimumWidth(0)
        self.status.setWordWrap(True)
        source_layout.addWidget(self.status)

        self.paste=QPlainTextEdit()
        self.paste.setPlaceholderText("Dán mã container, mỗi dòng một mã hoặc phân cách bằng dấu phẩy/khoảng trắng...")
        self.paste.setMaximumHeight(62)
        source_layout.addWidget(self.paste)
        page_layout.addWidget(sourcebox)

        # Only the report and yard diagram are inside the vertical scroll area.
        self.outer_scroll=QScrollArea()
        self.outer_scroll.setWidgetResizable(True)
        self.outer_scroll.setFrameShape(QFrame.NoFrame)
        self.outer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.outer_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        page_layout.addWidget(self.outer_scroll,1)

        content=QWidget()
        self.outer_scroll.setWidget(content)
        root=QVBoxLayout(content)
        root.setContentsMargins(6,8,6,16)
        root.setSpacing(10)

        self.summary_title=QLabel("BẢNG TỔNG HỢP THEO BLOCK / CẢNG DỠ")
        self.summary_title.setStyleSheet("font-size:15px;font-weight:700;color:#183451;")
        root.addWidget(self.summary_title)
        self.summary=QTableView()
        self.summary.setAlternatingRowColors(False)
        self.summary.setHorizontalHeader(PortColorHeader(Qt.Horizontal,self.summary))
        self.summary.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.summary.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.summary.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.summary.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.summary.horizontalHeader().setMinimumSectionSize(52)
        self.summary.horizontalHeader().setMaximumSectionSize(420)
        self.summary.setStyleSheet("QTableView{background:#FFFFFF;color:#243447;gridline-color:#D7DEE8;border:1px solid #C9D5E3;border-radius:7px;selection-background-color:#E8F1FA;selection-color:#17324D;} QTableView::item{padding:4px;} QHeaderView::section{background:transparent;color:#243447;font-weight:700;padding:6px;border:1px solid #D7DEE8;border-radius:3px;}")
        self.summary.verticalHeader().setVisible(False)
        self.summary.verticalHeader().setDefaultSectionSize(25)
        root.addWidget(self.summary)

        self.diagram_title=QLabel("SƠ ĐỒ BÃI – CÁC BAY CÓ CONTAINER THUỘC DANH SÁCH")
        self.diagram_title.setStyleSheet("font-size:15px;font-weight:700;color:#183451;")
        root.addWidget(self.diagram_title)
        diagram_controls=QHBoxLayout()
        diagram_controls.addWidget(QLabel("Hiển thị sơ đồ:"))
        self.diagram_scope=QComboBox()
        self.diagram_scope.addItems(["Chỉ block/bay có cont cần kiểm tra","Hiện toàn bãi"])
        diagram_controls.addWidget(self.diagram_scope)
        diagram_controls.addStretch(1)
        root.addLayout(diagram_controls)
        self.diagram=YardDiagram()
        root.addWidget(self.diagram)
        self.legend=QLabel("Trắng: vị trí trống    Xám: container khác    Màu: container thuộc danh sách    |    Giữ Ctrl + lăn chuột để phóng to/thu nhỏ sơ đồ")
        self.legend.setStyleSheet("color:#596579;")
        root.addWidget(self.legend)
        root.addStretch(1)
        self.rb_vessel.toggled.connect(self._source_changed); self.rb_excel.toggled.connect(self._source_changed); self.rb_paste.toggled.connect(self._source_changed); self.rb_multi.toggled.connect(self._source_changed)
        self.file_btn.clicked.connect(self.choose_excel); self.run_btn.clicked.connect(self.run_check); self.reload_btn.clicked.connect(self.reload_yard)
        self.diagram_scope.currentTextChanged.connect(self._diagram_scope_changed)
        self.vessel.itemChanged.connect(self._auto_check_vessel)
        self.single_vessel.currentTextChanged.connect(self._auto_check_vessel)
        self.detail_by.currentTextChanged.connect(self._auto_check_vessel)
        self._source_changed()
    def _diagram_scope_changed(self, text):
        self.diagram.show_all_yard = (text == "Hiện toàn bãi")
        self.diagram._render()

    def _source_changed(self):
        single_mode=self.rb_vessel.isChecked()
        multi_mode=self.rb_multi.isChecked()
        self.vessel_label.setVisible(single_mode or multi_mode)
        self.single_vessel.setVisible(single_mode)
        self.vessel.setVisible(multi_mode)
        self.vessel_label.setText("Tàu:" if single_mode else "Tàu (tích chọn nhiều):")
        list_mode=self.rb_paste.isChecked()
        self.detail_label.setVisible(not list_mode)
        self.detail_by.setVisible(not list_mode)
        if list_mode and self.detail_by.currentText() != "Kích cỡ":
            self.detail_by.setCurrentText("Kích cỡ")
        self.file_edit.setVisible(self.rb_excel.isChecked())
        self.file_btn.setVisible(self.rb_excel.isChecked())
        self.paste.setVisible(self.rb_paste.isChecked())
        self.run_btn.setVisible(self.rb_paste.isChecked())
        if single_mode and self.single_vessel.currentText():
            self.run_check()
        elif multi_mode and any(self.vessel.item(i).checkState()==Qt.Checked for i in range(self.vessel.count())):
            self.run_check()
        self.summary_title.setText("BẢNG TỔNG HỢP THEO BLOCK / KÍCH CỠ" if self.rb_paste.isChecked() else "BẢNG TỔNG HỢP THEO BLOCK / CẢNG DỠ")
    def _auto_check_vessel(self, changed_item=None):
        if self.rb_vessel.isChecked() and self.single_vessel.currentText():
            self.run_check()
        elif self.rb_multi.isChecked() and any(self.vessel.item(i).checkState()==Qt.Checked for i in range(self.vessel.count())):
            self.run_check()
    def choose_excel(self):
        path,_=QFileDialog.getOpenFileName(self,"Chọn file Excel container","","Excel (*.xlsx *.xls)")
        if path:
            self.file_edit.setText(path)
            self.run_check()
    def set_yard_dataframe(self, dataframe):
        # Không ghi DataFrame đè lên yard_path (đường dẫn Path).
        # Việc này từng làm phép so sánh Path/DataFrame phát sinh lỗi khi quay lại menu.
        try:
            self.yard_df=load_yard(dataframe)
            self._populate_vessel_controls()
        except Exception as exc:
            self.status.setText(f"Lỗi cập nhật dữ liệu tồn bãi: {exc}")

    def _populate_vessel_controls(self):
        exports=self.yard_df[
            self.yard_df["Hướng"].str.casefold().eq("export")
            & self.yard_df["Lịch trình tàu"].ne("")
        ]
        vessels=sorted(exports["Lịch trình tàu"].dropna().unique().tolist())
        self.single_vessel.blockSignals(True)
        self.single_vessel.clear()
        self.single_vessel.addItems(vessels)
        self.single_vessel.blockSignals(False)
        self.vessel.clear()
        for vessel_name in vessels:
            item=QListWidgetItem(vessel_name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self.vessel.addItem(item)
        self.status.setText(f"Đã tải {len(self.yard_df):,} dòng tồn bãi · {len(vessels):,} tàu Export")

    def reload_yard(self):
        try:
            self.yard_df=load_yard(self.yard_path)
            self._populate_vessel_controls()
        except Exception as e:
            QMessageBox.critical(self,"Không tải được tồn bãi",str(e)); self.status.setText("Lỗi dữ liệu nguồn")
    def run_check(self):
        try:
            if self.yard_df.empty: self.reload_yard()
            if self.rb_vessel.isChecked() or self.rb_multi.isChecked():
                mode="Tàu từ tồn bãi" if self.rb_vessel.isChecked() else "Nhiều tàu"
                if self.rb_vessel.isChecked():
                    selected_vessels=[self.single_vessel.currentText()] if self.single_vessel.currentText() else []
                else:
                    selected_vessels=[self.vessel.item(i).text() for i in range(self.vessel.count()) if self.vessel.item(i).checkState()==Qt.Checked]
                result=prepare_result(self.yard_df,mode,selected_vessels,detail_by=self.detail_by.currentText())
            elif self.rb_excel.isChecked():
                mode="File Excel"; result=prepare_result(self.yard_df,mode,excel_path=self.file_edit.text().strip(),detail_by=self.detail_by.currentText())
            else:
                mode="Dán danh sách"; result=prepare_result(self.yard_df,mode,pasted_text=self.paste.toPlainText(),detail_by="Kích cỡ")
            summary=build_summary(result)
            self.result=result
            colors=build_container_colors(result["valid"]["Container"].tolist())
            self.summary_title.setText(f"BẢNG TỔNG HỢP THEO BLOCK / {result['dimension'].upper()}")
            self.diagram_title.setText("SƠ ĐỒ BÃI – MÀU THEO LỊCH TRÌNH TÀU" if result["mode"]=="Nhiều tàu" else ("SƠ ĐỒ BÃI – CHỈ TÔ MÀU THEO KÍCH CỠ" if result["mode"]=="Dán danh sách" else f"SƠ ĐỒ BÃI – CHI TIẾT THEO {result['detail_by'].upper()} (MÀU THEO CẢNG DỠ)"))
            row_label="Lịch trình tàu" if result["mode"]=="Nhiều tàu" else "Block"
            self.summary.setModel(DataFrameModel(summary.reset_index(names=row_label),colors,self))
            self.summary.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
            self.summary.resizeColumnsToContents()
            if self.summary.model() and self.summary.model().columnCount() > 0:
                if result["mode"]=="Nhiều tàu":
                    longest=max((len(str(v)) for v in summary.index),default=0)
                    self.summary.setColumnWidth(0, min(420,max(260,longest*8+28)))
                else:
                    self.summary.setColumnWidth(0, max(190, self.summary.columnWidth(0)))
            self.summary.setFixedHeight(self.summary.horizontalHeader().height() + 25 * max(1, len(summary)) + 4)
            target=result["target"]
            blocks=target["Block"].dropna().nunique()
            bays=target.dropna(subset=["Block","Bay"])[["Block","Bay"]].drop_duplicates().shape[0]
            total_input=len(target)+len(result["missing"])
            self.diagram.draw(self.yard_df,result,colors)
            self.status.setText(
                f"{result['label']} · Mục tiêu: {total_input:,} · Khớp: {len(target):,} · "
                f"Block: {blocks:,} · Bay: {bays:,} · Bãi ngoài: {len(result['missing']):,} · "
                f"Vị trí lỗi: {len(result['invalid']):,}"
            )
            self.legend.setText("Trắng: vị trí trống    Xám: container khác    Màu theo lịch trình tàu    |    Ctrl + lăn chuột: zoom sơ đồ" if result["mode"]=="Nhiều tàu" else ("Trắng: vị trí trống    Xám: container khác    Màu theo kích cỡ container trong danh sách    |    Ctrl + lăn chuột: zoom sơ đồ" if result["mode"]=="Dán danh sách" else "Trắng: vị trí trống    Xám: container khác    Màu theo cảng dỡ/kích cỡ    |    Ctrl + lăn chuột: zoom sơ đồ"))
        except Exception as e:
            QMessageBox.warning(self,"Không thể kiểm tra",str(e))

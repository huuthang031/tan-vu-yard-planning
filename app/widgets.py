"""Reusable table delegates and Qt widgets shared by application pages."""
import pandas as pd
from PySide6.QtCore import Qt, QAbstractTableModel
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QStyledItemDelegate, QFrame, QVBoxLayout, QLabel,
                               QTableView, QHeaderView)

class DryCarrierCellDelegate(QStyledItemDelegate):
 """Vẽ bảng vỏ khô cùng hệ màu với bảng AV/DL."""
 def __init__(self, table, parent=None):
  super().__init__(parent or table); self.table=table
  self.title=QColor('#C9DEEF')
  self.header=QColor('#DCEAF5')
  self.total=QColor('#DCE9D5')
  self.zebra=QColor('#F2F7FB')
  self.white=QColor('#FFFFFF')
  self.grid=QColor('#C7D7E4')
 def paint(self,painter,option,index):
  painter.save()
  row=index.row(); last=self.table.rowCount()-1
  if row==0: bg=self.title
  elif row in (1,2): bg=self.header
  elif row==last: bg=self.total
  else: bg=self.white if (row-3)%2==0 else self.zebra
  painter.fillRect(option.rect,bg)
  item=self.table.item(row,index.column())
  if item is not None:
   painter.setFont(item.font())
   painter.setPen(QColor('#18324F'))
   rect=option.rect.adjusted(2,1,-2,-1)
   align=item.textAlignment() or (Qt.AlignCenter|Qt.AlignVCenter)
   painter.drawText(rect,align,item.text())
  painter.setPen(QPen(self.grid,0.6))
  painter.drawLine(option.rect.left(),option.rect.bottom(),option.rect.right(),option.rect.bottom())
  painter.drawLine(option.rect.right(),option.rect.top(),option.rect.right(),option.rect.bottom())
  # Stronger vertical separators distinguish Tan Vu, each satellite yard, and TOTAL.
  # Layout: STT + Carrier, then one 5-column block per yard, then 5-column grand total.
  col=index.column()
  ncols=self.table.columnCount()
  yard_count=max(0,(ncols-7)//5)
  boundaries={2}
  for k in range(yard_count):
   boundaries.add(2+(k+1)*5)
  boundaries.add(2+yard_count*5)
  pen=QPen(QColor('#7898B4'),1.5)
  if col in boundaries:
   painter.setPen(pen)
   painter.drawLine(option.rect.left(),option.rect.top(),option.rect.left(),option.rect.bottom())
  if col+1 in boundaries or col==ncols-1:
   painter.setPen(pen)
   painter.drawLine(option.rect.right(),option.rect.top(),option.rect.right(),option.rect.bottom())
  painter.restore()

class AVTableDelegate(QStyledItemDelegate):
 """Vẽ nền tiêu đề/tổng và bỏ đường viền tại các khe ngăn giữa bốn bảng."""
 def __init__(self, table, gap_columns, parent=None):
  super().__init__(parent or table)
  self.table=table
  self.gaps=set(gap_columns)
  self.title=QColor('#C9DEEF')
  self.header=QColor('#DCEAF5')
  self.total=QColor('#DCE9D5')
  self.zebra=QColor('#F2F7FB')
  self.white=QColor('#FFFFFF')
  self.grid=QColor('#C7D7E4')
 def paint(self,painter,option,index):
  r=index.row(); c=index.column(); last=self.table.rowCount()-1
  if c in self.gaps:
   painter.fillRect(option.rect,self.white)
   return
  if r==0: bg=self.title
  elif r<=3: bg=self.header
  elif r==last: bg=self.total
  else: bg=self.white if (r-4)%2==0 else self.zebra
  painter.save(); painter.fillRect(option.rect,bg)
  item=self.table.item(r,c)
  if item is not None:
   painter.setFont(item.font())
   painter.setPen(item.foreground().color() if item.foreground().style()!=Qt.NoBrush else QColor('#18324F'))
   align=item.textAlignment() or (Qt.AlignCenter|Qt.AlignVCenter)
   painter.drawText(option.rect.adjusted(3,1,-3,-1),align,item.text())
  painter.setPen(QPen(self.grid,0.6))
  # Thin horizontal rules; vertical rules stop at panel boundaries.
  painter.drawLine(option.rect.left(),option.rect.bottom(),option.rect.right(),option.rect.bottom())
  next_is_gap=(c+1 in self.gaps)
  if not next_is_gap:
   painter.drawLine(option.rect.right(),option.rect.top(),option.rect.right(),option.rect.bottom())
  painter.restore()

class Model(QAbstractTableModel):
 def __init__(self,d):super().__init__();self.d=d
 def rowCount(self,p=None):return len(self.d)
 def columnCount(self,p=None):return len(self.d.columns)
 def data(self,i,r=Qt.DisplayRole):
  if i.isValid() and r==Qt.DisplayRole:
   v=self.d.iloc[i.row(),i.column()];return '' if pd.isna(v) else str(v)
 def headerData(self,s,o,r=Qt.DisplayRole):
  if r==Qt.DisplayRole:return str(self.d.columns[s]) if o==Qt.Horizontal else str(s+1)
class Metric(QFrame):
 def __init__(self,t,v='—'):
  super().__init__();self.setObjectName('metric');l=QVBoxLayout(self);a=QLabel(t);a.setObjectName('metricTitle');self.val=QLabel(v);self.val.setObjectName('metricValue');l.addWidget(a);l.addWidget(self.val)
 def set(self,v):self.val.setText(str(v))
def table():
 t=QTableView();t.setAlternatingRowColors(True);t.setSortingEnabled(True);t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive);t.horizontalHeader().setStretchLastSection(True);t.verticalHeader().setDefaultSectionSize(29);return t

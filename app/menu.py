"""Navigation labels and left sidebar construction."""
from PySide6.QtWidgets import QFrame, QVBoxLayout, QPushButton, QLabel

MENUS=[('Tổng quan','⌂'),('Thống kê tồn bãi','▥'),('Kiểm tra hàng xuất','⌕'),('Cấu hình','⚙')]
SUB={0:['Dashboard'],1:['Tổng quan','Theo hãng tàu','Theo kích cỡ','Theo trạng thái','Chi tiết tồn bãi','Vỏ khô theo hãng','Thống kê AV/DL'],2:['Tra cứu container','Kiểm tra POD'],3:['Dữ liệu nguồn','Danh sách bãi','Vị trí loại trừ']}

def build_sidebar(win):
 side=QFrame();side.setObjectName('side');side.setFixedWidth(245)
 sv=QVBoxLayout(side);sv.setContentsMargins(16,22,16,16);win.nav=[]
 for i,(name,icon) in enumerate(MENUS):
  btn=QPushButton(f'{icon}   {name}');btn.setObjectName('nav');btn.setCheckable(True)
  btn.clicked.connect(lambda checked=False,j=i:win.go(j));sv.addWidget(btn);win.nav.append(btn)
 sv.addStretch();version=QLabel('Phiên bản Desktop 0.2.0');version.setObjectName('version');sv.addWidget(version)
 return side

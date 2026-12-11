
import sys,re,json,random,os
from pathlib import Path
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
import pandas as pd
from PySide6.QtCore import Qt,QAbstractTableModel,QThread,Signal,QUrl,QTimer
from PySide6.QtGui import QFont,QPixmap,QColor,QPainter,QPen,QDesktopServices
from PySide6.QtWidgets import *
# Ensure sibling modules are discoverable both in source runs and frozen builds.
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
from export_check import ExportCheckPage
from settings import cfgload, savejson, todayvn, teu
from widgets import DryCarrierCellDelegate, AVTableDelegate, Model, Metric, table
from menu import MENUS, SUB, build_sidebar
from source import SourceMixin
from yard_statistics import YardStatisticsMixin
from supabase_inventory import get_yard_inventory, inventory_to_dataframe
DEFAULT_SOURCE=r'\\172.16.11.72\maychu\tonbai.xlsx'
DATA=Path(DEFAULT_SOURCE)
from paths import ROOT, RESOURCE_ROOT, CONFIG, WEEKLY, BANNER, EMAIL_CONFIG, EMAIL_HISTORY
CRE=re.compile(r'(?<![A-Z0-9])[A-Z]{4}\s*-?\s*\d{7}(?![A-Z0-9])',re.I)

class Win(SourceMixin, YardStatisticsMixin, QMainWindow):
 def __init__(self):
  super().__init__();self.setWindowTitle('Tan Vu Yard Planning Desktop');self.resize(1580,930);self.df=pd.DataFrame();self.config_path=CONFIG;self.cfg=cfgload(CONFIG);global DATA;DATA=Path(self.cfg.get('source_file') or DEFAULT_SOURCE);self.idx=0;self.sub=''
  c=QWidget();self.setCentralWidget(c);o=QVBoxLayout(c);o.setContentsMargins(0,0,0,0);o.setSpacing(0)
  h=QFrame();h.setFixedHeight(82);h.setObjectName('header');hl=QHBoxLayout(h);hl.setContentsMargins(0,0,0,0)
  banner_pixmap=QPixmap(str(BANNER)) if BANNER.exists() else QPixmap()
  if not banner_pixmap.isNull():
   x=QLabel();x.setObjectName('headerBanner')
   x.setPixmap(banner_pixmap.scaled(1900,82,Qt.IgnoreAspectRatio,Qt.SmoothTransformation))
   x.setFixedHeight(82);x.setMinimumWidth(0);x.setAlignment(Qt.AlignLeft|Qt.AlignVCenter)
   hl.addWidget(x,1)
  else:
   x=QLabel('⚓ TAN VU YARD PLANNING  |  CẢNG TÂN VŨ');x.setObjectName('brand');hl.addWidget(x,1)
  o.addWidget(h);b=QHBoxLayout();b.setContentsMargins(0,0,0,0);b.setSpacing(0);o.addLayout(b,1)
  b.addWidget(build_sidebar(self))
  area=QWidget();al=QVBoxLayout(area);al.setContentsMargins(18,14,18,16);self.subbar=QFrame();self.subbar.setObjectName('subbar');self.subrow=QHBoxLayout(self.subbar);al.addWidget(self.subbar);self.stack=QStackedWidget();al.addWidget(self.stack,1);b.addWidget(area,1)
  self.export_page=None
  self.pages=[self.dashboard(),self.stats(),self.exports(),self.configpage()]
  for p in self.pages:self.stack.addWidget(p)
  self.setStyleSheet(STYLE);self.go(0);self.load_supabase(silent=True)
  self.supabase_timer=QTimer(self);self.supabase_timer.timeout.connect(self._supabase_auto_refresh);self.supabase_timer.start(300000)
  self._supabase_auto_refresh()
 def heading(self,t,s):
  w=QWidget();l=QVBoxLayout(w);l.setContentsMargins(0,0,0,6);a=QLabel(t);a.setObjectName('title');z=QLabel(s);z.setObjectName('muted');l.addWidget(a);l.addWidget(z);return w
 def dashboard(self):
  w=QWidget();l=QVBoxLayout(w);l.addWidget(self.heading('Tổng quan','Tình hình khai thác và tồn bãi từ dữ liệu nguồn'))
  r=QHBoxLayout();self.k=[Metric('TỔNG CONTAINER'),Metric('TỔNG TEUS'),Metric('HÀNG NHẬP'),Metric('HÀNG XUẤT')]
  for m in self.k:r.addWidget(m)
  l.addLayout(r);self.dstatus=QLabel('Chưa đồng bộ dữ liệu');self.dstatus.setObjectName('muted');l.addWidget(self.dstatus)
  syncrow=QHBoxLayout();q=QPushButton('Đồng bộ tồn bãi');q.clicked.connect(self.load_supabase);syncrow.addWidget(q)
  self.sync_status_label=QLabel('Chưa có lần đồng bộ thành công');self.sync_status_label.setObjectName('muted');syncrow.addWidget(self.sync_status_label,1);l.addLayout(syncrow);l.addStretch();return w
 def stats(self):
  w=QWidget();l=QVBoxLayout(w);l.setContentsMargins(0,0,0,0);l.setSpacing(8)
  self.stats_heading=self.heading('Thống kê tồn bãi','Báo cáo tồn bãi theo vùng và dữ liệu container chi tiết')
  l.addWidget(self.stats_heading)
  self.stats_stack=QStackedWidget();l.addWidget(self.stats_stack,1)
  # Tab 0: report table. Dimensions follow the supplied Outlook report image.
  overview=QWidget();ov=QVBoxLayout(overview);ov.setContentsMargins(0,0,0,0);ov.setSpacing(8);ov.setAlignment(Qt.AlignTop|Qt.AlignLeft)
  report_actions=QHBoxLayout()
  self.report_json_stamp=QLabel('Thời điểm cập nhật được lấy từ metadata JSON')
  self.report_json_stamp.setObjectName('muted');report_actions.addWidget(self.report_json_stamp)
  copy_report=QPushButton('Copy bảng thành ảnh');copy_report.clicked.connect(self.copy_yard_report);report_actions.addWidget(copy_report)
  report_actions.addStretch(1);ov.addLayout(report_actions)
  self.report_table=QTableWidget(9,4);self.report_table.setObjectName('yardReport')
  self.report_table.verticalHeader().hide();self.report_table.horizontalHeader().hide()
  self.report_table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.report_table.setFocusPolicy(Qt.NoFocus)
  self.report_table.setSelectionMode(QAbstractItemView.NoSelection);self.report_table.setShowGrid(True)
  self.report_table.setFixedWidth(572)
  self.report_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.report_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  for c,width in enumerate((198,199,86,89)):self.report_table.setColumnWidth(c,width)
  self.report_table.setStyleSheet("QTableWidget#yardReport{background:white;border:1px solid #9AAABD;border-radius:9px;gridline-color:#AAB7C6;color:#16324F;font-family:'Times New Roman';font-size:12pt;} QTableWidget#yardReport::item{padding:2px 5px;border:1px solid #AAB7C6;} ")
  ov.addWidget(self.report_table,0,Qt.AlignLeft|Qt.AlignTop)
  ov.addWidget(self.report_table,0,Qt.AlignLeft|Qt.AlignTop)
  self.report_note=QLabel('Số liệu được tính trực tiếp từ file tồn bãi và cấu hình bãi nối dài.')
  self.report_note.setObjectName('muted');ov.addWidget(self.report_note)
  self.stats_stack.addWidget(overview)
  # Tab 1: detailed inventory with global text filter.
  detail=QWidget();dl=QVBoxLayout(detail);dl.setContentsMargins(0,0,0,0)
  r=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Filter everything – tìm trên toàn bộ dữ liệu container...');self.search.textChanged.connect(self.refreshstats);r.addWidget(self.search,1)
  q=QPushButton('Đồng bộ tồn bãi');q.clicked.connect(self.load_supabase);r.addWidget(q)
  self.sync_status_detail=QLabel('Chưa có lần đồng bộ thành công');self.sync_status_detail.setObjectName('muted');r.addWidget(self.sync_status_detail);dl.addLayout(r)
  self.stable=table();dl.addWidget(self.stable,1);self.snote=QLabel();self.snote.setObjectName('muted');dl.addWidget(self.snote)
  self.stats_stack.addWidget(detail)
  drypage=QWidget();yl=QVBoxLayout(drypage);yl.setContentsMargins(0,0,0,0);yl.setSpacing(8)
  drybar=QHBoxLayout()
  self.dry_title=QLabel(f'Tồn bãi vỏ ngày {todayvn():%d/%m/%Y}'); self.dry_title.setStyleSheet("font-family:Arial;font-size:17pt;font-weight:700;color:#102B45;"); yl.addWidget(self.dry_title)
  self.dry_refresh=QPushButton('Làm mới');self.dry_refresh.clicked.connect(self.load);drybar.addWidget(self.dry_refresh)
  self.dry_copy=QPushButton('Copy bảng thành ảnh');self.dry_copy.clicked.connect(self.copy_dry_table);drybar.addWidget(self.dry_copy);drybar.addStretch(1);yl.addLayout(drybar)
  self.dry_table=QTableWidget();self.dry_table.setObjectName('dryCarrierTable')
  self.dry_table.verticalHeader().hide();self.dry_table.horizontalHeader().hide()
  self.dry_table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.dry_table.setSelectionMode(QAbstractItemView.NoSelection);self.dry_table.setFocusPolicy(Qt.NoFocus)
  self.dry_table.setStyleSheet("QTableWidget#dryCarrierTable{background:white;border:1px solid #8C8C8C;gridline-color:#8C8C8C;color:#102B45;font-size:11pt;} QTableWidget#dryCarrierTable::item{padding:2px 4px;border:0px;}")
  yl.addWidget(self.dry_table,1)
  self.dry_note=QLabel('Vỏ khô: F/E = E và Kích cỡ ISO kết thúc bằng G0.');self.dry_note.setObjectName('muted');yl.addWidget(self.dry_note)
  self.stats_stack.addWidget(drypage)
  # Tab AV/DL: rebuilt from scratch as ONE unified QTableWidget.
  # A single grid keeps all four reports aligned and avoids nested layout/scroll bugs.
  avscroll=QScrollArea(); self.av_page_scroll=avscroll; avscroll.setObjectName('avPageScroll'); avscroll.setWidgetResizable(True)
  avscroll.setFrameShape(QFrame.NoFrame)
  avscroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
  avscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  avpage=QWidget(); avroot=QVBoxLayout(avpage); avroot.setContentsMargins(0,0,0,0); avroot.setSpacing(7)
  avtitlebar=QHBoxLayout(); avtitle=QLabel('Thống kê vỏ AV / DL (không gồm bãi nối dài)'); avtitle.setStyleSheet('font-family:Arial;font-size:16pt;font-weight:700;color:#123B67;'); avtitlebar.addWidget(avtitle); avtitlebar.addStretch(1)
  self.av_copy=QPushButton('Copy bảng'); self.av_copy.clicked.connect(self.copy_av_tables); avtitlebar.addWidget(self.av_copy); avroot.addLayout(avtitlebar)
  self.av_summary_note=QLabel('Chỉ tính vỏ khô F/E=E, ISO kết thúc G0 tại bãi chính Tân Vũ. Tự động loại trừ các bãi nối dài và vị trí loại trừ theo cấu hình quản lý.'); self.av_summary_note.setObjectName('muted'); avroot.addWidget(self.av_summary_note)
  self.av_table=QTableWidget(); self.av_table.setObjectName('avUnifiedTable')
  self.av_table.verticalHeader().hide(); self.av_table.horizontalHeader().hide()
  self.av_table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.av_table.setSelectionMode(QAbstractItemView.NoSelection); self.av_table.setFocusPolicy(Qt.NoFocus)
  self.av_table.setShowGrid(False); self.av_table.setWordWrap(False)
  self.av_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
  self.av_table.setMinimumHeight(0)
  self.av_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
  self.av_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  self.av_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
  self.av_table.setStyleSheet('QTableWidget#avUnifiedTable{background:#FFFFFF;border:1px solid #B7CBDC;color:#18324F;font-family:Arial;font-size:9pt;} QTableWidget#avUnifiedTable::item{padding:2px 3px;border:1px solid #C7D7E4;}')
  avroot.addWidget(self.av_table,0)
  avbar=QHBoxLayout(); self.av_refresh=QPushButton('Làm mới'); self.av_refresh.clicked.connect(self.load); avbar.addWidget(self.av_refresh)
  self.av_export=QPushButton('Xuất Excel tổng hợp'); self.av_export.clicked.connect(self.export_av_summary); avbar.addWidget(self.av_export); avbar.addStretch(1); avroot.addLayout(avbar)
  detailbox=QGroupBox('TRÍCH XUẤT CHI TIẾT CONTAINER'); detail_l=QVBoxLayout(detailbox); filters=QHBoxLayout()
  self.av_status=QComboBox(); self.av_status.addItems(['Tất cả','AV','DL','Chưa phân loại']); filters.addWidget(QLabel('Phân loại')); filters.addWidget(self.av_status)
  self.av_clean=QComboBox(); self.av_clean.addItems(['Tất cả','Đã vệ sinh','Chưa vệ sinh']); filters.addWidget(QLabel('Vệ sinh')); filters.addWidget(self.av_clean)
  self.av_size=QComboBox(); self.av_size.addItems(['Tất cả','20','40','45']); filters.addWidget(QLabel('Cỡ')); filters.addWidget(self.av_size)
  self.av_carrier=QComboBox(); self.av_carrier.addItem('Tất cả hãng'); filters.addWidget(QLabel('Hãng')); filters.addWidget(self.av_carrier)
  self.av_load_detail=QPushButton('Lọc chi tiết'); self.av_load_detail.clicked.connect(self.refresh_av_detail); filters.addWidget(self.av_load_detail)
  self.av_export_detail=QPushButton('Xuất Excel chi tiết'); self.av_export_detail.clicked.connect(self.export_av_detail); filters.addWidget(self.av_export_detail); detail_l.addLayout(filters)
  self.av_detail_table=table(); self.av_detail_table.setObjectName('avDetailTable')
  self.av_detail_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  self.av_detail_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
  self.av_detail_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
  self.av_detail_table.verticalHeader().setDefaultSectionSize(29)
  self.av_detail_table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
  self.av_detail_table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
  self.av_detail_table.setMinimumHeight(0)
  detail_l.addWidget(self.av_detail_table,0)
  self.av_detail_note=QLabel('Chọn điều kiện và nhấn Lọc chi tiết.'); self.av_detail_note.setObjectName('muted'); detail_l.addWidget(self.av_detail_note)
  detailbox.setMinimumHeight(0); avroot.addWidget(detailbox,0)
  avroot.addStretch(1)
  avscroll.setWidget(avpage)
  self.stats_stack.addWidget(avscroll)
  for control in (self.av_status,self.av_clean,self.av_size,self.av_carrier): control.currentIndexChanged.connect(self.refresh_av_detail)
  return w
 def exports(self):
  w=QWidget();l=QVBoxLayout(w);label=QLabel('Mở menu để tải chức năng Kiểm tra hàng xuất...')
  label.setAlignment(Qt.AlignCenter);l.addWidget(label);return w
 def msk(self):
  w=QWidget();l=QVBoxLayout(w);l.addWidget(self.heading('Báo cáo hãng tàu – MSK','Số liệu tuần được lưu; ngày đã chốt không thể random lại'))
  self.week=QLabel();self.week.setObjectName('title');l.addWidget(self.week);r=QHBoxLayout();self.rand=QPushButton('Random số liệu hôm nay');self.rand.setObjectName('primary');self.rand.clicked.connect(self.randomday);self.lock=QPushButton('Chốt hôm nay');self.lock.clicked.connect(self.lockday);self.mstatus=QLabel();self.mstatus.setObjectName('muted');r.addWidget(self.rand);r.addWidget(self.lock);r.addWidget(self.mstatus,1);l.addLayout(r)
  self.mtable=QTableWidget(4,8);self.mtable.setHorizontalHeaderLabels(['Chỉ tiêu','Mon','Tue','Wed','Thu','Fri','Sat','Sun']);self.mtable.verticalHeader().hide();self.mtable.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
  for i,n in enumerate(['Yard utilization','Import utilization','Export utilization','Reefer utilization']):self.mtable.setItem(i,0,QTableWidgetItem(n))
  l.addWidget(self.mtable);self.minfo=QLabel();self.minfo.setObjectName('muted');l.addWidget(self.minfo);l.addStretch();return w
 def email(self):
  w=QWidget();l=QVBoxLayout(w);l.setSpacing(9)
  l.addWidget(self.heading('Gửi email báo cáo tồn bãi','Microsoft 365 · SMTP STARTTLS · OAuth2 · Không lưu mật khẩu email'))
  self._mail_access_token=None;self._mail_worker=None;self._mail_attachments=[]
  cfg=self.read_email_config()
  box=QGroupBox('CẤU HÌNH MÁY CHỦ SMTP');grid=QGridLayout(box)
  self.smtp_host=QLineEdit(cfg.get('host','smtp.office365.com'))
  self.smtp_port=QSpinBox();self.smtp_port.setRange(1,65535);self.smtp_port.setValue(int(cfg.get('port',587)))
  self.smtp_security=QComboBox();self.smtp_security.addItems(['STARTTLS']);self.smtp_user=QLineEdit(cfg.get('username','ops.tv@haiphongport.com.vn'))
  self.smtp_auth_method=QComboBox();self.smtp_auth_method.addItems(['Mật khẩu (SMTP AUTH)','OAuth2 (Microsoft 365)']);self.smtp_auth_method.setCurrentIndex(0 if cfg.get('auth_method','password')=='password' else 1)
  self.smtp_password=QLineEdit();self.smtp_password.setEchoMode(QLineEdit.Password);self.smtp_password.setPlaceholderText('Nhập mật khẩu khi cần gửi – không lưu vào cấu hình')
  self.smtp_client=QLineEdit(cfg.get('client_id',''));self.smtp_tenant=QLineEdit(cfg.get('tenant_id','organizations'))
  self.smtp_client.setPlaceholderText('Application (client) ID từ Microsoft Entra ID')
  self.smtp_tenant.setPlaceholderText('Tenant ID hoặc organizations')
  grid.addWidget(QLabel('Máy chủ'),0,0);grid.addWidget(self.smtp_host,0,1)
  grid.addWidget(QLabel('Cổng'),0,2);grid.addWidget(self.smtp_port,0,3)
  grid.addWidget(QLabel('Bảo mật'),0,4);grid.addWidget(self.smtp_security,0,5)
  grid.addWidget(QLabel('Tài khoản'),1,0);grid.addWidget(self.smtp_user,1,1,1,2)
  grid.addWidget(QLabel('Xác thực'),1,3);grid.addWidget(QLabel('OAuth2 (Microsoft 365)'),1,4,1,2)
  grid.addWidget(QLabel('Client ID'),2,0);grid.addWidget(self.smtp_client,2,1,1,2)
  grid.addWidget(QLabel('Tenant ID'),2,3);grid.addWidget(self.smtp_tenant,2,4,1,2)
  actions=QHBoxLayout();self.mail_save_cfg=QPushButton('Lưu cấu hình');self.mail_save_cfg.clicked.connect(self.save_email_config)
  self.mail_login=QPushButton('Đăng nhập Microsoft 365');self.mail_login.setObjectName('primary');self.mail_login.clicked.connect(self.login_microsoft365)
  self.mail_test=QPushButton('Kiểm tra SMTP');self.mail_test.clicked.connect(self.test_smtp)
  actions.addWidget(self.mail_save_cfg);actions.addWidget(self.mail_login);actions.addWidget(self.mail_test);actions.addStretch(1)
  grid.addLayout(actions,3,0,1,6);l.addWidget(box)
  self.mail_auth_status=QLabel('Chế độ mật khẩu: nhập mật khẩu vào ô trên. Mật khẩu chỉ dùng trong phiên gửi và không được lưu vào file cấu hình.')
  self.mail_auth_status.setObjectName('muted');l.addWidget(self.mail_auth_status)
  formbox=QGroupBox('SOẠN EMAIL');f=QFormLayout(formbox)
  self.account=QLineEdit(cfg.get('username','ops.tv@haiphongport.com.vn'));self.account.setReadOnly(True)
  template=self.read_email_template()
  self.to=QLineEdit(template.get('to','dhsx@haiphongport.com.vn; plan@haiphongport.com.vn'))
  self.cc=QLineEdit(template.get('cc','tv3@haiphongport.com.vn'))
  self.subject=QLineEdit(template.get('subject','Báo cáo tình hình tồn bãi Cảng Tân Vũ'))
  self.body=QTextEdit(template.get('body','Kính gửi Quý đơn vị,\n\nTrung tâm ĐHSX Tân Vũ gửi báo cáo tình hình tồn bãi container hiện tại như file đính kèm.\n\nTrân trọng!'));self.body.setMinimumHeight(110)
  for a,x in [('Tài khoản gửi',self.account),('Người nhận (To) – phân cách bằng ;',self.to),('CC – phân cách bằng ;',self.cc),('Tiêu đề',self.subject),('Nội dung',self.body)]:f.addRow(a,x)
  l.addWidget(formbox)
  attachbox=QGroupBox('TỆP ĐÍNH KÈM');ab=QHBoxLayout(attachbox);self.mail_attach_list=QListWidget();self.mail_attach_list.setMaximumHeight(72);ab.addWidget(self.mail_attach_list,1)
  attach_actions=QVBoxLayout();add=QPushButton('Thêm tệp...');add.clicked.connect(self.add_mail_attachments);remove=QPushButton('Bỏ tệp chọn');remove.clicked.connect(self.remove_mail_attachment);attach_actions.addWidget(add);attach_actions.addWidget(remove);attach_actions.addStretch(1);ab.addLayout(attach_actions);l.addWidget(attachbox)
  r=QHBoxLayout()
  for text,fn in [('Lưu mẫu email',self.savemail),('Xem trước',self.preview),('Gửi email',self.sendmail)]:
   x=QPushButton(text);x.clicked.connect(fn)
   if text=='Gửi email':x.setObjectName('primary');self.mail_send_button=x
   r.addWidget(x)
  r.addStretch(1);l.addLayout(r)
  self.estatus=QLabel('Sẵn sàng cấu hình.');self.estatus.setObjectName('muted');l.addWidget(self.estatus)
  self.mail_history_label=QLabel(self.email_history_summary());self.mail_history_label.setObjectName('muted');l.addWidget(self.mail_history_label)
  l.addStretch(1);return w
 def configpage(self):
  w=QWidget();outer=QVBoxLayout(w);outer.setContentsMargins(0,0,0,0);outer.setSpacing(8)
  outer.addWidget(self.heading('Cấu hình','Tách riêng kết nối nguồn dữ liệu và cấu hình vận hành bãi'))
  self.config_stack=QStackedWidget();outer.addWidget(self.config_stack,1)
  # Tab 0: source
  source=QWidget();sl=QVBoxLayout(source)
  srcbox=QGroupBox('DỮ LIỆU NGUỒN');src=QHBoxLayout(srcbox)
  self.pathlabel=QLabel('Nguồn dữ liệu: Supabase · tự động làm mới 5 phút');self.pathlabel.setWordWrap(True);src.addWidget(self.pathlabel,1)
  sync=QPushButton('Đồng bộ ngay');sync.clicked.connect(self.load_supabase);src.addWidget(sync)
  self.sync_status_source=QLabel('Chưa có lần đồng bộ thành công');self.sync_status_source.setObjectName('muted');self.sync_status_source.setWordWrap(True);src.addWidget(self.sync_status_source);sl.addWidget(srcbox)
  sb=QGroupBox('KẾT NỐI SUPABASE');sf=QFormLayout(sb)
  self.supabase_url=QLineEdit(self.cfg.get('supabase_url',os.getenv('SUPABASE_URL','')))
  self.supabase_key=QLineEdit(self.cfg.get('supabase_key',os.getenv('SUPABASE_KEY','')));self.supabase_key.setEchoMode(QLineEdit.Password)
  self.supabase_bucket=QLineEdit(self.cfg.get('supabase_bucket','tos-snapshots'))
  sf.addRow('SUPABASE_URL',self.supabase_url);sf.addRow('SUPABASE_KEY',self.supabase_key);sf.addRow('Bucket',self.supabase_bucket);sl.addWidget(sb)
  sl.addWidget(QLabel('Nguồn Supabase được dùng chung cho Thống kê tồn bãi và Kiểm tra hàng xuất. Tự đồng bộ mỗi 5 phút.'))
  save_source=QPushButton('Lưu kết nối nguồn');save_source.setObjectName('primary');save_source.clicked.connect(self.saveconfig);sl.addWidget(save_source,0,Qt.AlignLeft);sl.addStretch()
  self.config_stack.addWidget(source)
  # Tab 1: satellite/extension yards
  yards=QWidget();yl=QVBoxLayout(yards);yardbox=QGroupBox('QUẢN LÝ DANH SÁCH BÃI NỐI DÀI');yb=QVBoxLayout(yardbox)
  yb.addWidget(QLabel('Thêm mã bãi đúng với giá trị xuất hiện trong trường vị trí bãi của dữ liệu Supabase. Có thể bật/tắt thống kê hoặc xóa bãi khỏi cấu hình.'))
  addrow=QHBoxLayout();self.newyard=QLineEdit();self.newyard.setPlaceholderText('Ví dụ: TV4 hoặc KMCS');addrow.addWidget(self.newyard,1)
  addbtn=QPushButton('+ Thêm bãi');addbtn.clicked.connect(self.add_yard);addrow.addWidget(addbtn);yb.addLayout(addrow)
  self.yardtable=QTableWidget(0,3);self.yardtable.setHorizontalHeaderLabels(['Tên bãi','Thống kê','']);self.yardtable.verticalHeader().hide();self.yardtable.setSelectionBehavior(QAbstractItemView.SelectRows);self.yardtable.setSelectionMode(QAbstractItemView.SingleSelection);self.yardtable.setEditTriggers(QAbstractItemView.NoEditTriggers);self.yardtable.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch);self.yardtable.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeToContents);self.yardtable.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeToContents);yb.addWidget(self.yardtable);yl.addWidget(yardbox)
  save_yards=QPushButton('Lưu cấu hình bãi');save_yards.setObjectName('primary');save_yards.clicked.connect(self.saveconfig);yl.addWidget(save_yards,0,Qt.AlignLeft);yl.addStretch();self.config_stack.addWidget(yards)
  # Tab 2: exclusions
  exclusions=QWidget();el=QVBoxLayout(exclusions);exbox=QGroupBox('VỊ TRÍ LOẠI TRỪ KHỎI TỔNG TỒN');eb=QVBoxLayout(exbox)
  self.excluded=QLineEdit(', '.join(self.cfg.get('excluded_locations',['CV/TV'])));self.excluded.setPlaceholderText('Ví dụ: CV/TV, KH, vị trí khác');eb.addWidget(self.excluded)
  eb.addWidget(QLabel('Nhập các mã vị trí cần loại trừ, phân cách bằng dấu phẩy.'));el.addWidget(exbox)
  save_ex=QPushButton('Lưu vị trí loại trừ');save_ex.setObjectName('primary');save_ex.clicked.connect(self.saveconfig);el.addWidget(save_ex,0,Qt.AlignLeft);el.addStretch();self.config_stack.addWidget(exclusions)
  self._populate_yard_table();return w
 def _yard_names(self):
  return sorted(set([str(x).strip().upper() for x in self.cfg.get('satellite_yards',[]) if str(x).strip()] + [str(x).strip().upper() for x in self.cfg.get('inactive_satellite_yards',[]) if str(x).strip()]))
 def _populate_yard_table(self):
  if not hasattr(self,'yardtable'):return
  active={str(x).strip().upper() for x in self.cfg.get('satellite_yards',[])}
  names=self._yard_names();self.yardtable.setRowCount(len(names))
  for r,name in enumerate(names):
   item=QTableWidgetItem(name);item.setFlags(item.flags() & ~Qt.ItemIsEditable);self.yardtable.setItem(r,0,item)
   check=QCheckBox('Đang thống kê');check.setChecked(name in active);check.setStyleSheet('QCheckBox{padding:5px;}');self.yardtable.setCellWidget(r,1,check)
   remove=QPushButton('Xóa');remove.setObjectName('danger');remove.clicked.connect(lambda checked=False,n=name:self.remove_yard(n));self.yardtable.setCellWidget(r,2,remove)
 def add_yard(self):
  name=self.newyard.text().strip().upper()
  if not name:
   QMessageBox.warning(self,'Thiếu tên bãi','Anh nhập mã bãi cần thêm.');return
  if not re.fullmatch(r'[A-Z0-9_-]{2,20}',name):
   QMessageBox.warning(self,'Tên bãi chưa hợp lệ','Mã bãi chỉ gồm chữ, số, dấu gạch ngang hoặc gạch dưới (2–20 ký tự).');return
  if name in self._yard_names():
   QMessageBox.information(self,'Đã tồn tại',f'Bãi {name} đã có trong cấu hình.');return
  self.cfg.setdefault('satellite_yards',[]).append(name);self.newyard.clear();self._populate_yard_table()
 def remove_yard(self,name):
  reply=QMessageBox.question(self,'Xóa bãi nối dài',f'Xóa {name} khỏi cấu hình bãi nối dài? Dữ liệu container trong Excel không bị xóa.')
  if reply!=QMessageBox.Yes:return
  self.cfg['satellite_yards']=[x for x in self.cfg.get('satellite_yards',[]) if str(x).upper()!=name]
  self.cfg['inactive_satellite_yards']=[x for x in self.cfg.get('inactive_satellite_yards',[]) if str(x).upper()!=name]
  self._populate_yard_table()
 def go(self,i):
  self.idx=i
  if i==2 and self.export_page is None:
   old=self.pages[2]
   self.export_page=ExportCheckPage(DATA,self.stack)
   if not self.df.empty:
    self.export_page.set_yard_dataframe(self.df)
   self.stack.removeWidget(old);old.deleteLater()
   self.pages[2]=self.export_page;self.stack.insertWidget(2,self.export_page)
  elif i==2 and self.export_page is not None:
   current_path=getattr(self.export_page,'yard_path',None)
   if isinstance(current_path,Path) and current_path != DATA:
    self.export_page.yard_path=DATA
    self.export_page.reload_yard()
  self.stack.setCurrentIndex(i)
  for j,b in enumerate(self.nav):b.setChecked(i==j)
  while self.subrow.count():
   x=self.subrow.takeAt(0)
   if x.widget():x.widget().deleteLater()
  self.subbuttons=[]
  # Export Check is a single-page workspace; it has no horizontal submenu.
  self.subbar.setVisible(i!=2)
  if i!=2:
   for s in SUB[i]:
    b=QPushButton(s);b.setObjectName('sub');b.setCheckable(True);b.clicked.connect(lambda z=False,t=s:self.selectsub(t));self.subrow.addWidget(b);self.subbuttons.append(b)
   self.subrow.addStretch();self.selectsub(SUB[i][0])
 def selectsub(self,s):
  self.sub=s
  for b in self.subbuttons:b.setChecked(b.text()==s)
  if self.idx==3 and hasattr(self,'config_stack'):
   self.config_stack.setCurrentIndex({'Dữ liệu nguồn':0,'Danh sách bãi':1,'Vị trí loại trừ':2}.get(s,0))
  if self.idx==1:
   if hasattr(self,'stats_stack'):
    page_index=0 if s=='Tổng quan' else 2 if s=='Vỏ khô theo hãng' else 3 if s=='Thống kê AV/DL' else 1
    self.stats_stack.setCurrentIndex(page_index)
   # AV/DL is rendered explicitly here. Do not depend on the generic
   # refreshstats dispatcher: that dispatcher can return early when the
   # source dataframe is not yet loaded during page switching.
   if s=='Thống kê AV/DL':
    self.render_av_page_now()
   else:
    self.refreshstats()
  if self.idx==3:self.refreshmsk()
 def render_av_page_now(self):
  try:
   self.av_table.setVisible(True)
   if self.df.empty:
    self.av_table.clear(); self.av_table.setRowCount(1); self.av_table.setColumnCount(1)
    self.av_table.setItem(0,0,QTableWidgetItem('Chưa có dữ liệu nguồn. Hãy kiểm tra file tồn bãi và nhấn Làm mới.'))
    self.av_summary_note.setText('Chưa tải được dữ liệu tồn bãi.')
    return
   good, tv, sat = self.frames()
   self.render_av_reports(good)
   self.refresh_av_detail()
   self.av_table.show(); self.av_table.updateGeometry(); self.av_table.viewport().update(); self.av_table.repaint()
  except Exception as exc:
   self.av_table.clear(); self.av_table.setRowCount(1); self.av_table.setColumnCount(1)
   msg=f'Lỗi dựng bảng AV/DL: {type(exc).__name__}: {exc}'
   self.av_table.setItem(0,0,QTableWidgetItem(msg))
   self.av_summary_note.setText(msg)
 def importlist(self):
  p,_=QFileDialog.getOpenFileName(self,'Chọn file danh sách','','Excel (*.xlsx *.xls)')
  if p:
   try:
    x=pd.read_excel(p,sheet_name=None,dtype=str,header=None);self.listin.setPlainText('\n'.join(str(v) for sh in x.values for row in sh.fillna('').values.tolist() for v in row if str(v).strip()))
   except Exception as e:QMessageBox.critical(self,'Lỗi',str(e))
 def checklist(self):
  if self.df.empty:return
  raw=self.listin.toPlainText()
  entries={}
  for line in raw.splitlines():
   matches=CRE.findall(line.upper())
   if not matches: continue
   cont=re.sub(r'[\s-]','',matches[0]).upper()
   # POD may be supplied after the container, e.g. ABCU1234567, KHH or ABCU1234567 VNTVP.
   rest=line.upper().replace(matches[0].upper(),' ')
   tokens=re.findall(r'(?<![A-Z])[A-Z]{3,7}(?![A-Z])',rest)
   pod=''
   if tokens:
    token=tokens[-1]
    pod=token[-3:] if len(token)>=5 else (token if len(token)==3 else '')
   entries[cont]=pod
  if not entries:
   QMessageBox.warning(self,'Thiếu dữ liệu','Không tìm thấy mã container hợp lệ.');return
  d=self.df.copy();d['_key']=d.Container.str.upper().str.replace(r'[\s-]','',regex=True)
  ix=d.drop_duplicates('_key').set_index('_key');rows=[]
  for c,pod in entries.items():
   if c not in ix.index:
    rows.append({'Container':c,'POD yêu cầu':pod,'Kết quả':'Không có trong tồn bãi','Cảng dỡ':'','Tàu':'','Vị trí':''})
    continue
   r=ix.loc[c]
   if isinstance(r,pd.DataFrame):r=r.iloc[0]
   actual=str(r.get('Cảng Dỡ','')).upper().strip()
   actual_code=actual[-3:] if len(actual)>=5 else actual
   if pod:
    result='POD khớp' if pod==actual_code else 'POD không khớp'
   else: result='Có trong tồn bãi'
   rows.append({'Container':c,'POD yêu cầu':pod,'Kết quả':result,'Cảng dỡ':actual,'Tàu':r.get('Lịch trình tàu',''),'Hướng':r.get('Hướng',''),'Vị trí':r.get('Vị trí trên bãi',''),'Kích cỡ':r.get('Kích cỡ',''),'Hãng':r.get('Hãng khai thác','')})
  out=pd.DataFrame(rows);self.extable.setModel(Model(out))
  found=int(out['Kết quả'].isin(['Có trong tồn bãi','POD khớp']).sum())
  bad=int(out['Kết quả'].eq('POD không khớp').sum())
  self.exsummary.setText(f'Đã kiểm tra {len(entries)} container · Có trong bãi/POD khớp: {found} · POD không khớp: {bad} · Không có trong bãi: {len(entries)-found-bad}')
 def readweekly(self):
  try:return json.loads(WEEKLY.read_text(encoding='utf8'))
  except:return {}
 def weekkeys(self):
  d=todayvn();y,w,wd=d.isocalendar();return d,f'{w:02d}/{y}',wd
 def refreshmsk(self):
  if not hasattr(self,'mtable'):return
  d,w,wd=self.weekkeys();self.week.setText(f'Tuần {w} | Ngày hiện tại: {d:%d/%m/%Y}');data=self.readweekly().get(w,{});locked=data.get('__locked_days__',[])
  names=['Yard utilization','Import utilization','Export utilization','Reefer utilization']
  for col in range(1,8):
   dt=d-timedelta(days=wd-col) if col<=wd else None;daily=data.get(dt.isoformat(),{}) if dt else {}
   for row,name in enumerate(names):
    v=daily.get(name,'–');self.mtable.setItem(row,col,QTableWidgetItem(f'{v}%' if v!='–' else '–'))
  gen=d.isoformat() in data;lock=d.isoformat() in locked;self.rand.setEnabled(not lock);self.lock.setEnabled(gen and not lock);self.rand.setText('Random lại hôm nay' if gen else 'Random số liệu hôm nay')
  self.mstatus.setText('Hôm nay đã chốt.' if lock else ('Đã có số liệu hôm nay, kiểm tra rồi chốt.' if gen else 'Chưa có số liệu hôm nay.'))
  self.minfo.setText('Ngày đã chốt: '+(', '.join(locked) if locked else 'Chưa có ngày nào')+'.')
 def randomday(self):
  d,w,wd=self.weekkeys();reports=self.readweekly();data=reports.get(w,{})
  if d.isoformat() in data.get('__locked_days__',[]):return
  imp=random.randint(55,85);exp=random.randint(55,65) if imp>=80 else random.randint(60,75) if imp>=65 else random.randint(75,85)
  data[d.isoformat()]={'Yard utilization':random.randint(70,80),'Import utilization':imp,'Export utilization':exp,'Reefer utilization':random.randint(30,65)}
  reports[w]=data;savejson(WEEKLY,reports);self.refreshmsk()
 def lockday(self):
  d,w,wd=self.weekkeys();reports=self.readweekly();data=reports.get(w,{})
  if d.isoformat() not in data:QMessageBox.warning(self,'Chưa có số liệu','Hãy random số liệu hôm nay trước.');return
  locked=data.get('__locked_days__',[])
  if d.isoformat() not in locked:locked.append(d.isoformat())
  data['__locked_days__']=locked;reports[w]=data;savejson(WEEKLY,reports);self.refreshmsk()
 def read_email_config(self):
  try:return json.loads(EMAIL_CONFIG.read_text(encoding='utf8'))
  except:return {}
 def read_email_template(self):
  try:return json.loads((ROOT/'data'/'email_template.json').read_text(encoding='utf8'))
  except:return {}
 def email_history_summary(self):
  try:
   h=json.loads(EMAIL_HISTORY.read_text(encoding='utf8'))
   if h:return 'Gửi gần nhất: '+str(h[-1].get('sent_at',''))+' · '+str(h[-1].get('subject',''))
  except:pass
  return 'Chưa có lịch sử gửi email.'
 def current_mail_config(self):
  return {'host':self.smtp_host.text().strip(),'port':self.smtp_port.value(),'security':self.smtp_security.currentText(),'username':self.smtp_user.text().strip(),'auth_method':'password' if self.smtp_auth_method.currentIndex()==0 else 'oauth2','client_id':self.smtp_client.text().strip(),'tenant_id':self.smtp_tenant.text().strip() or 'organizations'}
 def save_email_config(self):
  cfg=self.current_mail_config()
  if not cfg['host'] or not cfg['username']:
   QMessageBox.warning(self,'Thiếu cấu hình','Cần nhập máy chủ SMTP và tài khoản gửi.');return
  savejson(EMAIL_CONFIG,cfg);self.account.setText(cfg['username']);self.estatus.setText('Đã lưu cấu hình SMTP. Mật khẩu không được lưu.')
 def update_mail_auth_ui(self):
  password_mode=self.smtp_auth_method.currentIndex()==0
  self.smtp_password.setEnabled(password_mode)
  self.smtp_client.setEnabled(not password_mode);self.smtp_tenant.setEnabled(not password_mode)
  self.mail_login.setVisible(not password_mode)
  if password_mode:
   self.mail_auth_status.setText('Đang chọn xác thực bằng mật khẩu SMTP AUTH. Nhập mật khẩu; ứng dụng chỉ giữ trong bộ nhớ khi gửi, không lưu ra file.')
  else:
   self.mail_auth_status.setText('Đang chọn OAuth2. Cần Client ID, Tenant ID và quyền delegated SMTP.Send từ IT.')
 def _mail_busy(self,busy):
  for name in ('mail_login','mail_test','mail_send_button','mail_save_cfg'):
   x=getattr(self,name,None)
   if x:x.setEnabled(not busy)
 def login_microsoft365(self):
  if self.smtp_auth_method.currentIndex()==0:return
  cfg=self.current_mail_config()
  if not cfg['client_id']:
   QMessageBox.warning(self,'Thiếu Client ID','Cần đăng ký ứng dụng Microsoft Entra ID, cấp quyền delegated SMTP.Send và nhập Application (client) ID.');return
  self.save_email_config();self._mail_busy(True);self.estatus.setText('Đang khởi tạo đăng nhập Microsoft 365...')
  self._mail_worker=MailWorker('login',cfg);self._mail_worker.device_message.connect(self.show_device_code);self._mail_worker.result_ready.connect(self.mail_worker_done);self._mail_worker.start()
 def show_device_code(self,message):
  QDesktopServices.openUrl(QUrl('https://microsoft.com/devicelogin'))
  QMessageBox.information(self,'Đăng nhập Microsoft 365',message+'\n\nSau khi xác nhận trên trình duyệt, quay lại ứng dụng để hoàn tất.')
 def test_smtp(self):
  cfg=self.current_mail_config()
  if cfg['auth_method']=='password':
   password=self.smtp_password.text()
   if not password:
    QMessageBox.warning(self,'Thiếu mật khẩu','Nhập mật khẩu tài khoản gửi trước khi kiểm tra SMTP.');return
   self._mail_worker=MailWorker('test',cfg,password=password)
  else:
   if not self._mail_access_token:
    QMessageBox.warning(self,'Chưa đăng nhập','Hãy bấm Đăng nhập Microsoft 365 trước.');return
   self._mail_worker=MailWorker('test',cfg,token=self._mail_access_token)
  self._mail_busy(True);self.estatus.setText('Đang kiểm tra kết nối SMTP...')
  self._mail_worker.result_ready.connect(self.mail_worker_done);self._mail_worker.start()
 def add_mail_attachments(self):
  paths,_=QFileDialog.getOpenFileNames(self,'Chọn tệp đính kèm','','All files (*.*)')
  for p in paths:
   if p not in self._mail_attachments:self._mail_attachments.append(p);self.mail_attach_list.addItem(p)
 def remove_mail_attachment(self):
  row=self.mail_attach_list.currentRow()
  if row>=0:self.mail_attach_list.takeItem(row);self._mail_attachments.pop(row)
 def savemail(self):
  obj={'account':self.account.text(),'to':self.to.text(),'cc':self.cc.text(),'subject':self.subject.text(),'body':self.body.toPlainText(),'attachments':self._mail_attachments}
  savejson(ROOT/'data'/'email_template.json',obj);self.estatus.setText('Đã lưu mẫu email và danh sách tệp đính kèm.')
 def preview(self):
  QMessageBox.information(self,'Xem trước email',f'Từ: {self.account.text()}\nĐến: {self.to.text()}\nCC: {self.cc.text()}\nTiêu đề: {self.subject.text()}\nĐính kèm: {len(self._mail_attachments)} tệp\n\n{self.body.toPlainText()}')
 def sendmail(self):
  cfg=self.current_mail_config()
  password_mode=cfg['auth_method']=='password'
  password=self.smtp_password.text() if password_mode else None
  if password_mode and not password:
   QMessageBox.warning(self,'Thiếu mật khẩu','Nhập mật khẩu tài khoản gửi trước khi gửi email.');return
  if not password_mode and not self._mail_access_token:
   QMessageBox.warning(self,'Chưa xác thực','Hãy đăng nhập Microsoft 365 bằng OAuth2 trước khi gửi.');return
  if not self.to.text().strip() or not self.subject.text().strip():
   QMessageBox.warning(self,'Thiếu thông tin','Cần nhập ít nhất một người nhận và tiêu đề email.');return
  missing=[p for p in self._mail_attachments if not Path(p).is_file()]
  if missing:QMessageBox.warning(self,'Tệp đính kèm không tồn tại','\n'.join(missing));return
  if QMessageBox.question(self,'Xác nhận gửi',f'Gửi email từ {self.account.text()} đến:\n{self.to.text()}\n\nTiêu đề: {self.subject.text()}\nĐính kèm: {len(self._mail_attachments)} tệp\n\nXác nhận gửi?')!=QMessageBox.Yes:return
  payload={'to':self.to.text(),'cc':self.cc.text(),'subject':self.subject.text(),'body':self.body.toPlainText(),'attachments':list(self._mail_attachments)}
  self._mail_busy(True);self.estatus.setText('Đang gửi email qua Microsoft 365...')
  self._mail_worker=MailWorker('send',cfg,token=self._mail_access_token if not password_mode else None,password=password,payload=payload);self._mail_worker.result_ready.connect(self.mail_worker_done);self._mail_worker.start()
 def mail_worker_done(self,ok,message,data):
  self._mail_busy(False)
  if data and data.get('access_token'):
   self._mail_access_token=data['access_token'];self.mail_auth_status.setText('Đã đăng nhập Microsoft 365 bằng OAuth2. Token chỉ lưu trong bộ nhớ phiên làm việc.');self.estatus.setText('Xác thực thành công. Có thể kiểm tra SMTP hoặc gửi email.')
  elif ok and data and data.get('sent'):
   history=[]
   try:history=json.loads(EMAIL_HISTORY.read_text(encoding='utf8'))
   except:pass
   history.append({'sent_at':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'from':self.account.text(),'to':self.to.text(),'cc':self.cc.text(),'subject':self.subject.text(),'attachments':len(self._mail_attachments),'status':'sent'})
   savejson(EMAIL_HISTORY,history[-200:]);self.mail_history_label.setText(self.email_history_summary());self.estatus.setText('Gửi email thành công.');QMessageBox.information(self,'Gửi email','Microsoft 365 đã chấp nhận gửi email.')
  else:
   self.estatus.setText('Lỗi: '+message);QMessageBox.critical(self,'Không gửi được email',message)
 def saveconfig(self):
  active=[];inactive=[]
  for r in range(self.yardtable.rowCount()):
   item=self.yardtable.item(r,0);name=item.text().strip().upper() if item else ''
   check=self.yardtable.cellWidget(r,1)
   if not name:continue
   (active if check and check.isChecked() else inactive).append(name)
  self.cfg.update({'satellite_yards':active,'inactive_satellite_yards':inactive,'excluded_locations':[x.strip().upper() for x in self.excluded.text().split(',') if x.strip()],'source_file':str(DATA),'source_mode':'supabase','supabase_url':self.supabase_url.text().strip(),'supabase_bucket':self.supabase_bucket.text().strip() or 'tos-snapshots'});self._save_supabase_env()
  savejson(CONFIG,self.cfg)
  self.refreshstats()
  if self.export_page is not None and not self.df.empty:
   self.export_page.set_yard_dataframe(self.df)
  QMessageBox.information(self,'Cấu hình','Đã lưu danh sách bãi nối dài và vị trí loại trừ.')
STYLE=r'''
QMainWindow,QWidget{background:#f3f6fb;color:#172b4d;font-family:Segoe UI;font-size:10pt}
#header{background:#0b3767;border:0}#brand{color:white;font-size:19pt;font-weight:800;padding-left:20px}
#side{background:#102f55;color:white;border:0}#version{color:#c6d7ea;background:#173f6b;padding:7px;border-radius:4px;font-size:9pt}
QPushButton#nav{background:transparent;color:#dbe8f5;text-align:left;padding:13px 14px;border:0;border-radius:8px;font-weight:600}
QPushButton#nav:hover,QPushButton#nav:checked{background:#24527f;color:white}
#subbar{background:#eaf1f8;border:1px solid #d7e3f0;border-radius:9px}
QPushButton#sub{background:transparent;color:#234362;border:0;border-radius:7px;padding:10px 15px;font-weight:600}
QPushButton#sub:hover{background:#dbe9f8}QPushButton#sub:checked{background:white;color:#0874d1;border:1px solid #c9dcef}
#title{font-size:21pt;font-weight:700;color:#142d4e}#muted{color:#72839a}
#metric{background:white;border:1px solid #e3eaf2;border-radius:12px}#metricTitle{color:#6c7e94;font-size:9pt;font-weight:700}#metricValue{font-size:17pt;font-weight:750;color:#145b9a}
QPushButton{background:#1769aa;color:white;border:0;border-radius:8px;padding:9px 15px;font-weight:600}
QPushButton:hover{background:#0e568f}QPushButton:disabled{background:#b8c6d6;color:#eee}
QLineEdit,QComboBox,QTextEdit{background:white;border:1px solid #d5dfeb;border-radius:8px;padding:8px}
QTableView,QTableWidget{background:white;alternate-background-color:#f7f9fc;border:1px solid #e1e8f0;gridline-color:#edf1f6;selection-background-color:#d8eaff}
QHeaderView::section{background:#eaf1f8;color:#244362;padding:8px;border:0;font-weight:700}
'''
if __name__=='__main__':
 app=QApplication(sys.argv);app.setFont(QFont('Segoe UI',10));app.setStyle('Fusion');win=Win();win.setStyleSheet(STYLE);win.show();sys.exit(app.exec())

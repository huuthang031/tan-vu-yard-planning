"""Runtime paths: writable data beside the executable, bundled assets separately."""
import sys
from pathlib import Path
if getattr(sys, 'frozen', False):
 ROOT=Path(sys.executable).resolve().parent
 RESOURCE_ROOT=Path(getattr(sys,'_MEIPASS',ROOT)).resolve()
else:
 ROOT=Path(__file__).resolve().parents[1]
 RESOURCE_ROOT=ROOT
CONFIG=ROOT/'data'/'yard_config.json'
WEEKLY=ROOT/'data'/'weekly_carrier_report.json'
BANNER=RESOURCE_ROOT/'header_banner.png'
EMAIL_CONFIG=ROOT/'data'/'email_config.json'
EMAIL_HISTORY=ROOT/'data'/'email_history.json'
if not BANNER.exists():
 for candidate in (ROOT/'header_banner.png',Path(__file__).resolve().parents[1]/'header_banner.png'):
  if candidate.exists():
   BANNER=candidate
   break

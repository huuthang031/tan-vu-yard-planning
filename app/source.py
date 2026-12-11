# -*- coding: utf-8 -*-
"""
SOURCE MIXIN – ĐỌC VÀ CHUẨN HÓA DỮ LIỆU TỒN BÃI

Luồng chính:
1. Lấy snapshot mới nhất đang active từ Supabase (hoặc nhận DataFrame truyền vào).
2. Chuẩn hóa tên các trường nghiệp vụ.
3. Kiểm tra các cột bắt buộc.
4. Tạo các cột nội bộ phục vụ thống kê.
5. Cập nhật giao diện và trang xuất dữ liệu.

Lưu ý:
- Việc tải JSON và chuyển JSON thành DataFrame nằm trong supabase_inventory.py.
- File này không tự lọc container theo hãng, kích cỡ hoặc trạng thái.
- Không loại bỏ dòng trùng; số dòng hiển thị là số bản ghi DataFrame nhận được.
"""

import os
from datetime import datetime

import pandas as pd
from PySide6.QtWidgets import QMessageBox

from supabase_inventory import get_yard_inventory, inventory_to_dataframe
from settings import savejson, teu
from paths import ROOT


class SourceMixin:
    """Các hàm nguồn dữ liệu dùng chung cho cửa sổ chính."""

    # Các trường chuẩn cần có để tool xử lý container.
    REQUIRED_COLUMNS = [
        "Container",
        "Hướng",
        "Vị trí trên bãi",
        "Kích cỡ",
        "F/E",
    ]

    # Tên trường thay thế có thể gặp trong các phiên bản snapshot khác nhau.
    FIELD_ALIASES = {
        "Vùng": [
            "Vùng", "Zone", "zone", "Yard Zone", "yard_zone",
            "Area", "area", "Region", "region", "Sector", "sector",
        ],
        "Loại Hàng": [
            "Loại Hàng", "Loại hàng", "Cargo", "cargo", "Cargo Type",
            "cargo_type", "Cargo Class", "cargo_class", "Cargo Code",
            "cargo_code", "cargos_GP", "Goods Type", "commodity",
        ],
        "Kích cỡ ISO": [
            "Kích cỡ ISO", "ISO", "iso", "ISO Type", "iso_type",
            "Container ISO",
        ],
        "Hãng khai thác": [
            "Hãng khai thác", "Carrier", "carrier", "Operator",
            "operator", "Opr", "opr",
        ],
    }

    # ------------------------------------------------------------------
    # NẠP VÀ CHUẨN HÓA DATAFRAME
    # ------------------------------------------------------------------
    def load(self, frame=None, silent=False):
        """
        Nạp dữ liệu vào self.df.

        frame:
            - Có DataFrame: dùng DataFrame được truyền vào.
            - None: gọi Supabase và tự chuyển snapshot sang DataFrame.
        silent:
            - True: không bật hộp thoại lỗi, phù hợp chế độ tự làm mới.
        """
        try:
            if frame is not None:
                # DataFrame đã tải sẵn; zone aggregates được giữ từ snapshot
                # ở load_supabase(), không ép thành các dòng container.
                data = frame.copy().fillna("")
            else:
                # Tải snapshot đầy đủ, giữ riêng vùng tổng hợp zones.
                snapshot = get_yard_inventory()
                self._zone_stats = snapshot.get("zones", []) if isinstance(snapshot, dict) else []
                self._snapshot_created_at = next((snapshot.get(k) for k in
                    ("created_at", "timestamp", "generated_at", "updated_at", "captured_at", "snapshot_at")
                    if isinstance(snapshot, dict) and snapshot.get(k)), "")
                if not isinstance(self._zone_stats, list):
                    self._zone_stats = []
                data = inventory_to_dataframe(snapshot).fillna("")

            # Làm sạch tên cột, tránh lỗi do khoảng trắng ở đầu/cuối.
            data.columns = [str(column).strip() for column in data.columns]

            # Bổ sung tên trường chuẩn từ các alias nếu trường chuẩn chưa có
            # hoặc đang tồn tại nhưng toàn bộ giá trị rỗng.
            for canonical, candidates in self.FIELD_ALIASES.items():
                canonical_missing = (
                    canonical not in data.columns
                    or data[canonical].astype(str).str.strip().eq("").all()
                )

                if canonical_missing:
                    source_column = next(
                        (
                            candidate
                            for candidate in candidates
                            if candidate in data.columns
                            and data[candidate].astype(str).str.strip().ne("").any()
                        ),
                        None,
                    )

                    if source_column is not None:
                        data[canonical] = data[source_column]

            # Báo lỗi rõ ràng nếu thiếu các trường cốt lõi.
            missing_columns = [
                column
                for column in self.REQUIRED_COLUMNS
                if column not in data.columns
            ]
            if missing_columns:
                raise ValueError(
                    "Dữ liệu thiếu cột bắt buộc: "
                    + ", ".join(missing_columns)
                )

            # Đảm bảo các trường dùng trong thống kê đều tồn tại.
            text_columns = [
                "Container", "Hướng", "Vị trí trên bãi", "Kích cỡ",
                "F/E", "Vùng", "Loại Hàng", "Kích cỡ ISO",
                "Hãng khai thác",
            ]

            for column in text_columns:
                if column not in data.columns:
                    data[column] = ""

                data[column] = (
                    data[column]
                    .astype(str)
                    .replace("nan", "")
                    .str.strip()
                )

            # Tạo các cột nội bộ chuẩn hóa, không ghi đè dữ liệu gốc.
            data["_pos"] = data["Vị trí trên bãi"].str.upper().str.strip()
            data["_zone"] = data["Vùng"].str.upper().str.strip()
            data["_fe"] = data["F/E"].str.upper().str.strip()
            data["_dir"] = data["Hướng"].str.lower().str.strip()

            # Quy đổi kích cỡ container sang TEU bằng hàm cấu hình của tool.
            data["_teu"] = data["Kích cỡ"].map(teu)

            # Chuẩn hóa loại hàng lạnh về mã RF.
            data["_cargo"] = data["Loại Hàng"].str.upper().str.strip()
            data["_cargo"] = data["_cargo"].replace({
                "REEFER": "RF",
                "REFRIGERATED": "RF",
                "COLD": "RF",
                "R": "RF",
            })

            # Một số snapshot biểu diễn reefer bằng cờ True/False.
            # Chỉ bổ sung RF nếu loại hàng hiện tại đang trống.
            reefer_flag_column = next(
                (
                    column
                    for column in [
                        "isRfBox", "is_rf_box", "Is Reefer",
                        "reefer", "is_reefer",
                    ]
                    if column in data.columns
                ),
                None,
            )

            if reefer_flag_column is not None:
                reefer_flag = (
                    data[reefer_flag_column]
                    .astype(str)
                    .str.lower()
                    .str.strip()
                    .isin(["1", "true", "yes", "y"])
                )
                cargo_empty = data["_cargo"].eq("")
                data.loc[cargo_empty & reefer_flag, "_cargo"] = "RF"

            data["_iso"] = data["Kích cỡ ISO"].str.upper().str.strip()
            data["_carrier"] = data["Hãng khai thác"].str.upper().str.strip()

            # Gán DataFrame đã chuẩn hóa vào đối tượng giao diện.
            self.df = data

            # Các chỉ số tổng quan: số record, TEU, import, export.
            # Lưu ý: số record không đồng nghĩa TEU.
            values = [
                len(data),
                int(data["_teu"].sum()),
                int(data["_dir"].eq("import").sum()),
                int(data["_dir"].eq("export").sum()),
            ]

            for label, value in zip(self.k, values):
                label.set(f"{value:,}")

            # Cập nhật trạng thái và các bảng thống kê liên quan.
            now_text = datetime.now().strftime("%d/%m/%Y %H:%M")
            self.dstatus.setText(
                f"Đã đọc {len(data):,} dòng từ Supabase · {now_text}"
            )
            self.pathlabel.setText(f"Supabase · {len(data):,} container")

            self.refreshstats()
            self.refreshmsk()

        except Exception as error:
            # Tự refresh thì tránh bật popup liên tục; vẫn cập nhật trạng thái.
            if not silent:
                QMessageBox.critical(self, "Lỗi đọc dữ liệu", str(error))
            self.dstatus.setText(str(error))

    # ------------------------------------------------------------------
    # LƯU THÔNG TIN KẾT NỐI SUPABASE
    # ------------------------------------------------------------------
    def _save_supabase_env(self):
        """Lưu URL, key và bucket vào .env, đồng thời cập nhật environment."""
        values = {
            "SUPABASE_URL": self.supabase_url.text().strip(),
            "SUPABASE_KEY": self.supabase_key.text().strip(),
            "SUPABASE_BUCKET": (
                self.supabase_bucket.text().strip() or "tos-snapshots"
            ),
        }

        env_path = ROOT / ".env"
        env_path.write_text(
            "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
            encoding="utf-8",
        )

        for key, value in values.items():
            os.environ[key] = value

    # ------------------------------------------------------------------
    # TỰ ĐỘNG LÀM MỚI
    # ------------------------------------------------------------------
    def _supabase_auto_refresh(self):
        """Callback được gọi bởi bộ hẹn giờ tự refresh."""
        self.load_supabase(silent=True)

    # ------------------------------------------------------------------
    # TẢI SNAPSHOT TỪ SUPABASE VÀ ĐƯA VÀO TOOL
    # ------------------------------------------------------------------
    def load_supabase(self, silent=False):
        """
        Lưu cấu hình, tải snapshot, kiểm tra cột, rồi nạp vào giao diện.
        Hàm này không tự lọc hay loại bỏ bản ghi container.
        """
        try:
            self._save_supabase_env()

            # Gọi API tải snapshot và ánh xạ thành DataFrame.
            snapshot = get_yard_inventory()
            self._zone_stats = snapshot.get("zones", []) if isinstance(snapshot, dict) else []
            if not isinstance(self._zone_stats, list):
                self._zone_stats = []
            frame = inventory_to_dataframe(snapshot).fillna("")

            if frame.empty:
                raise ValueError(
                    "Snapshot Supabase không có bản ghi container hợp lệ."
                )

            # Kiểm tra schema sau khi chuyển đổi JSON -> DataFrame.
            missing_columns = [
                column
                for column in self.REQUIRED_COLUMNS
                if column not in frame.columns
            ]
            if missing_columns:
                raise ValueError(
                    "Thiếu trường bắt buộc sau ánh xạ: "
                    + ", ".join(missing_columns)
                    + "; các trường nhận được: "
                    + ", ".join(map(str, frame.columns))
                )

            # Bổ sung tên tàu/cảng dỡ theo trường nguồn tương đương nếu có.
            if "Lịch trình tàu" not in frame.columns:
                frame["Lịch trình tàu"] = frame.get("Tên tàu", "")

            if "Cảng Dỡ" not in frame.columns:
                frame["Cảng Dỡ"] = frame.get("Cảng dỡ", "")

            # Lưu chế độ nguồn và thông tin Supabase vào cấu hình ứng dụng.
            self.cfg.update({
                "source_mode": "supabase",
                "supabase_url": self.supabase_url.text().strip(),
                "supabase_bucket": (
                    self.supabase_bucket.text().strip() or "tos-snapshots"
                ),
            })
            savejson(self.config_path, self.cfg)

            # Nạp DataFrame đã tải; tránh gọi Supabase lần thứ hai.
            self.load(frame=frame, silent=silent)

            # Ghi nhận thời điểm đồng bộ thành công và cập nhật các nhãn trạng thái.
            sync_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            self._last_sync_success_text = f"Lần đồng bộ thành công: {sync_time}"
            self.dstatus.setText(
                f"Supabase · {len(frame):,} container · đồng bộ thành công {sync_time}"
            )
            self.pathlabel.setText(
                f"Supabase · {len(frame):,} container · tự làm mới 5 phút"
            )
            for label_name in ("sync_status_label", "sync_status_detail", "sync_status_source"):
                status_label = getattr(self, label_name, None)
                if status_label is not None:
                    status_label.setText(self._last_sync_success_text)

            # Chuyển cùng dữ liệu sang trang xuất nếu trang đã được khởi tạo.
            if self.export_page is not None:
                self.export_page.set_yard_dataframe(frame)

        except Exception as error:
            error_time = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            status_text = f"Đồng bộ thất bại lúc {error_time}: {error}"
            if not silent:
                QMessageBox.critical(self, "Lỗi Supabase", str(error))
            self.dstatus.setText(status_text)
            for label_name in ("sync_status_label", "sync_status_detail", "sync_status_source"):
                status_label = getattr(self, label_name, None)
                if status_label is not None:
                    last_success = getattr(self, "_last_sync_success_text", "Chưa có lần đồng bộ thành công")
                    status_label.setText(f"{status_text} · {last_success}")

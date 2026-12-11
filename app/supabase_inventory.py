import os, json, gzip, urllib.parse
from pathlib import Path
import requests
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=True)
except Exception:
    pass

def get_yard_inventory():
    url=os.getenv("SUPABASE_URL","").strip().rstrip("/")
    key=os.getenv("SUPABASE_KEY","").strip()
    bucket=os.getenv("SUPABASE_BUCKET","tos-snapshots").strip()
    if not url or not key:
        raise RuntimeError("Chưa cấu hình SUPABASE_URL và SUPABASE_KEY trong file .env đặt cạnh thư mục tool.")
    headers={"apikey":key,"Authorization":f"Bearer {key}"}
    response=requests.get(url+"/rest/v1/tos_snapshots",headers=headers,
        params={"select":"storage_path,created_at,row_count","snapshot_type":"eq.yard",
                "is_active":"eq.true","order":"created_at.desc","limit":"1"},timeout=30)
    response.raise_for_status()
    metadata=response.json()
    if not metadata: raise RuntimeError("Không tìm thấy snapshot tồn bãi active trong Supabase.")
    path=str(metadata[0]["storage_path"])
    encoded=urllib.parse.quote(path.lstrip("/"),safe="/")
    r=requests.get(f"{url}/storage/v1/object/{bucket}/{encoded}",headers=headers,timeout=60)
    r.raise_for_status()
    raw=r.content
    if raw[:2]==b"\x1f\x8b" or path.lower().endswith(".gz"): raw=gzip.decompress(raw)
    return json.loads(raw.decode("utf-8-sig"))

def _flatten(x):
    if isinstance(x,dict):
        out={}
        for k,v in x.items():
            if isinstance(v,dict):
                for kk,vv in v.items(): out[f"{k}_{kk}"]=vv
            else: out[k]=v
        return out
    return {}

def inventory_to_dataframe(inventory):
    import pandas as pd

    # Chuẩn hóa cấu trúc snapshot, không chọn nhầm danh sách rỗng.
    if isinstance(inventory, list):
        records = inventory
    elif isinstance(inventory, dict):
        records = None
        for key in ("slots", "containers", "items", "data", "records", "rows"):
            value = inventory.get(key)
            if isinstance(value, list) and value:
                records = value
                break
        if records is None:
            # Một số snapshot nhóm theo vùng/block; giữ lại mọi bản ghi dạng dict.
            records = []
            for key, value in inventory.items():
                if isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict):
                            item = dict(item)
                            item.setdefault("_snapshot_group", key)
                            records.append(item)
        zones = inventory.get("zones", [])
        if isinstance(zones, list) and zones:
            zone_map = {}
            for z in zones:
                if not isinstance(z, dict):
                    continue
                zid = str(z.get("id", z.get("name", z.get("code", "")))).strip()
                if zid:
                    zone_map[zid] = z
            enriched = []
            for rec in records:
                if not isinstance(rec, dict):
                    enriched.append(rec)
                    continue
                r = dict(rec)
                zid = str(r.get("zone_id", r.get("zone", r.get("area_id", "")))).strip()
                z = zone_map.get(zid, {})
                # Bổ sung thuộc tính vùng theo khóa phụ, tránh ghi đè dữ liệu bản ghi.
                for k, v in z.items():
                    r.setdefault(k, v)
                    r.setdefault(f"zone_meta_{k}", v)
                enriched.append(r)
            records = enriched
    else:
        records = []

    def flatten_all(obj, prefix=""):
        """Làm phẳng dữ liệu dict lồng nhau và giữ nguyên danh sách dưới dạng JSON."""
        out = {}
        if not isinstance(obj, dict):
            return {"raw_record": json.dumps(obj, ensure_ascii=False, default=str)}
        for key, value in obj.items():
            name = f"{prefix}_{key}" if prefix else str(key)
            if isinstance(value, dict):
                nested = flatten_all(value, name)
                out.update(nested)
            elif isinstance(value, (list, tuple)):
                out[name] = json.dumps(value, ensure_ascii=False, default=str)
                # Tách thêm phần tử dict theo chỉ số để không bỏ sót dữ liệu.
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        out.update(flatten_all(item, f"{name}_{i}"))
            else:
                out[name] = value
        return out

    rows = [flatten_all(r) for r in records]
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).fillna("")

    # So khớp tên cột không phân biệt hoa thường, dấu, khoảng trắng, gạch nối.
    import re, unicodedata
    def norm_name(value):
        text = unicodedata.normalize("NFKD", str(value))
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        return re.sub(r"[^a-z0-9]", "", text.lower())

    def find(*names):
        normalized = {norm_name(c): c for c in df.columns}
        for name in names:
            if norm_name(name) in normalized:
                return normalized[norm_name(name)]
        return None

    def assign(target, *names):
        col = find(*names)
        if col is not None and (target not in df.columns or df[target].astype(str).str.strip().eq("").all()):
            df[target] = df[col]

    # Chuẩn hóa mã container từ các tên trường thường gặp trong snapshot.
    # Trường "id" chỉ được dùng làm phương án cuối nếu chưa tìm thấy mã container,
    # vì id có thể là khóa bản ghi chứ không phải số container.
    container_col = find("container", "containerno", "container_number", "cntr", "cntrno", "cntr_id", "container_id")
    if container_col is None:
        container_col = find("id")
    if container_col is not None:
        df["Container"] = df[container_col].astype(str).str.strip()
    else:
        df["Container"] = ""

    # Đồng bộ các alias thường dùng trong dữ liệu TOS.
    assign("Container", "container", "containerno", "container_number", "cntr", "cntrno", "cntr_id", "container_id")
    # Mapping alias dữ liệu TOS; giữ nguyên các cột nguồn trong DataFrame.
    assign("Hướng", "direction", "move_type", "import_export", "inout", "traffic", "huong", "dir")
    assign("Hãng", "operator", "opr", "line", "shipping_line")
    assign("Kích cỡ", "size", "length", "container_size", "iso_size", "sizetype", "sz", "iso")
    # Chuẩn hóa tên tàu riêng với số chuyến; giao diện sơ đồ dùng
    # "Lịch trình tàu" làm nhãn tàu nên tuyệt đối không gán voyage vào đây.
    assign("Tên tàu", "vessel", "ship", "vessel_name", "ship_name", "vsl")
    assign("Lịch trình tàu", "Tên tàu", "vessel", "ship", "vessel_name", "ship_name", "vsl")
    assign("Chuyến", "voyage", "voy", "voyage_no", "voyage_number")
    assign("Trạng thái", "status", "st")
    assign("F/E", "fe", "full_empty", "full_empty_flag", "container_status")

    # Chuẩn hóa vị trí: ghép pos-block và zone thành pos thống nhất.
    # Giữ nguyên cột nguồn; pos chuẩn ưu tiên dạng ZONE-POSBLOCK khi có cả hai.
    pos_block_col = find("pos-block", "pos_block", "posblock", "block_pos")
    zone_col = find("zone")
    if pos_block_col is not None:
        pos_block = df[pos_block_col].astype("string").fillna("").str.strip()
    else:
        # Tương thích snapshot cũ vốn lưu tọa độ trong cột pos.
        pos_block = df[find("pos")].astype("string").fillna("").str.strip() if find("pos") is not None else pd.Series([""] * len(df), index=df.index, dtype="string")
    zone = df[zone_col].astype("string").fillna("").str.strip() if zone_col is not None else pd.Series([""] * len(df), index=df.index, dtype="string")

    df["pos-block gốc"] = pos_block
    df["zone gốc"] = zone

    pos_block_clean = pos_block.replace({"nan": "", "None": ""})
    zone_clean = zone.replace({"nan": "", "None": ""})
    both = pos_block_clean.ne("") & zone_clean.ne("")
    df["pos"] = pos_block_clean
    df.loc[both, "pos"] = zone_clean[both] + "-" + pos_block_clean[both]
    df.loc[pos_block_clean.eq("") & zone_clean.ne(""), "pos"] = zone_clean[pos_block_clean.eq("") & zone_clean.ne("")]

    # Alias phục vụ các phần code hiện hữu vốn đọc cột vị trí trên bãi.
    df["Vị trí gốc"] = df["pos"]
    df["Vị trí trên bãi"] = df["pos"]
    df["Vùng"] = zone_clean

    assign("Loại Hàng", "cargo", "cargo_type", "cargo_class", "cargo_code", "cargos_GP", "goods_type", "commodity")
    if df.get("Loại Hàng", pd.Series([""] * len(df))).astype(str).str.strip().eq("").all():
        rf = find("isRfBox", "is_rf_box", "reefer", "is_reefer")
        if rf is not None:
            df["Loại Hàng"] = df[rf].astype(str).str.lower().isin(["1", "true", "yes", "y"]).map({True: "RF", False: ""})

    # Điền các trường tổng hợp còn thiếu từ alias, không thay thế dữ liệu đã có.
    assign("Kích cỡ", "size", "length", "container_size", "iso_size", "sizetype", "sz", "iso", "c20", "c40")
    assign("F/E", "fe", "full_empty", "full_empty_flag", "container_status")
    assign("Tên tàu", "vessel", "ship", "vessel_name", "ship_name", "vsl")
    # Không ánh xạ voyage vào trường tên tàu/lịch trình tàu.
    assign("Cảng Dỡ", "pod", "discharge_port", "destination", "port_of_discharge", "fpod")
    assign("Cảng dỡ", "pod", "discharge_port", "destination", "port_of_discharge", "fpod")
    assign("Trọng lượng", "weight", "gross_weight", "weight_kg", "wt")

    # Chuẩn hóa hướng và F/E khi nhận diện được; các cột gốc vẫn được giữ.
    if "Hướng" in df.columns:
        raw = df["Hướng"].astype(str).str.strip()
        normalized = raw.str.lower()
        df["Hướng"] = normalized.replace({
            "i": "import", "imp": "import", "nhap": "import", "in": "import",
            "o": "export", "exp": "export", "xuat": "export", "out": "export",
            "true": "export", "1": "export"
        })
    if "F/E" in df.columns:
        df["F/E"] = df["F/E"].astype(str).str.upper().replace({
            "FULL": "F", "EMPTY": "E", "E": "E", "F": "F", "1": "F", "0": "E"
        })
    if "Loại Hàng" in df.columns:
        cargo = df["Loại Hàng"].astype(str).str.strip().str.upper()
        df["Loại Hàng"] = cargo.replace({
            "REEFER": "RF", "REFRIGERATED": "RF", "R": "RF", "COLD": "RF", "冷藏": "RF"
        })
    return df


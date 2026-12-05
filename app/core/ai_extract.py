"""Harness trích xuất thông tin 6 rõ từ văn bản chỉ đạo bằng Hermes Agent (HTTP / CLI)
kèm bộ phân tích quy tắc tiếng Việt làm dự phòng khi chưa cấu hình Hermes."""

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import date

from django.conf import settings
from django.utils import timezone

from .models import CanBo, LoaiVanBan, VanBan

MAX_TEXT_CHARS = 12000


def _local_tag(el):
    return el.tag.rsplit("}", 1)[-1]


def _docx_text(fh):
    try:
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError):
        return ""

    lines = []
    for el in root.iter():
        if _local_tag(el) == "p":
            parts = []
            for node in el.iter():
                tag = _local_tag(node)
                if tag == "t" and node.text:
                    parts.append(node.text)
                elif tag == "tab":
                    parts.append(" ")
                elif tag == "br":
                    parts.append("\n")
            line = "".join(parts).strip()
            if line:
                lines.append(line)
    return "\n".join(lines)


def _pdf_text(fh):
    """Đọc văn bản từ PDF: ưu tiên pypdf, tiếp đến pdftotext, cuối cùng giải nén stream cơ bản."""
    fh.seek(0)
    data = fh.read()

    # 1. Thử pypdf nếu môi trường có cài
    try:
        import io
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        txt = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
        if txt:
            return txt
    except Exception:
        pass

    # 2. Thử pdftotext (poppler) nếu có trên máy chủ
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(data)
                tmp_path = tmp.name
            res = subprocess.run(
                [pdftotext, tmp_path, "-"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    # 3. Bộ tách text stream thuần Python cho PDF không mã hoá đơn giản
    chunks = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        raw = match.group(1)
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
        for txt_match in re.finditer(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", raw):
            try:
                s = txt_match.group(1).decode("utf-8", errors="ignore")
            except Exception:
                continue
            s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\").strip()
            if s:
                chunks.append(s)
    return "\n".join(chunks).strip()


def trich_xuat_van_ban_tho(fh, filename):
    ext = os.path.splitext(filename)[1].lower()
    if ext == ".docx":
        return _docx_text(fh)
    if ext == ".pdf":
        return _pdf_text(fh)
    if ext in {".txt", ".md", ".csv"}:
        fh.seek(0)
        return fh.read().decode("utf-8", errors="replace").strip()
    return ""


def _parse_date_str(val):
    if not val:
        return ""
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ""
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return ""
    return ""


def _build_prompt(text, filename, yeu_cau, ds_can_bo):
    can_bo_lines = [
        f"- id={cb.pk} | ho_ten={cb.ho_ten} | chuc_vu={cb.chuc_vu or '-'} | don_vi={cb.don_vi or '-'}"
        for cb in ds_can_bo
    ]
    can_bo_block = "\n".join(can_bo_lines) if can_bo_lines else "(Chưa có cán bộ trong danh bạ)"
    loai_choices = ", ".join(f"{k} ({v})" for k, v in LoaiVanBan.choices)
    today_str = timezone.localdate().isoformat()
    doc_body = (text or "").strip()[:MAX_TEXT_CHARS]
    if not doc_body:
        doc_body = f"(Không trích xuất được nội dung văn bản từ tệp: {filename}. Hãy suy luận tối thiểu từ tên tệp và yêu cầu bổ sung.)"

    return f"""Bạn là trợ lý nghiệp vụ quản lý văn bản & nhiệm vụ theo nguyên tắc 6 rõ.
Hôm nay là ngày {today_str}.
Hãy đọc văn bản chỉ đạo dưới đây và trả về DUY NHẤT một đối tượng JSON hợp lệ (không giải thích thêm, không markdown) theo đúng cấu trúc:
{{
  "van_ban": {{
    "so_ky_hieu": "",
    "ngay_ban_hanh": "YYYY-MM-DD hoặc chuỗi rỗng",
    "loai": "một trong: {loai_choices}",
    "chieu": "den | di | noi_bo",
    "co_quan_ban_hanh": "",
    "trich_yeu": ""
  }},
  "nhiem_vu": {{
    "tieu_de": "Tên ngắn gọn của nhiệm vụ (<= 200 ký tự)",
    "noi_dung": "Nội dung, yêu cầu chi tiết cần thực hiện",
    "pham_vi": "Phạm vi thực hiện nếu có",
    "nguon_giao_viec": "",
    "chu_tri_id": null,
    "chu_tri_ten": "",
    "phoi_hop_ids": [],
    "don_vi": "Đơn vị chịu trách nhiệm chính",
    "han_hoan_thanh": "YYYY-MM-DD hoặc chuỗi rỗng",
    "uu_tien": 2,
    "nguoi_giao_id": null,
    "nguoi_duyet_id": null,
    "quyen_quyet_dinh": "",
    "dau_ra": [
      {{"loai_van_ban": "BC", "mo_ta": "Mô tả sản phẩm/văn bản kết quả yêu cầu", "tieu_chi": "Tiêu chí đạt"}}
    ]
  }}
}}

Quy tắc:
- uu_tien: 1 (Thấp), 2 (Bình thường), 3 (Cao), 4 (Khẩn).
- Nếu nhận diện được cán bộ khớp với danh bạ bên dưới thì điền đúng id vào chu_tri_id, phoi_hop_ids, nguoi_giao_id, nguoi_duyet_id. Không đưa chu_tri_id vào phoi_hop_ids.
- Mọi ngày tháng chuẩn định dạng YYYY-MM-DD.
- Luôn tạo ít nhất 1 mục trong dau_ra nếu văn bản có yêu cầu báo cáo/kế hoạch/tờ trình/kết quả.

Danh bạ cán bộ hiện có:
{can_bo_block}

Tên tệp văn bản chỉ đạo: {filename}
Yêu cầu bổ sung của người dùng: {yeu_cau or "(Không có)"}

Nội dung văn bản chỉ đạo:
{doc_body}
"""


def _extract_json_from_text(raw_text):
    if not raw_text:
        return None
    s = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", s, re.S)
    if fence:
        s = fence.group(1)
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start != -1 and end != -1 and end > start:
            s = s[start : end + 1]
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _goi_hermes_http(prompt):
    url = getattr(settings, "HERMES_API_URL", "").strip()
    if not url:
        return None, "Chưa cấu hình HERMES_API_URL"
    model = getattr(settings, "HERMES_MODEL", "hermes") or "hermes"
    api_key = getattr(settings, "HERMES_API_KEY", "").strip()
    timeout = getattr(settings, "HERMES_TIMEOUT", 60)

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Chỉ trả về JSON hợp lệ theo schema được yêu cầu."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return None, f"Không gọi được Hermes HTTP ({exc})"

    content = ""
    if isinstance(body, dict):
        choices = body.get("choices")
        if isinstance(choices, list) and choices:
            msg = choices[0].get("message") or {}
            content = msg.get("content") or choices[0].get("text") or ""
        elif isinstance(body.get("response"), str):
            content = body["response"]
        elif isinstance(body.get("output"), str):
            content = body["output"]

    parsed = _extract_json_from_text(content)
    if not parsed:
        return None, "Hermes HTTP trả về nội dung không phải JSON hợp lệ"
    return parsed, None


def _goi_hermes_cli(prompt):
    cmd_str = getattr(settings, "HERMES_CLI_CMD", "hermes chat -q").strip()
    if not cmd_str:
        return None, "Chưa cấu hình HERMES_CLI_CMD"
    parts = shlex.split(cmd_str)
    if not parts or not shutil.which(parts[0]):
        return None, f"Không tìm thấy lệnh Hermes CLI ({parts[0] if parts else ''})"
    timeout = getattr(settings, "HERMES_TIMEOUT", 60)

    try:
        res = subprocess.run(
            parts + [prompt],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"Lỗi khi chạy Hermes CLI ({exc})"

    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()[:200]
        return None, f"Hermes CLI thoát mã {res.returncode}: {err}"

    parsed = _extract_json_from_text(res.stdout)
    if not parsed:
        return None, "Hermes CLI trả về nội dung không phải JSON hợp lệ"
    return parsed, None


def _tim_can_bo_theo_ten(ten, ds_can_bo):
    if not ten:
        return None
    q = ten.strip().lower()
    for cb in ds_can_bo:
        if cb.ho_ten.strip().lower() == q:
            return cb
    for cb in ds_can_bo:
        if q in cb.ho_ten.strip().lower() or cb.ho_ten.strip().lower() in q:
            return cb
    return None


def _trich_xuat_quy_tac(text, filename, yeu_cau, ds_can_bo):
    """Phân tích dự phòng theo mẫu văn bản hành chính Việt Nam khi chưa cấu hình Hermes."""
    combined = "\n".join(x for x in (text, yeu_cau) if x).strip()
    lower = combined.lower()
    stem = os.path.splitext(os.path.basename(filename))[0].replace("_", " ").replace("-", " ").strip()

    # Số, ký hiệu
    so_kh = ""
    m_so = re.search(r"(?:Số|Số\s*,\s*ký\s*hiệu)\s*[:.]?\s*([0-9A-Za-zÀ-ỹ./_-]{2,40})", combined, re.I)
    if m_so:
        so_kh = m_so.group(1).strip(" .;,")

    # Ngày ban hành
    ngay_bh = ""
    m_ngay = re.search(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", combined, re.I)
    if m_ngay:
        ngay_bh = _parse_date_str(f"{m_ngay.group(1)}/{m_ngay.group(2)}/{m_ngay.group(3)}")

    # Loại văn bản
    loai = LoaiVanBan.CONG_VAN
    loai_map = [
        ("quyết định", LoaiVanBan.QUYET_DINH),
        ("kế hoạch", LoaiVanBan.KE_HOACH),
        ("chỉ thị", LoaiVanBan.CHI_THI),
        ("thông báo", LoaiVanBan.THONG_BAO),
        ("tờ trình", LoaiVanBan.TO_TRINH),
        ("báo cáo", LoaiVanBan.BAO_CAO),
        ("biên bản", LoaiVanBan.BIEN_BAN),
    ]
    for kw, code in loai_map:
        if kw in lower:
            loai = code
            break

    # Trích yếu
    trich_yeu = ""
    m_vv = re.search(r"(?:V/v|Về việc|Trích yếu)\s*[:.]?\s*(.+)", combined, re.I)
    if m_vv:
        trich_yeu = m_vv.group(1).strip()[:300]
    else:
        first_lines = [ln.strip() for ln in combined.splitlines() if len(ln.strip()) >= 8]
        trich_yeu = (first_lines[0] if first_lines else stem or "Văn bản chỉ đạo")[:300]

    # Hạn hoàn thành
    han = ""
    m_han = re.search(
        r"(?:trước ngày|chậm nhất(?:\s+ngày)?|hạn(?:\s+hoàn\s+thành)?|thời\s+hạn)\s*[:.]?\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{4})",
        combined,
        re.I,
    )
    if m_han:
        han = _parse_date_str(m_han.group(1))

    # Mức ưu tiên
    uu_tien = 2
    if any(k in lower for k in ("hỏa tốc", "hoả tốc", "thượng khẩn", "khẩn")):
        uu_tien = 4
    elif any(k in lower for k in ("gấp", "ưu tiên cao", "khẩn trương")):
        uu_tien = 3

    # Khớp cán bộ và đơn vị
    chu_tri_id = None
    don_vi = ""
    for cb in ds_can_bo:
        if cb.ho_ten and cb.ho_ten.lower() in lower:
            chu_tri_id = cb.pk
            if cb.don_vi:
                don_vi = cb.don_vi
            break
    if not don_vi:
        for cb in ds_can_bo:
            if cb.don_vi and cb.don_vi.lower() in lower:
                don_vi = cb.don_vi
                break

    # Đầu ra gợi ý
    dr_loai = LoaiVanBan.BAO_CAO
    dr_mo_ta = f"Báo cáo kết quả thực hiện {so_kh}".strip() if so_kh else "Báo cáo kết quả thực hiện"
    if "kế hoạch" in lower and "xây dựng kế hoạch" in lower:
        dr_loai = LoaiVanBan.KE_HOACH
        dr_mo_ta = "Dự thảo kế hoạch triển khai"
    elif "tờ trình" in lower:
        dr_loai = LoaiVanBan.TO_TRINH
        dr_mo_ta = "Tờ trình đề xuất phương án"

    noi_dung = (text or yeu_cau or trich_yeu).strip()[:1500]
    return {
        "van_ban": {
            "so_ky_hieu": so_kh,
            "ngay_ban_hanh": ngay_bh,
            "loai": loai,
            "chieu": VanBan.Chieu.DEN,
            "co_quan_ban_hanh": "",
            "trich_yeu": trich_yeu,
        },
        "nhiem_vu": {
            "tieu_de": trich_yeu[:200],
            "noi_dung": noi_dung,
            "pham_vi": "",
            "nguon_giao_viec": "",
            "chu_tri_id": chu_tri_id,
            "phoi_hop_ids": [],
            "don_vi": don_vi,
            "han_hoan_thanh": han,
            "uu_tien": uu_tien,
            "nguoi_giao_id": None,
            "nguoi_duyet_id": None,
            "quyen_quyet_dinh": "",
            "dau_ra": [{"loai_van_ban": dr_loai, "mo_ta": dr_mo_ta, "tieu_chi": ""}],
        },
    }


def chuan_hoa_ket_qua(raw, filename, ds_can_bo):
    """Chuẩn hoá và kiểm tra ràng buộc 6 rõ trên kết quả JSON từ Hermes/LLM."""
    valid_loai = set(LoaiVanBan.values)
    valid_chieu = set(VanBan.Chieu.values)
    cb_by_id = {cb.pk: cb for cb in ds_can_bo}

    vb_raw = raw.get("van_ban") if isinstance(raw.get("van_ban"), dict) else {}
    nv_raw = raw.get("nhiem_vu") if isinstance(raw.get("nhiem_vu"), dict) else {}

    stem = os.path.splitext(os.path.basename(filename))[0].replace("_", " ").replace("-", " ").strip()
    vb_loai = vb_raw.get("loai") if vb_raw.get("loai") in valid_loai else LoaiVanBan.CONG_VAN
    vb_chieu = vb_raw.get("chieu") if vb_raw.get("chieu") in valid_chieu else VanBan.Chieu.DEN
    vb_trich_yeu = str(vb_raw.get("trich_yeu") or nv_raw.get("tieu_de") or stem or "Văn bản chỉ đạo").strip()

    def _resolve_cb_id(id_val, name_val=""):
        try:
            pk = int(id_val) if id_val not in (None, "") else None
        except (TypeError, ValueError):
            pk = None
        if pk in cb_by_id:
            return pk
        cb = _tim_can_bo_theo_ten(name_val, ds_can_bo)
        return cb.pk if cb else None

    chu_tri_id = _resolve_cb_id(nv_raw.get("chu_tri_id"), nv_raw.get("chu_tri_ten", ""))
    nguoi_giao_id = _resolve_cb_id(nv_raw.get("nguoi_giao_id"), nv_raw.get("nguoi_giao_ten", ""))
    nguoi_duyet_id = _resolve_cb_id(nv_raw.get("nguoi_duyet_id"), nv_raw.get("nguoi_duyet_ten", ""))

    phoi_hop_ids = []
    raw_ph = nv_raw.get("phoi_hop_ids")
    if isinstance(raw_ph, list):
        for item in raw_ph:
            pk = _resolve_cb_id(item)
            if pk and pk != chu_tri_id and pk not in phoi_hop_ids:
                phoi_hop_ids.append(pk)

    don_vi = str(nv_raw.get("don_vi") or "").strip()[:200]
    if not don_vi and chu_tri_id and cb_by_id[chu_tri_id].don_vi:
        don_vi = cb_by_id[chu_tri_id].don_vi

    try:
        uu_tien = int(nv_raw.get("uu_tien", 2))
    except (TypeError, ValueError):
        uu_tien = 2
    if uu_tien not in (1, 2, 3, 4):
        uu_tien = 2

    dau_ra = []
    if isinstance(nv_raw.get("dau_ra"), list):
        for item in nv_raw["dau_ra"]:
            if not isinstance(item, dict):
                continue
            mo_ta = str(item.get("mo_ta") or "").strip()[:300]
            if not mo_ta:
                continue
            loai_dr = item.get("loai_van_ban") if item.get("loai_van_ban") in valid_loai else LoaiVanBan.BAO_CAO
            tieu_chi = str(item.get("tieu_chi") or "").strip()
            dau_ra.append({"loai_van_ban": loai_dr, "mo_ta": mo_ta, "tieu_chi": tieu_chi})

    return {
        "van_ban": {
            "so_ky_hieu": str(vb_raw.get("so_ky_hieu") or "").strip()[:100],
            "ngay_ban_hanh": _parse_date_str(vb_raw.get("ngay_ban_hanh")),
            "loai": vb_loai,
            "chieu": vb_chieu,
            "co_quan_ban_hanh": str(vb_raw.get("co_quan_ban_hanh") or "").strip()[:255],
            "trich_yeu": vb_trich_yeu,
        },
        "nhiem_vu": {
            "tieu_de": str(nv_raw.get("tieu_de") or vb_trich_yeu).strip()[:300],
            "noi_dung": str(nv_raw.get("noi_dung") or "").strip(),
            "pham_vi": str(nv_raw.get("pham_vi") or "").strip(),
            "nguon_giao_viec": str(nv_raw.get("nguon_giao_viec") or "").strip()[:300],
            "chu_tri_id": chu_tri_id,
            "phoi_hop_ids": phoi_hop_ids,
            "don_vi": don_vi,
            "han_hoan_thanh": _parse_date_str(nv_raw.get("han_hoan_thanh")),
            "uu_tien": uu_tien,
            "nguoi_giao_id": nguoi_giao_id,
            "nguoi_duyet_id": nguoi_duyet_id,
            "quyen_quyet_dinh": str(nv_raw.get("quyen_quyet_dinh") or "").strip(),
            "dau_ra": dau_ra,
        },
    }


def trich_xuat_nhiem_vu_tu_tep(uploaded_file, yeu_cau=""):
    """Chạy Harness trích xuất: đọc tệp -> gọi Hermes HTTP/CLI (hoặc phân tích cục bộ) -> chuẩn hoá 6 rõ."""
    ds_can_bo = list(CanBo.objects.filter(con_cong_tac=True))
    filename = os.path.basename(uploaded_file.name)
    text = trich_xuat_van_ban_tho(uploaded_file, filename)
    uploaded_file.seek(0)

    mode = getattr(settings, "HERMES_MODE", "auto").strip().lower()
    prompt = _build_prompt(text, filename, yeu_cau, ds_can_bo)

    raw = None
    engine = ""
    warnings = []

    if mode in ("http", "auto") and getattr(settings, "HERMES_API_URL", "").strip():
        raw, err = _goi_hermes_http(prompt)
        if raw is not None:
            engine = f"Hermes HTTP ({getattr(settings, 'HERMES_MODEL', 'hermes')})"
        elif err:
            warnings.append(err)

    if raw is None and mode in ("cli", "auto"):
        cmd_str = getattr(settings, "HERMES_CLI_CMD", "hermes chat -q").strip()
        parts = shlex.split(cmd_str) if cmd_str else []
        if parts and (mode == "cli" or shutil.which(parts[0])):
            raw, err = _goi_hermes_cli(prompt)
            if raw is not None:
                engine = "Hermes CLI"
            elif err:
                warnings.append(err)

    if raw is None:
        raw = _trich_xuat_quy_tac(text, filename, yeu_cau, ds_can_bo)
        engine = "Phân tích cục bộ (chưa cấu hình Hermes)"
        if not text:
            warnings.append(
                "Chưa đọc được chữ từ tệp (có thể là PDF scan hoặc ảnh). "
                "Cấu hình HERMES_API_URL hoặc HERMES_CLI_CMD để trích xuất sâu hơn."
            )

    data = chuan_hoa_ket_qua(raw, filename, ds_can_bo)
    return {
        "engine": engine,
        "warning": "; ".join(warnings),
        "van_ban": data["van_ban"],
        "nhiem_vu": data["nhiem_vu"],
    }

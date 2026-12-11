"""Harness trích xuất thông tin 6 rõ từ văn bản chỉ đạo.

Hỗ trợ gọi trực tiếp API LLM (Google Gemini, OpenAI, Anthropic Claude, OpenRouter,
DeepSeek, Groq, Ollama/vLLM/OpenAI-compatible), Hermes Agent (HTTP/CLI) theo .env,
và bộ phân tích quy tắc tiếng Việt làm dự phòng.
"""

import base64
import calendar
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import date

from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone

from .models import CanBo, CauHinhLLM, LoaiVanBan, VanBan

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 24000
# Linux giới hạn ~128 KB cho một đối số dòng lệnh; chừa chỗ cho phần còn lại của lệnh.
MAX_PROMPT_CLI_BYTES = 100_000
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
TEXT_EXTS = {".txt", ".md", ".csv"}
IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

THONG_TIN_NHA_CUNG_CAP = {
    "gemini": {
        "label": "Google Gemini API",
        "protocol": "gemini",
        "default_url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
        "supports_image": True,
        "supports_pdf": True,
        "requires_url": False,
        "requires_key": True,
        "hint": "Hỗ trợ gửi trực tiếp toàn bộ tệp PDF và ảnh văn bản.",
    },
    "openai": {
        "label": "OpenAI API",
        "protocol": "openai",
        "default_url": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "o4-mini"],
        "supports_image": True,
        "supports_pdf": True,
        "requires_url": False,
        "requires_key": True,
        "hint": "Gửi trực tiếp toàn bộ tệp PDF (Chat Completions file) và ảnh chụp văn bản.",
    },
    "anthropic": {
        "label": "Anthropic Claude API",
        "protocol": "anthropic",
        "default_url": "https://api.anthropic.com/v1/messages",
        "default_model": "claude-sonnet-4-20250514",
        "models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest", "claude-3-7-sonnet-latest"],
        "supports_image": True,
        "supports_pdf": True,
        "requires_url": False,
        "requires_key": True,
        "hint": "Hỗ trợ đọc trực tiếp toàn bộ tệp PDF và ảnh chất lượng cao.",
    },
    "openrouter": {
        "label": "OpenRouter",
        "protocol": "openai",
        "default_url": "https://openrouter.ai/api/v1/chat/completions",
        "default_model": "google/gemini-2.5-flash",
        "models": [
            "google/gemini-2.5-flash",
            "openai/gpt-4o-mini",
            "anthropic/claude-sonnet-4",
            "deepseek/deepseek-chat-v3-0324",
        ],
        "supports_image": True,
        "supports_pdf": True,
        "requires_url": False,
        "requires_key": True,
        "hint": "Hỗ trợ gửi trực tiếp tệp PDF và dùng chung nhiều model qua OpenRouter.",
    },
    "deepseek": {
        "label": "DeepSeek API",
        "protocol": "openai",
        "default_url": "https://api.deepseek.com/chat/completions",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "supports_image": False,
        "supports_pdf": False,
        "requires_url": False,
        "requires_key": True,
        "hint": "Chi phí thấp, xử lý tiếng Việt và văn bản hành chính tốt.",
    },
    "groq": {
        "label": "Groq Cloud",
        "protocol": "openai",
        "default_url": "https://api.groq.com/openai/v1/chat/completions",
        "default_model": "llama-3.3-70b-versatile",
        "models": ["llama-3.3-70b-versatile", "meta-llama/llama-4-scout-17b-16e-instruct"],
        "supports_image": True,
        "supports_pdf": False,
        "requires_url": False,
        "requires_key": True,
        "hint": "Tốc độ phản hồi rất nhanh.",
    },
    "custom": {
        "label": "Tuỳ chỉnh (OpenAI-compatible / Ollama / vLLM)",
        "protocol": "openai",
        "default_url": "",
        "default_model": "qwen2.5:14b",
        "models": ["qwen2.5:14b", "llama3.1:8b", "hermes"],
        "supports_image": True,
        "supports_pdf": True,
        "requires_url": True,
        "requires_key": False,
        "hint": "Gửi trực tiếp tệp PDF/ảnh qua OpenAI-compatible (LiteLLM, One-API, OpenRouter, Ollama).",
    },
}

_DANH_XUNG = (
    "đồng chí",
    "dong chi",
    "đ/c",
    "d/c",
    "ông",
    "ong",
    "bà",
    "ba",
    "anh",
    "chi",
    "chị",
    "kính gửi",
    "kinh gui",
)


def _local_tag(el):
    return el.tag.rsplit("}", 1)[-1]


def _bo_dau(s):
    if not s:
        return ""
    s = str(s).replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _chuan_hoa_ten(s):
    txt = _bo_dau(s).lower().strip()
    txt = re.sub(r"[,.;:()\[\]{}]+", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    for prefix in _DANH_XUNG:
        p = _bo_dau(prefix).lower()
        if txt.startswith(p + " "):
            txt = txt[len(p) + 1 :].strip()
    return txt


def _kiem_tra_url_an_toan(url):
    u = (url or "").strip()
    if not u:
        return False, "Địa chỉ API đang trống."
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme.lower() not in ("http", "https"):
        return False, "Địa chỉ API chỉ hỗ trợ giao thức http:// hoặc https://."
    if not parsed.netloc:
        return False, "Địa chỉ API thiếu tên máy chủ (host)."
    return True, ""


def _chuan_hoa_openai_url(url):
    u = (url or "").strip()
    if re.search(r"/v1/?$", u, re.I):
        return u.rstrip("/") + "/chat/completions"
    return u


def _docx_xml_lines(xml_bytes):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []

    body = next((el for el in root.iter() if _local_tag(el) == "body"), root)
    lines = []

    def _p_text(p_el):
        parts = []
        for node in p_el.iter():
            tag = _local_tag(node)
            if tag == "t" and node.text:
                parts.append(node.text)
            elif tag == "tab":
                parts.append(" ")
            elif tag == "br":
                parts.append("\n")
        return "".join(parts).strip()

    for child in body:
        tag = _local_tag(child)
        if tag == "p":
            txt = _p_text(child)
            if txt:
                lines.append(txt)
        elif tag == "tbl":
            for tr in child:
                if _local_tag(tr) != "tr":
                    continue
                cells = []
                for tc in tr:
                    if _local_tag(tc) != "tc":
                        continue
                    cell_lines = [_p_text(p) for p in tc.iter() if _local_tag(p) == "p"]
                    cell_txt = " ".join(ln for ln in cell_lines if ln).strip()
                    if cell_txt:
                        cells.append(cell_txt)
                if cells:
                    lines.append(" | ".join(cells))
        else:
            for p in child.iter():
                if _local_tag(p) == "p":
                    txt = _p_text(p)
                    if txt:
                        lines.append(txt)
    return lines


def _docx_text(fh):
    try:
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            names = set(zf.namelist())
            headers = sorted(n for n in names if re.match(r"^word/header\d*\.xml$", n))
            footers = sorted(n for n in names if re.match(r"^word/footer\d*\.xml$", n))
            ordered = headers + (["word/document.xml"] if "word/document.xml" in names else []) + footers
            all_lines = []
            for name in ordered:
                all_lines.extend(_docx_xml_lines(zf.read(name)))
        return "\n".join(all_lines)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError):
        return ""


def _odt_text(fh):
    try:
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            xml_bytes = zf.read("content.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError):
        return ""

    lines = []
    for el in root.iter():
        if _local_tag(el) in ("p", "h"):
            txt = "".join(el.itertext()).strip()
            if txt:
                lines.append(txt)
    return "\n".join(lines)


def _xlsx_text(fh):
    try:
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            names = set(zf.namelist())
            shared = []
            if "xl/sharedStrings.xml" in names:
                s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in s_root:
                    if _local_tag(si) == "si":
                        shared.append("".join(si.itertext()).strip())
            sheets = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n))
            lines = []
            for s_name in sheets[:5]:
                root = ET.fromstring(zf.read(s_name))
                for row in root.iter():
                    if _local_tag(row) != "row":
                        continue
                    vals = []
                    for c in row:
                        if _local_tag(c) != "c":
                            continue
                        ctype = c.attrib.get("t", "")
                        v_el = next((x for x in c if _local_tag(x) == "v"), None)
                        if ctype == "inlineStr":
                            txt = "".join(c.itertext()).strip()
                        elif v_el is not None and v_el.text is not None:
                            if ctype == "s" and v_el.text.isdigit():
                                idx = int(v_el.text)
                                txt = shared[idx] if 0 <= idx < len(shared) else v_el.text
                            else:
                                txt = v_el.text.strip()
                        else:
                            txt = ""
                        if txt:
                            vals.append(txt)
                    if vals:
                        lines.append(" | ".join(vals))
            return "\n".join(lines)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError):
        return ""


def _pdf_text(fh):
    """Đọc văn bản từ PDF: ưu tiên pypdf, tiếp đến pdftotext, cuối cùng giải nén stream cơ bản."""
    fh.seek(0)
    data = fh.read()

    # 1. Thử pypdf nếu môi trường có cài
    try:
        import io
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        pages = []
        for idx, page in enumerate(reader.pages, start=1):
            p_txt = (page.extract_text() or "").strip()
            if p_txt:
                pages.append(f"[Trang {idx}]\n{p_txt}")
        txt = "\n\n".join(pages).strip()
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
    if ext == ".odt":
        return _odt_text(fh)
    if ext == ".xlsx":
        return _xlsx_text(fh)
    if ext == ".pdf":
        return _pdf_text(fh)
    if ext in TEXT_EXTS:
        fh.seek(0)
        return fh.read().decode("utf-8", errors="replace").strip()
    return ""


def _cat_van_ban_thong_minh(text, limit=MAX_TEXT_CHARS):
    s = (text or "").strip()
    if len(s) <= limit:
        return s
    head = int(limit * 0.67)
    tail = limit - head
    return (
        s[:head].rstrip()
        + "\n\n[... ĐÃ LƯỢC BỚT PHẦN GIỮA VĂN BẢN DÀI ĐỂ GIỮ ĐẦY ĐỦ PHẦN ĐẦU VÀ CHỮ KÝ/NƠI NHẬN CUỐI ...]\n\n"
        + s[-tail:].lstrip()
    )


def _chuan_bi_dinh_kem(fh, filename, text=None):
    """Chuẩn bị toàn bộ tệp PDF hoặc ảnh dưới dạng base64 để gửi trực tiếp cho LLM."""
    if fh is None:
        return None
    ext = os.path.splitext(filename or "")[1].lower()
    mime = IMAGE_MIME.get(ext)
    kind = "image" if mime else ("pdf" if ext == ".pdf" else "")
    if not kind:
        return None
    if kind == "pdf":
        mime = "application/pdf"
    try:
        fh.seek(0)
        raw = fh.read(MAX_ATTACHMENT_BYTES + 1)
        fh.seek(0)
    except OSError:
        return None
    if not raw or len(raw) > MAX_ATTACHMENT_BYTES:
        return None
    return {
        "kind": kind,
        "mime_type": mime,
        "data_b64": base64.b64encode(raw).decode("ascii"),
        "filename": os.path.basename(filename or ("van-ban.pdf" if kind == "pdf" else "van-ban.png")),
    }


def _parse_date_str(val):
    if not val:
        return ""
    s = str(val).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s].*)?$", s)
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
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})$", s)
    if m:
        try:
            yy = int(m.group(3))
            year = 2000 + yy if yy <= 69 else 1900 + yy
            return date(year, int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return ""

    s_nd = _bo_dau(s).lower()
    m = re.search(r"ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(\d{4})", s_nd)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return ""
    m = re.search(r"(?:quy|q)\s*(i{1,3}|iv|[1-4])\s*(?:nam|[/.-])?\s*(\d{4})", s_nd)
    if m:
        q_map = {"i": 1, "1": 1, "ii": 2, "2": 2, "iii": 3, "3": 3, "iv": 4, "4": 4}
        q_num = q_map.get(m.group(1))
        year = int(m.group(2))
        if q_num:
            month = q_num * 3
            return date(year, month, calendar.monthrange(year, month)[1]).isoformat()
    m = re.search(r"thang\s+(\d{1,2})\s*(?:nam|[/.-])\s*(\d{4})", s_nd)
    if m:
        try:
            month, year = int(m.group(1)), int(m.group(2))
            if 1 <= month <= 12:
                return date(year, month, calendar.monthrange(year, month)[1]).isoformat()
        except ValueError:
            return ""
    return ""


def _build_system_prompt(chi_dan_them=""):
    base = (
        "Bạn là trợ lý nghiệp vụ văn thư – điều hành công vụ Việt Nam theo nguyên tắc 6 rõ "
        "(Rõ việc, Rõ người, Rõ thời gian, Rõ trách nhiệm, Rõ sản phẩm, Rõ thẩm quyền) "
        "và thể thức văn bản hành chính theo Nghị định 30/2020/NĐ-CP.\n"
        "Nhiệm vụ của bạn là đọc trọn vẹn tài liệu được cung cấp (bao gồm toàn bộ tệp PDF hoặc ảnh đính kèm nếu có), "
        "ánh xạ chính xác vào đúng từng trường dữ liệu của phần mềm Quản lý văn bản & nhiệm vụ, "
        "và trả về DUY NHẤT một đối tượng JSON hợp lệ theo đúng cấu trúc yêu cầu. "
        "Không viết lời giải thích ngoài JSON."
    )
    extra = (chi_dan_them or "").strip()
    if extra:
        base += f"\n\nChỉ dẫn bổ sung của đơn vị:\n{extra}"
    return base


def _build_prompt(text, filename, yeu_cau, ds_can_bo, attachment=None):
    can_bo_lines = [
        f"- id={cb.pk} | ho_ten={cb.ho_ten} | chuc_vu={cb.chuc_vu or '-'} | don_vi={cb.don_vi or '-'}"
        for cb in ds_can_bo
    ]
    can_bo_block = "\n".join(can_bo_lines) if can_bo_lines else "(Chưa có cán bộ trong danh bạ)"
    ds_don_vi = sorted({cb.don_vi.strip() for cb in ds_can_bo if cb.don_vi and cb.don_vi.strip()})
    don_vi_block = ", ".join(ds_don_vi) if ds_don_vi else "(Chưa khai báo đơn vị nội bộ)"
    loai_choices = ", ".join(f"{k} ({v})" for k, v in LoaiVanBan.choices)
    today_str = timezone.localdate().isoformat()
    doc_body = _cat_van_ban_thong_minh(text)

    attach_kind = attachment.get("kind") if attachment else ""
    if attach_kind == "pdf":
        attach_note = (
            f"LƯU Ý ĐÍNH KÈM: Toàn bộ tệp PDF gốc ({filename}) đã được gửi kèm trực tiếp trong tin nhắn này "
            "(đầy đủ mọi trang, bảng biểu, con dấu, chữ ký và phụ lục). Hãy đọc trực tiếp toàn bộ tệp PDF để không bỏ sót chi tiết."
        )
        if not doc_body:
            doc_body = f"(Tệp PDF {filename} đã được đính kèm trực tiếp dưới dạng nhị phân để bạn đọc trọn vẹn.)"
    elif attach_kind == "image":
        attach_note = f"LƯU Ý ĐÍNH KÈM: Ảnh văn bản gốc ({filename}) đã được gửi kèm trực tiếp."
        if not doc_body:
            doc_body = f"(Ảnh văn bản {filename} đã được đính kèm trực tiếp để bạn đọc trọn vẹn.)"
    else:
        attach_note = ""
        if not doc_body:
            doc_body = (
                f"(Không trích xuất được nội dung văn bản từ tệp: {filename}. "
                "Hãy suy luận tối thiểu từ tên tệp và yêu cầu bổ sung.)"
            )

    return f"""Hôm nay là ngày {today_str}.
{attach_note}
Hãy phân tích văn bản chỉ đạo và trả về DUY NHẤT một đối tượng JSON hợp lệ khớp 1-1 với các trường của phần mềm:
{{
  "van_ban": {{
    "so_ky_hieu": "Số và ký hiệu chuẩn trên góc trái văn bản (ví dụ 123/UBND-VP; chuỗi rỗng nếu không có)",
    "ngay_ban_hanh": "Ngày ký/ban hành định dạng YYYY-MM-DD hoặc chuỗi rỗng",
    "loai": "Mã 1 trong: {loai_choices}",
    "chieu": "den | di | noi_bo",
    "co_quan_ban_hanh": "Cơ quan/đơn vị phát hành văn bản (bên ngoài hoặc cấp trên)",
    "trich_yeu": "Trích yếu ngắn gọn, chính xác nội dung chính của văn bản"
  }},
  "nhiem_vu": {{
    "tieu_de": "Bắt buộc: chép nguyên văn trích yếu của văn bản (van_ban.trich_yeu) vào đây — tên nhiệm vụ PHẢI là trích yếu văn bản, không đặt lại tên, không rút gọn, không thêm động từ (<= 300 ký tự)",
    "noi_dung": "Tóm tắt toàn bộ nhiệm vụ được giao đề cập trong văn bản đầu vào: liệt kê từng công việc cụ thể phải thực hiện, yêu cầu/kết quả mong muốn, đối tượng thực hiện, thời hạn từng bước (dạng gạch đầu dòng, đầy đủ, không bỏ sót yêu cầu nào)",
    "pham_vi": "Phạm vi đối tượng, địa bàn, số liệu hoặc giới hạn thực hiện (chuỗi rỗng nếu không nêu)",
    "nguon_giao_viec": "Chỉ điền khi văn bản KHÔNG có số ký hiệu (vd: Kết luận họp giao ban ngày...); nếu đã có văn bản đính kèm để rỗng",
    "chu_tri_id": null,
    "chu_tri_ten": "Họ tên người chủ trì được giao (nếu văn bản nêu rõ)",
    "phoi_hop_ids": [],
    "phoi_hop_ten": ["Danh sách họ tên các người phối hợp (nếu có)"],
    "don_vi": "Tên phòng/ban nội bộ chịu trách nhiệm chính (ưu tiên khớp đúng danh sách đơn vị nội bộ)",
    "han_hoan_thanh": "Hạn hoàn thành cuối cùng định dạng YYYY-MM-DD hoặc chuỗi rỗng",
    "uu_tien": 2,
    "nguoi_giao_id": null,
    "nguoi_giao_ten": "Họ tên lãnh đạo giao việc / người ký chỉ đạo (nếu có)",
    "nguoi_duyet_id": null,
    "nguoi_duyet_ten": "Họ tên người duyệt, nghiệm thu kết quả (nếu khác người giao hoặc được nêu)",
    "quyen_quyet_dinh": "Phạm vi được tự quyết, chủ động hoặc nội dung phải trình xin ý kiến (nếu nêu)",
    "dau_ra": [
      {{
        "loai_van_ban": "Mã 1 trong: {loai_choices}",
        "mo_ta": "Tên văn bản/sản phẩm đầu ra cụ thể phải nộp (<= 300 ký tự)",
        "tieu_chi": "Tiêu chí đạt, nội dung bắt buộc hoặc biểu mẫu kèm theo"
      }}
    ]
  }},
  "moc_tien_do": [
    {{"ten": "Tên mốc tiến độ trung gian nếu văn bản chia nhiều bước/đợt", "han": "YYYY-MM-DD hoặc chuỗi rỗng"}}
  ],
  "phan_tich": {{
    "tom_tat": "1–2 câu tóm tắt trọng tâm chỉ đạo cho lãnh đạo nắm nhanh",
    "luu_y": "Các thông tin còn thiếu trong 6 rõ cần bổ sung thủ công (nếu có)"
  }}
}}

Hợp đồng ánh xạ trường bắt buộc:
- `nhiem_vu.tieu_de` PHẢI là trích yếu văn bản: chép nguyên nội dung `van_ban.trich_yeu` vào `nhiem_vu.tieu_de`, không đặt tên khác, không rút gọn, không thêm động từ.
- `nhiem_vu.noi_dung` PHẢI là tóm tắt toàn bộ nhiệm vụ được giao trong văn bản: gạch đầu dòng từng công việc cụ thể, yêu cầu/kết quả mong muốn, đối tượng thực hiện, thời hạn từng bước; không để trống hay chỉ nhắc lại tên văn bản.
- Chỉ điền thông tin có căn cứ trong văn bản hoặc yêu cầu bổ sung, KHÔNG bịa số ký hiệu hay ngày tháng.
- Phân biệt rạch ròi `van_ban.co_quan_ban_hanh` (nơi phát hành văn bản) với `nhiem_vu.don_vi` (phòng/ban nội bộ chịu trách nhiệm thực hiện).
- Mã `loai` và `dau_ra[].loai_van_ban` phải dùng đúng MÃ VIẾT TẮT (`CV`, `QD`, `KH`, `BC`, `TTr`, `TB`, `CT`, `BB`, `KHAC`).
- `uu_tien`: `1` (Thấp), `2` (Bình thường), `3` (Cao / Gấp), `4` (Khẩn / Hoả tốc / Thượng khẩn).
- Nếu nhận diện được cán bộ khớp với danh bạ bên dưới thì điền đúng `id` số nguyên vào `chu_tri_id`, `phoi_hop_ids`, `nguoi_giao_id`, `nguoi_duyet_id`; đồng thời vẫn giữ họ tên ở `*_ten`. Không đưa `chu_tri_id` vào `phoi_hop_ids`.
- Mọi ngày tháng chuẩn `YYYY-MM-DD`. Nếu văn bản nêu hạn tương đối (vd "trong 5 ngày", "hết quý IV/2026"), hãy quy đổi sang `YYYY-MM-DD` dựa trên ngày ban hành hoặc ngày hôm nay ({today_str}).
- Nếu văn bản yêu cầu nhiều sản phẩm đầu ra (vd vừa lập Kế hoạch vừa làm Tờ trình và Báo cáo), tách thành nhiều phần tử trong `dau_ra`.

Đơn vị nội bộ hiện có: {don_vi_block}
Danh bạ cán bộ hiện có:
{can_bo_block}

Tên tệp / Nguồn văn bản: {filename or "(Nhập trực tiếp)"}
Yêu cầu bổ sung của người dùng: {yeu_cau or "(Không có)"}

Văn bản trích xuất tham khảo (nếu có):
{doc_body}
"""


def _build_van_ban_prompt(text, filename, attachment=None):
    loai_choices = ", ".join(f"{k} ({v})" for k, v in LoaiVanBan.choices)
    doc_body = _cat_van_ban_thong_minh(text, 14000)
    attach_kind = attachment.get("kind") if attachment else ""
    attach_note = ""
    if attach_kind == "pdf":
        attach_note = f"Toàn bộ tệp PDF gốc ({filename}) đã được đính kèm trực tiếp; hãy đọc trọn vẹn các trang trong PDF."
        if not doc_body:
            doc_body = f"(Đọc trực tiếp từ tệp PDF đính kèm {filename}.)"
    elif attach_kind == "image" and not doc_body:
        doc_body = f"(Đọc trực tiếp từ ảnh đính kèm {filename}.)"
    return f"""{attach_note}
Hãy đọc văn bản hành chính và trả về DUY NHẤT một đối tượng JSON hợp lệ khớp các trường của phần mềm:
{{
  "van_ban": {{
    "so_ky_hieu": "Số và ký hiệu văn bản (chuỗi rỗng nếu không có)",
    "ngay_ban_hanh": "YYYY-MM-DD hoặc chuỗi rỗng",
    "loai": "Mã 1 trong: {loai_choices}",
    "chieu": "den | di | noi_bo",
    "co_quan_ban_hanh": "Cơ quan/đơn vị ban hành văn bản",
    "trich_yeu": "Trích yếu nội dung chính của văn bản",
    "ghi_chu": "Ghi chú ngắn gọn nếu cần (nơi nhận chính, độ khẩn, người ký...)"
  }}
}}
Tên tệp: {filename}
Văn bản trích xuất tham khảo:
{doc_body}
"""


def _strip_think_blocks(raw_text):
    return re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S | re.I).strip()


def _clean_trailing_commas(s):
    return re.sub(r",(\s*[}\]])", r"\1", s)


def _extract_json_from_text(raw_text):
    if not raw_text:
        return None
    s = _strip_think_blocks(str(raw_text))
    if not s:
        return None

    candidates = []
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S | re.I):
        candidates.append(m.group(1))
    candidates.append(s)

    decoder = json.JSONDecoder()
    dicts = []
    for cand in candidates:
        for attempt in (cand, _clean_trailing_commas(cand)):
            try:
                obj = json.loads(attempt)
                if isinstance(obj, dict):
                    dicts.append(obj)
                    continue
            except json.JSONDecodeError:
                pass
            idx = 0
            while True:
                pos = attempt.find("{", idx)
                if pos == -1:
                    break
                try:
                    obj, end = decoder.raw_decode(attempt, pos)
                    if isinstance(obj, dict):
                        dicts.append(obj)
                    idx = max(end, pos + 1)
                except json.JSONDecodeError:
                    idx = pos + 1

    for d in dicts:
        if any(k in d for k in ("nhiem_vu", "van_ban", "ok")):
            return d
    return dicts[0] if dicts else None


def lay_cau_hinh_llm_hieu_luc(ghi_de=None):
    """Tổng hợp cấu hình LLM đang có hiệu lực: ghi_de -> CauHinhLLM (DB) -> settings.HERMES_*."""
    cfg_db = None
    try:
        cfg_db = CauHinhLLM.lay()
    except (DatabaseError, Exception):
        cfg_db = None

    if ghi_de is not None:
        provider = (ghi_de.get("nha_cung_cap") or (cfg_db.nha_cung_cap if cfg_db else "gemini")).strip()
        if provider not in THONG_TIN_NHA_CUNG_CAP:
            provider = "custom"
        info = THONG_TIN_NHA_CUNG_CAP[provider]
        mode = (ghi_de.get("che_do") or (cfg_db.che_do if cfg_db else "auto")).strip().lower()
        api_url = (ghi_de.get("api_url") or "").strip()
        model = (ghi_de.get("model") or info["default_model"]).strip() or info["default_model"]
        if ghi_de.get("xoa_api_key"):
            api_key = ""
        elif (ghi_de.get("api_key") or "").strip():
            api_key = ghi_de["api_key"].strip()
        else:
            api_key = cfg_db.lay_api_key() if cfg_db else ""
        try:
            timeout = max(5, min(300, int(ghi_de.get("timeout") or 60)))
        except (TypeError, ValueError):
            timeout = 60
        try:
            temperature = max(0.0, min(1.0, float(ghi_de.get("nhiet_do") if ghi_de.get("nhiet_do") not in (None, "") else 0.1)))
        except (TypeError, ValueError):
            temperature = 0.1
        chi_dan_them = (ghi_de.get("chi_dan_them") or "").strip()
        return {
            "source": "override",
            "active_label": f"Cấu hình thử ({info['label']} · {model})",
            "mode": mode,
            "provider": provider,
            "provider_label": info["label"],
            "protocol": info["protocol"],
            "api_url": api_url,
            "api_key": api_key,
            "model": model,
            "timeout": timeout,
            "temperature": temperature,
            "chi_dan_them": chi_dan_them,
            "cli_cmd": getattr(settings, "HERMES_CLI_CMD", "hermes chat -q").strip(),
        }

    if cfg_db is not None and cfg_db.kich_hoat:
        if cfg_db.che_do == CauHinhLLM.CheDo.HERMES:
            return _cau_hinh_hermes_cli("db", "Hermes Agent (CLI)", "cli", cfg_db.chi_dan_them.strip())
        provider = cfg_db.nha_cung_cap if cfg_db.nha_cung_cap in THONG_TIN_NHA_CUNG_CAP else "custom"
        info = THONG_TIN_NHA_CUNG_CAP[provider]
        model = (cfg_db.model or info["default_model"]).strip() or info["default_model"]
        return {
            "source": "db",
            "active_label": (
                "Chỉ phân tích cục bộ"
                if cfg_db.che_do == CauHinhLLM.CheDo.HEURISTIC
                else f"{info['label']} ({model})"
            ),
            "mode": cfg_db.che_do,
            "provider": provider,
            "provider_label": info["label"],
            "protocol": info["protocol"],
            "api_url": cfg_db.api_url.strip(),
            "api_key": cfg_db.lay_api_key(),
            "model": model,
            "timeout": cfg_db.timeout or 60,
            "temperature": cfg_db.nhiet_do if cfg_db.nhiet_do is not None else 0.1,
            "chi_dan_them": cfg_db.chi_dan_them.strip(),
            "cli_cmd": getattr(settings, "HERMES_CLI_CMD", "hermes chat -q").strip(),
        }

    # Chưa bật cấu hình API trên web: dùng Hermes Agent trên máy chủ qua CLI (biến HERMES_* trong .env)
    hermes_mode = getattr(settings, "HERMES_MODE", "auto").strip().lower()
    if hermes_mode == "heuristic":
        label = "Phân tích quy tắc cục bộ"
    elif hermes_mode == "cli":
        label = "Hermes Agent (CLI)"
    else:
        label = "Tự động (Hermes CLI / Phân tích cục bộ)"
    return _cau_hinh_hermes_cli("env", label, hermes_mode)


def _cau_hinh_hermes_cli(source, label, mode, chi_dan_them=""):
    return {
        "source": source,
        "active_label": label,
        "mode": mode,
        "provider": "custom",
        "provider_label": "Hermes CLI",
        "protocol": "openai",
        "api_url": "",
        "api_key": "",
        "model": "hermes",
        "timeout": getattr(settings, "HERMES_TIMEOUT", 120),
        "temperature": 0.1,
        "chi_dan_them": chi_dan_them,
        "cli_cmd": getattr(settings, "HERMES_CLI_CMD", "hermes chat -q").strip(),
    }


def _endpoint_hieu_luc(cfg):
    provider = cfg.get("provider") or "custom"
    info = THONG_TIN_NHA_CUNG_CAP.get(provider, THONG_TIN_NHA_CUNG_CAP["custom"])
    protocol = cfg.get("protocol") or info["protocol"]
    raw_url = (cfg.get("api_url") or "").strip()
    model = (cfg.get("model") or info["default_model"]).strip() or info["default_model"]

    if raw_url:
        if protocol == "openai":
            return _chuan_hoa_openai_url(raw_url)
        if protocol == "gemini" and "{model}" in raw_url:
            return raw_url.replace("{model}", urllib.parse.quote(model, safe="-._"))
        return raw_url

    default_url = info["default_url"]
    if protocol == "gemini" and "{model}" in default_url:
        return default_url.replace("{model}", urllib.parse.quote(model, safe="-._"))
    return default_url


def _trich_loi_http(exc, api_key=""):
    msg = f"HTTP {exc.code}"
    try:
        raw = exc.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and err.get("message"):
                msg = f"HTTP {exc.code}: {err['message']}"
            elif isinstance(err, str):
                msg = f"HTTP {exc.code}: {err}"
            elif data.get("message"):
                msg = f"HTTP {exc.code}: {data['message']}"
            elif data.get("detail"):
                msg = f"HTTP {exc.code}: {data['detail']}"
        elif raw.strip():
            msg = f"HTTP {exc.code}: {raw.strip()[:180]}"
    except Exception:
        pass
    if api_key:
        msg = msg.replace(api_key, "***")
    return msg[:260]


def _gui_http_json(url, headers, payload, timeout, api_key=""):
    ok, err = _kiem_tra_url_an_toan(url)
    if not ok:
        return None, err, 0
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        return body, None, 200
    except urllib.error.HTTPError as exc:
        return None, _trich_loi_http(exc, api_key=api_key), exc.code
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        err_str = str(exc)
        if api_key:
            err_str = err_str.replace(api_key, "***")
        return None, f"Lỗi kết nối API ({err_str})", 0


def _openai_user_content(prompt, attachment, style):
    if style == "file" and attachment and attachment.get("data_b64"):
        return [
            {
                "type": "file",
                "file": {
                    "filename": attachment.get("filename") or "van-ban.pdf",
                    "file_data": f"data:{attachment['mime_type']};base64,{attachment['data_b64']}",
                },
            },
            {"type": "text", "text": prompt},
        ]
    if style == "image_url" and attachment and attachment.get("data_b64"):
        return [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{attachment['mime_type']};base64,{attachment['data_b64']}"},
            },
            {"type": "text", "text": prompt},
        ]
    return prompt


def _goi_openai_compatible(url, cfg, prompt, system_prompt, attachment=None, json_mode=True, meta=None):
    model = cfg["model"]
    api_key = cfg["api_key"]
    timeout = cfg["timeout"]
    temperature = cfg["temperature"]
    headers = {"Content-Type": "application/json", "User-Agent": "QLVB-Harness/2.0"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    provider = cfg.get("provider") or "custom"
    info = THONG_TIN_NHA_CUNG_CAP.get(provider, THONG_TIN_NHA_CUNG_CAP["custom"])
    is_reasoner = "reasoner" in model.lower()
    is_o_series = model.lower().startswith("o")
    allow_json_fmt = bool(json_mode and not is_reasoner)
    allow_temp = not (is_reasoner or is_o_series)

    kind = attachment.get("kind") if attachment else ""
    attempts = []
    if kind == "pdf" and info.get("supports_pdf", True):
        attempts.append(("pdf_file", "file", allow_json_fmt, allow_temp))
        if allow_json_fmt or allow_temp:
            attempts.append(("pdf_file_plain", "file", False, False))
        attempts.append(("pdf_data_uri", "image_url", False, False))
        attempts.append(("text_fallback", "text", allow_json_fmt, allow_temp))
    elif kind == "image" and info.get("supports_image", True):
        attempts.append(("image", "image_url", allow_json_fmt, allow_temp))
        if allow_json_fmt or allow_temp:
            attempts.append(("image_plain", "image_url", False, False))
        attempts.append(("text_fallback", "text", allow_json_fmt, allow_temp))
    else:
        attempts.append(("text", "text", allow_json_fmt, allow_temp))
        if allow_json_fmt:
            attempts.append(("text_plain", "text", False, allow_temp))

    body = None
    err = None
    used_tag = "text"
    for idx, (tag, style, use_json_fmt, use_temp) in enumerate(attempts):
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": _openai_user_content(prompt, attachment, style)},
            ],
        }
        payload["stream"] = False
        if use_temp:
            payload["temperature"] = temperature
        if use_json_fmt:
            payload["response_format"] = {"type": "json_object"}

        body, err, status = _gui_http_json(url, headers, payload, timeout, api_key=api_key)
        used_tag = tag
        if not err:
            break
        # Chỉ tự lùi sang tầng tiếp theo khi lỗi do định dạng/khả năng endpoint (400/415/422)
        if status not in (400, 415, 422) or idx == len(attempts) - 1:
            break

    if err:
        return "", err, used_tag

    content = ""
    if isinstance(body, dict):
        choices = body.get("choices")
        if isinstance(choices, list) and choices:
            msg = choices[0].get("message") or {}
            reasoning = msg.get("reasoning_content") or msg.get("reasoning")
            if meta is not None and isinstance(reasoning, str) and reasoning.strip():
                meta["suy_nghi"] = reasoning.strip()[:6000]
            msg_content = msg.get("content")
            if isinstance(msg_content, list):
                content = "\n".join(
                    p.get("text", "") for p in msg_content if isinstance(p, dict) and p.get("text")
                )
            else:
                content = msg_content or choices[0].get("text") or ""
        elif isinstance(body.get("response"), str):
            content = body["response"]
        elif isinstance(body.get("output"), str):
            content = body["output"]
    return content, None, used_tag


def _goi_gemini(url, cfg, prompt, system_prompt, attachment=None, json_mode=True, meta=None):
    api_key = cfg["api_key"]
    if not api_key:
        return "", "Chưa nhập API key cho Google Gemini.", "text"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "User-Agent": "QLVB-Harness/2.0",
    }
    parts = [{"text": prompt}]
    used_tag = "text"
    if attachment and attachment.get("kind") in ("image", "pdf"):
        used_tag = f"{attachment['kind']}_native"
        parts.append(
            {
                "inline_data": {
                    "mime_type": attachment["mime_type"],
                    "data": attachment["data_b64"],
                }
            }
        )
    gen_cfg = {"temperature": cfg["temperature"]}
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"

    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": gen_cfg,
    }
    body, err, status = _gui_http_json(url, headers, payload, cfg["timeout"], api_key=api_key)
    if err and status == 400 and "responseMimeType" in gen_cfg:
        gen_cfg.pop("responseMimeType", None)
        body, err, _ = _gui_http_json(url, headers, payload, cfg["timeout"], api_key=api_key)
    if err:
        return "", err, used_tag

    content = ""
    if isinstance(body, dict):
        cands = body.get("candidates")
        if isinstance(cands, list) and cands:
            c_parts = (cands[0].get("content") or {}).get("parts") or []
            thoughts = [
                p.get("text", "")
                for p in c_parts
                if isinstance(p, dict) and p.get("text") and p.get("thought")
            ]
            if meta is not None and thoughts:
                meta["suy_nghi"] = "\n".join(thoughts).strip()[:6000]
            texts = [
                p.get("text", "")
                for p in c_parts
                if isinstance(p, dict) and p.get("text") and not p.get("thought")
            ]
            content = "\n".join(texts)
    return content, None, used_tag


def _goi_anthropic(url, cfg, prompt, system_prompt, attachment=None, meta=None):
    api_key = cfg["api_key"]
    if not api_key:
        return "", "Chưa nhập API key cho Anthropic Claude.", "text"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "User-Agent": "QLVB-Harness/2.0",
    }
    content_blocks = []
    used_tag = "text"
    if attachment and attachment.get("kind") == "pdf":
        used_tag = "pdf_native"
        content_blocks.append(
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": attachment["data_b64"],
                },
            }
        )
    elif attachment and attachment.get("kind") == "image":
        used_tag = "image_native"
        content_blocks.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": attachment["mime_type"],
                    "data": attachment["data_b64"],
                },
            }
        )
    content_blocks.append({"type": "text", "text": prompt})

    payload = {
        "model": cfg["model"],
        "max_tokens": 4096,
        "temperature": cfg["temperature"],
        "system": system_prompt,
        "messages": [{"role": "user", "content": content_blocks}],
    }
    body, err, _ = _gui_http_json(url, headers, payload, cfg["timeout"], api_key=api_key)
    if err:
        return "", err, used_tag

    content = ""
    if isinstance(body, dict) and isinstance(body.get("content"), list):
        if meta is not None:
            thinking = "\n".join(
                b.get("thinking", "") for b in body["content"] if isinstance(b, dict) and b.get("type") == "thinking"
            ).strip()
            if thinking:
                meta["suy_nghi"] = thinking[:6000]
        content = "\n".join(
            b.get("text", "") for b in body["content"] if isinstance(b, dict) and b.get("type") == "text"
        )
    return content, None, used_tag


def goi_llm_api(prompt, system_prompt="", config=None, attachment=None, json_mode=True, _allow_repair=True, meta=None):
    """Gọi trực tiếp API LLM (OpenAI-compatible, Gemini, Anthropic) và tách JSON kết quả."""
    cfg = config or lay_cau_hinh_llm_hieu_luc()
    url = _endpoint_hieu_luc(cfg)
    if not url:
        return None, "Chưa cấu hình địa chỉ API (Endpoint)."
    ok, url_err = _kiem_tra_url_an_toan(url)
    if not ok:
        return None, url_err

    provider = cfg.get("provider") or "custom"
    info = THONG_TIN_NHA_CUNG_CAP.get(provider, THONG_TIN_NHA_CUNG_CAP["custom"])
    if cfg.get("source") != "env" and info.get("requires_key") and not cfg.get("api_key"):
        return None, f"Chưa nhập khoá API cho {info['label']}."

    sys_msg = system_prompt or "Chỉ trả về JSON hợp lệ theo schema được yêu cầu."
    protocol = cfg.get("protocol") or info["protocol"]

    if protocol == "gemini":
        content, err, used_tag = _goi_gemini(url, cfg, prompt, sys_msg, attachment=attachment, json_mode=json_mode, meta=meta)
    elif protocol == "anthropic":
        content, err, used_tag = _goi_anthropic(url, cfg, prompt, sys_msg, attachment=attachment, meta=meta)
    else:
        content, err, used_tag = _goi_openai_compatible(
            url, cfg, prompt, sys_msg, attachment=attachment, json_mode=json_mode, meta=meta
        )

    if meta is not None:
        meta["phuong_thuc_gui"] = used_tag

    if err:
        logger.warning("Gọi %s (%s) thất bại: %s", info["label"], cfg.get("model"), err)
        return None, err

    parsed = _extract_json_from_text(content)
    if parsed is not None:
        return parsed, None

    # Tự phục hồi 1 bước nếu LLM trả về văn bản có nội dung nhưng JSON bị lỗi cú pháp nhẹ
    if _allow_repair and json_mode and (content or "").strip():
        repair_prompt = (
            "Đoạn phản hồi sau không đúng cú pháp JSON. Hãy chuyển đổi và chỉ trả về DUY NHẤT "
            "đối tượng JSON hợp lệ, không thêm lời giải thích:\n\n" + content.strip()[:8000]
        )
        repaired, _ = goi_llm_api(
            repair_prompt,
            system_prompt="Chỉ xuất JSON hợp lệ.",
            config=cfg,
            attachment=None,
            json_mode=True,
            _allow_repair=False,
        )
        if repaired is not None:
            return repaired, None

    logger.warning("%s trả về nội dung không phải JSON hợp lệ", info["label"])
    return None, f"{info['label']} trả về nội dung không phải JSON hợp lệ"


def _lenh_hermes_cli(cfg=None):
    """Tách lệnh Hermes CLI thành danh sách đối số; [] nếu chưa cấu hình."""
    cmd_str = ((cfg or {}).get("cli_cmd") or getattr(settings, "HERMES_CLI_CMD", "") or "").strip()
    try:
        return shlex.split(cmd_str) if cmd_str else []
    except ValueError:
        return []


def hermes_cli_san_sang(cfg=None):
    """True nếu lệnh Hermes (từ HERMES_CLI_CMD) tìm thấy trên máy chủ."""
    parts = _lenh_hermes_cli(cfg)
    return bool(parts) and bool(shutil.which(parts[0]))


def _goi_hermes_cli(prompt, cmd_override=None, timeout_override=None, system_prompt=""):
    """Gọi Hermes Agent trên máy chủ trực tiếp qua CLI (subprocess, không dùng API/HTTP)."""
    cmd_str = (cmd_override if cmd_override is not None else getattr(settings, "HERMES_CLI_CMD", "hermes chat -q")).strip()
    if not cmd_str:
        return None, "Chưa cấu hình HERMES_CLI_CMD"
    try:
        parts = shlex.split(cmd_str)
    except ValueError as exc:
        return None, f"HERMES_CLI_CMD không hợp lệ ({exc})"
    exe = shutil.which(parts[0]) if parts else None
    if not exe:
        msg = f"Không tìm thấy lệnh Hermes CLI ({parts[0] if parts else ''}). Kiểm tra PATH của dịch vụ hoặc đặt đường dẫn đầy đủ trong HERMES_CLI_CMD."
        logger.error(msg)
        return None, msg
    parts[0] = exe
    timeout = timeout_override or getattr(settings, "HERMES_TIMEOUT", 120)

    full = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
    if len(full.encode("utf-8")) > MAX_PROMPT_CLI_BYTES:
        logger.warning("Yêu cầu gửi Hermes CLI dài %d ký tự, cắt bớt cho vừa giới hạn dòng lệnh.", len(full))
        full = full.encode("utf-8")[:MAX_PROMPT_CLI_BYTES].decode("utf-8", errors="ignore")
    if any("{prompt}" in x for x in parts):
        argv = [x.replace("{prompt}", full) for x in parts]
    else:
        argv = parts + [full]

    t0 = time.monotonic()
    try:
        res = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        msg = f"Hermes CLI quá thời gian chờ ({timeout}s)"
        logger.error(msg)
        return None, msg
    except (OSError, subprocess.SubprocessError) as exc:
        logger.exception("Lỗi khi chạy Hermes CLI")
        return None, f"Lỗi khi chạy Hermes CLI ({exc})"

    if res.returncode != 0:
        err = (res.stderr or res.stdout or "").strip()
        logger.error("Hermes CLI thoát mã %s sau %.1fs. stderr: %s", res.returncode, time.monotonic() - t0, err[-2000:])
        return None, f"Hermes CLI thoát mã {res.returncode}: {err[:200]}"

    parsed = _extract_json_from_text(res.stdout)
    if not parsed:
        logger.error("Hermes CLI trả về nội dung không phải JSON. Đầu ra (cuối): %s", (res.stdout or "").strip()[-1500:])
        return None, "Hermes CLI trả về nội dung không phải JSON hợp lệ"
    return parsed, None


def _thu_hermes_cli(cfg, prompt, system_prompt, mode):
    """Thử Hermes CLI nếu chế độ cho phép. Trả (raw, warnings, da_thu)."""
    if mode not in ("cli", "auto"):
        return None, [], False
    if mode == "auto" and not hermes_cli_san_sang(cfg):
        return None, [], False
    raw, err = _goi_hermes_cli(
        prompt, cmd_override=cfg.get("cli_cmd") or "", timeout_override=cfg.get("timeout"), system_prompt=system_prompt
    )
    return raw, ([err] if err else []), True


def kiem_tra_ket_noi_llm(ghi_de=None):
    """Kiểm tra kết nối tới API LLM hoặc Hermes CLI trên máy chủ."""
    cfg = lay_cau_hinh_llm_hieu_luc(ghi_de=ghi_de)
    url = _endpoint_hieu_luc(cfg)
    note = ""
    if cfg["mode"] == "heuristic":
        return {
            "ok": False,
            "error": "Đang ở chế độ chỉ phân tích quy tắc cục bộ (không gọi API LLM).",
            "provider": cfg["provider_label"],
            "model": cfg["model"],
            "latency_ms": 0,
            "note": note,
        }

    t0 = time.monotonic()
    cau_hoi = 'Trả về đúng JSON sau, không thêm gì khác: {"ok": true}'
    if cfg["mode"] == "cli" or (not url and cfg["mode"] == "auto"):
        if not hermes_cli_san_sang(cfg):
            return {
                "ok": False,
                "error": f"Không tìm thấy lệnh Hermes CLI ({cfg.get('cli_cmd') or 'chưa cấu hình HERMES_CLI_CMD'}).",
                "provider": "Hermes CLI",
                "model": "hermes",
                "latency_ms": 0,
                "note": note,
            }
        kq, err = _goi_hermes_cli(cau_hoi, cmd_override=cfg["cli_cmd"], timeout_override=cfg["timeout"])
        cfg = {**cfg, "provider_label": "Hermes CLI", "model": "hermes"}
    else:
        kq, err = goi_llm_api(
            cau_hoi,
            system_prompt="Chỉ trả về JSON hợp lệ.",
            config=cfg,
            _allow_repair=False,
        )
    ms = int((time.monotonic() - t0) * 1000)
    if err:
        return {
            "ok": False,
            "error": err,
            "provider": cfg["provider_label"],
            "model": cfg["model"],
            "latency_ms": ms,
            "note": note,
        }
    return {
        "ok": True,
        "provider": cfg["provider_label"],
        "model": cfg["model"],
        "latency_ms": ms,
        "response": kq,
        "note": note,
    }


def _tim_can_bo_theo_ten(ten, ds_can_bo, don_vi_goi_y=""):
    if not ten:
        return None
    q = _chuan_hoa_ten(ten)
    if not q:
        return None
    dv_q = _bo_dau(don_vi_goi_y).lower().strip()

    # 1. Khớp chính xác không dấu
    exact = [cb for cb in ds_can_bo if _chuan_hoa_ten(cb.ho_ten) == q]
    if len(exact) == 1:
        return exact[0]
    if exact:
        if dv_q:
            for cb in exact:
                if dv_q in _bo_dau(cb.don_vi).lower():
                    return cb
        return exact[0]

    # 2. Khớp chứa chuỗi không dấu
    partial = [
        cb
        for cb in ds_can_bo
        if _chuan_hoa_ten(cb.ho_ten) and (q in _chuan_hoa_ten(cb.ho_ten) or _chuan_hoa_ten(cb.ho_ten) in q)
    ]
    if len(partial) == 1:
        return partial[0]
    if partial:
        if dv_q:
            for cb in partial:
                if dv_q in _bo_dau(cb.don_vi).lower():
                    return cb
        return partial[0]

    # 3. Khớp theo chức vụ + đơn vị khi là duy nhất
    by_role = [
        cb
        for cb in ds_can_bo
        if cb.chuc_vu
        and _bo_dau(cb.chuc_vu).lower() in q
        and (not cb.don_vi or _bo_dau(cb.don_vi).lower() in q or (dv_q and _bo_dau(cb.don_vi).lower() in dv_q))
    ]
    if len(by_role) == 1:
        return by_role[0]
    return None


def _trich_xuat_quy_tac(text, filename, yeu_cau, ds_can_bo):
    """Phân tích dự phòng theo mẫu văn bản hành chính Việt Nam khi không dùng API LLM."""
    combined = "\n".join(x for x in (text, yeu_cau) if x).strip()
    lower = combined.lower()
    lower_nodau = _bo_dau(combined).lower()
    stem = os.path.splitext(os.path.basename(filename or "van-ban"))[0].replace("_", " ").replace("-", " ").strip()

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

    # Cơ quan ban hành (thường ở dòng đầu trước "Số:")
    co_quan = ""
    for ln in combined.splitlines()[:8]:
        s_ln = ln.strip()
        if not s_ln:
            continue
        if any(
            k in s_ln.upper()
            for k in ("CỘNG HÒA XÃ HỘI", "ĐỘC LẬP", "SỐ:", "SỐ :", "V/V", "KÍNH GỬI")
        ):
            continue
        if re.match(r"^(UBND|ỦY BAN|SỞ |BỘ |PHÒNG |BAN |VĂN PHÒNG|CHI CỤC|CỤC |TRUNG TÂM|HUYỆN ỦY|THÀNH ỦY|TỈNH ỦY)", s_ln, re.I):
            co_quan = s_ln.split("|")[0].strip()[:200]
            break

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
        r"(?:trước ngày|chậm nhất(?:\s+ngày)?|hạn(?:\s+hoàn\s+thành)?|thời\s+hạn|hoàn\s+thành\s+trước)\s*[:.]?\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{4})",
        combined,
        re.I,
    )
    if m_han:
        han = _parse_date_str(m_han.group(1))
    else:
        m_han_txt = re.search(
            r"(?:trước ngày|chậm nhất(?:\s+ngày)?|hạn(?:\s+hoàn\s+thành)?)\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
            combined,
            re.I,
        )
        if m_han_txt:
            han = _parse_date_str(f"{m_han_txt.group(1)}/{m_han_txt.group(2)}/{m_han_txt.group(3)}")

    # Mức ưu tiên
    uu_tien = 2
    if any(k in lower for k in ("hỏa tốc", "hoả tốc", "thượng khẩn", "khẩn")):
        uu_tien = 4
    elif any(k in lower for k in ("gấp", "ưu tiên cao", "khẩn trương")):
        uu_tien = 3

    # Khớp cán bộ và đơn vị
    chu_tri_id = None
    phoi_hop_ids = []
    nguoi_giao_id = None
    don_vi = ""

    for cb in ds_can_bo:
        ten_nd = _bo_dau(cb.ho_ten).lower()
        if ten_nd and ten_nd in lower_nodau:
            if chu_tri_id is None:
                chu_tri_id = cb.pk
                if cb.don_vi:
                    don_vi = cb.don_vi
            elif cb.pk != chu_tri_id:
                phoi_hop_ids.append(cb.pk)

    # Kiểm tra phần cuối văn bản (chữ ký người giao)
    tail_nodau = _bo_dau("\n".join(combined.splitlines()[-12:])).lower()
    for cb in ds_can_bo:
        ten_nd = _bo_dau(cb.ho_ten).lower()
        if ten_nd and ten_nd in tail_nodau and cb.pk != chu_tri_id:
            nguoi_giao_id = cb.pk
            if cb.pk in phoi_hop_ids:
                phoi_hop_ids.remove(cb.pk)
            break

    if not don_vi:
        for cb in ds_can_bo:
            if cb.don_vi and _bo_dau(cb.don_vi).lower() in lower_nodau:
                don_vi = cb.don_vi
                break

    # Đầu ra gợi ý
    dr_loai = LoaiVanBan.BAO_CAO
    dr_mo_ta = f"Báo cáo kết quả thực hiện {so_kh}".strip() if so_kh else "Báo cáo kết quả thực hiện"
    if "kế hoạch" in lower and ("xây dựng kế hoạch" in lower or "lập kế hoạch" in lower):
        dr_loai = LoaiVanBan.KE_HOACH
        dr_mo_ta = "Dự thảo kế hoạch triển khai"
    elif "tờ trình" in lower:
        dr_loai = LoaiVanBan.TO_TRINH
        dr_mo_ta = "Tờ trình đề xuất phương án"

    noi_dung = (text or yeu_cau or trich_yeu).strip()[:2000]
    return {
        "van_ban": {
            "so_ky_hieu": so_kh,
            "ngay_ban_hanh": ngay_bh,
            "loai": loai,
            "chieu": VanBan.Chieu.DEN,
            "co_quan_ban_hanh": co_quan,
            "trich_yeu": trich_yeu,
        },
        "nhiem_vu": {
            "tieu_de": trich_yeu[:200],
            "noi_dung": noi_dung,
            "pham_vi": "",
            "nguon_giao_viec": "",
            "chu_tri_id": chu_tri_id,
            "phoi_hop_ids": phoi_hop_ids,
            "don_vi": don_vi,
            "han_hoan_thanh": han,
            "uu_tien": uu_tien,
            "nguoi_giao_id": nguoi_giao_id,
            "nguoi_duyet_id": None,
            "quyen_quyet_dinh": "",
            "dau_ra": [{"loai_van_ban": dr_loai, "mo_ta": dr_mo_ta, "tieu_chi": ""}],
        },
        "moc_tien_do": [],
        "phan_tich": {
            "tom_tat": f"Phân tích sơ bộ từ văn bản {so_kh or stem}.".strip(),
            "luu_y": "Kiểm tra lại người chủ trì, thẩm quyền giao/duyệt và tiêu chí đầu ra trước khi lưu.",
        },
    }


def _chuan_hoa_loai_van_ban(val, default=LoaiVanBan.CONG_VAN):
    if not val:
        return default
    raw = str(val).strip()
    by_lower = {k.lower(): k for k in LoaiVanBan.values}
    if raw.lower() in by_lower:
        return by_lower[raw.lower()]
    nd = _bo_dau(raw).lower()
    mapping = (
        ("quyet dinh", LoaiVanBan.QUYET_DINH),
        ("ke hoach", LoaiVanBan.KE_HOACH),
        ("to trinh", LoaiVanBan.TO_TRINH),
        ("bao cao", LoaiVanBan.BAO_CAO),
        ("thong bao", LoaiVanBan.THONG_BAO),
        ("chi thi", LoaiVanBan.CHI_THI),
        ("bien ban", LoaiVanBan.BIEN_BAN),
        ("cong van", LoaiVanBan.CONG_VAN),
        ("khac", LoaiVanBan.KHAC),
    )
    for kw, code in mapping:
        if kw in nd:
            return code
    return default


def _chuan_hoa_chieu(val, default=VanBan.Chieu.DEN):
    if not val:
        return default
    raw = _bo_dau(str(val)).lower().strip()
    if raw in VanBan.Chieu.values:
        return raw
    if "noi bo" in raw or raw == "noi_bo":
        return VanBan.Chieu.NOI_BO
    if raw in ("di", "van ban di", "phat hanh") or "van ban di" in raw:
        return VanBan.Chieu.DI
    if raw in ("den", "van ban den") or "van ban den" in raw:
        return VanBan.Chieu.DEN
    return default


def _chuan_hoa_uu_tien(val):
    if isinstance(val, int) and val in (1, 2, 3, 4):
        return val
    s = _bo_dau(str(val or "")).lower().strip()
    if s in ("1", "2", "3", "4"):
        return int(s)
    if any(k in s for k in ("hoa toc", "thuong khan", "khan cap", "urgent")) or s == "khan":
        return 4
    if any(k in s for k in ("cao", "gap", "khan truong", "high")):
        return 3
    if any(k in s for k in ("thap", "low")):
        return 1
    return 2


def _tim_can_bo_theo_don_vi(don_vi, ds_can_bo):
    dv_q = _bo_dau(don_vi).lower().strip()
    if not dv_q:
        return None
    cands = [
        cb
        for cb in ds_can_bo
        if cb.don_vi and (_bo_dau(cb.don_vi).lower().strip() == dv_q or dv_q in _bo_dau(cb.don_vi).lower())
    ]
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        leaders = [
            cb
            for cb in cands
            if cb.chuc_vu
            and "pho " not in _bo_dau(cb.chuc_vu).lower()
            and any(
                role in _bo_dau(cb.chuc_vu).lower()
                for role in ("truong phong", "truong ban", "chanh van phong", "giam doc", "chi cuc truong", "cuc truong", "chu tich", "truong don vi")
            )
        ]
        if len(leaders) == 1:
            return leaders[0]
    return None


def _danh_gia_6_ro_tu_ket_qua(nv, has_dau_vao=True):
    return [
        {"nhom": "Rõ việc", "dat": bool(nv["noi_dung"]) and (has_dau_vao or bool(nv["nguon_giao_viec"]))},
        {"nhom": "Rõ người", "dat": bool(nv["chu_tri_id"])},
        {"nhom": "Rõ thời gian", "dat": bool(nv["han_hoan_thanh"])},
        {"nhom": "Rõ trách nhiệm", "dat": bool(nv["don_vi"])},
        {"nhom": "Rõ sản phẩm", "dat": bool(nv["dau_ra"])},
        {"nhom": "Rõ thẩm quyền", "dat": bool(nv["nguoi_giao_id"] and nv["nguoi_duyet_id"])},
    ]


def chuan_hoa_ket_qua(raw, filename, ds_can_bo, has_dau_vao=True):
    """Chuẩn hoá, bóc vỏ linh hoạt và kiểm tra ràng buộc 6 rõ trên kết quả JSON từ LLM."""
    cb_by_id = {cb.pk: cb for cb in ds_can_bo}

    root = raw if isinstance(raw, dict) else {}
    for wrap_key in ("data", "result", "output"):
        inner = root.get(wrap_key)
        if isinstance(inner, dict) and any(
            k in inner for k in ("van_ban", "nhiem_vu", "tieu_de", "so_ky_hieu", "trich_yeu")
        ):
            root = inner
            break

    vb_raw = root.get("van_ban") if isinstance(root.get("van_ban"), dict) else None
    nv_raw = root.get("nhiem_vu") if isinstance(root.get("nhiem_vu"), dict) else None
    if vb_raw is None and nv_raw is None:
        vb_raw = root
        nv_raw = root
    else:
        vb_raw = vb_raw or {}
        nv_raw = nv_raw or {}
    pt_raw = root.get("phan_tich") if isinstance(root.get("phan_tich"), dict) else {}

    stem = os.path.splitext(os.path.basename(filename or "van-ban"))[0].replace("_", " ").replace("-", " ").strip()
    vb_loai = _chuan_hoa_loai_van_ban(vb_raw.get("loai"), LoaiVanBan.CONG_VAN)
    vb_chieu = _chuan_hoa_chieu(vb_raw.get("chieu"), VanBan.Chieu.DEN)
    vb_trich_yeu = str(
        vb_raw.get("trich_yeu")
        or vb_raw.get("trich_yeu_van_ban")
        or nv_raw.get("tieu_de")
        or stem
        or "Văn bản chỉ đạo"
    ).strip()

    don_vi_goi_y = str(nv_raw.get("don_vi") or nv_raw.get("don_vi_chu_tri") or "").strip()[:200]
    goi_y_chua_khop = {}

    def _resolve_cb_id(id_val, name_val=""):
        try:
            pk = int(id_val) if id_val not in (None, "") else None
        except (TypeError, ValueError):
            pk = None
        if pk in cb_by_id:
            return pk
        cb = _tim_can_bo_theo_ten(name_val, ds_can_bo, don_vi_goi_y=don_vi_goi_y)
        return cb.pk if cb else None

    chu_tri_ten = str(nv_raw.get("chu_tri_ten") or nv_raw.get("nguoi_chu_tri") or "").strip()
    nguoi_giao_ten = str(nv_raw.get("nguoi_giao_ten") or nv_raw.get("nguoi_ky") or "").strip()
    nguoi_duyet_ten = str(nv_raw.get("nguoi_duyet_ten") or nv_raw.get("nguoi_duyet") or "").strip()

    chu_tri_id = _resolve_cb_id(nv_raw.get("chu_tri_id"), chu_tri_ten)
    if chu_tri_id is None and don_vi_goi_y:
        cb_dv = _tim_can_bo_theo_don_vi(don_vi_goi_y, ds_can_bo)
        if cb_dv is not None:
            chu_tri_id = cb_dv.pk
    if chu_tri_id is None and chu_tri_ten:
        goi_y_chua_khop["chu_tri"] = chu_tri_ten

    nguoi_giao_id = _resolve_cb_id(nv_raw.get("nguoi_giao_id"), nguoi_giao_ten)
    if nguoi_giao_id is None and nguoi_giao_ten:
        goi_y_chua_khop["nguoi_giao"] = nguoi_giao_ten

    nguoi_duyet_id = _resolve_cb_id(nv_raw.get("nguoi_duyet_id"), nguoi_duyet_ten)
    if nguoi_duyet_id is None and nguoi_duyet_ten:
        goi_y_chua_khop["nguoi_duyet"] = nguoi_duyet_ten

    phoi_hop_ids = []
    raw_ph = nv_raw.get("phoi_hop_ids")
    if isinstance(raw_ph, list):
        for item in raw_ph:
            pk = _resolve_cb_id(item)
            if pk and pk != chu_tri_id and pk not in phoi_hop_ids:
                phoi_hop_ids.append(pk)

    phoi_hop_chua_khop = []
    raw_ph_ten = nv_raw.get("phoi_hop_ten")
    if isinstance(raw_ph_ten, str):
        raw_ph_ten = [x.strip() for x in re.split(r"[;,\n]+", raw_ph_ten) if x.strip()]
    if isinstance(raw_ph_ten, list):
        for ten_ph in raw_ph_ten:
            ten_s = str(ten_ph or "").strip()
            if not ten_s:
                continue
            pk = _resolve_cb_id(None, ten_s)
            if pk:
                if pk != chu_tri_id and pk not in phoi_hop_ids:
                    phoi_hop_ids.append(pk)
            elif ten_s not in phoi_hop_chua_khop:
                phoi_hop_chua_khop.append(ten_s)
    if phoi_hop_chua_khop:
        goi_y_chua_khop["phoi_hop"] = phoi_hop_chua_khop

    don_vi = don_vi_goi_y
    if not don_vi and chu_tri_id and cb_by_id[chu_tri_id].don_vi:
        don_vi = cb_by_id[chu_tri_id].don_vi

    uu_tien = _chuan_hoa_uu_tien(nv_raw.get("uu_tien", 2))

    raw_dau_ra = nv_raw.get("dau_ra")
    if raw_dau_ra is None:
        raw_dau_ra = nv_raw.get("san_pham") if nv_raw.get("san_pham") is not None else nv_raw.get("ket_qua")
    if isinstance(raw_dau_ra, dict):
        raw_dau_ra = [raw_dau_ra]
    elif isinstance(raw_dau_ra, str):
        raw_dau_ra = [x.strip() for x in re.split(r"[;\n]+", raw_dau_ra) if x.strip()]

    dau_ra = []
    if isinstance(raw_dau_ra, list):
        for item in raw_dau_ra:
            if isinstance(item, str):
                mo_ta = item.strip()[:300]
                if not mo_ta:
                    continue
                loai_dr = _chuan_hoa_loai_van_ban(mo_ta, LoaiVanBan.BAO_CAO)
                dau_ra.append({"loai_van_ban": loai_dr, "mo_ta": mo_ta, "tieu_chi": ""})
            elif isinstance(item, dict):
                mo_ta = str(item.get("mo_ta") or item.get("ten") or item.get("san_pham") or "").strip()[:300]
                if not mo_ta:
                    continue
                loai_raw = item.get("loai_van_ban") or item.get("loai") or mo_ta
                loai_dr = _chuan_hoa_loai_van_ban(loai_raw, LoaiVanBan.BAO_CAO)
                tieu_chi = str(item.get("tieu_chi") or item.get("yeu_cau") or "").strip()
                dau_ra.append({"loai_van_ban": loai_dr, "mo_ta": mo_ta, "tieu_chi": tieu_chi})

    moc_tien_do = []
    raw_moc = root.get("moc_tien_do")
    if not isinstance(raw_moc, list):
        raw_moc = nv_raw.get("moc_tien_do")
    if isinstance(raw_moc, list):
        for item in raw_moc[:10]:
            if isinstance(item, dict):
                ten_m = str(item.get("ten") or item.get("mo_ta") or "").strip()[:300]
                han_m = _parse_date_str(item.get("han"))
            elif isinstance(item, str):
                ten_m = item.strip()[:300]
                han_m = ""
            else:
                continue
            if ten_m:
                moc_tien_do.append({"ten": ten_m, "han": han_m})

    han_raw = nv_raw.get("han_hoan_thanh") or nv_raw.get("han") or nv_raw.get("thoi_han")
    noi_dung_out = str(nv_raw.get("noi_dung") or "").strip()
    if not noi_dung_out:
        noi_dung_out = vb_trich_yeu
    nhiem_vu_out = {
        "tieu_de": vb_trich_yeu[:300],
        "noi_dung": noi_dung_out,
        "pham_vi": str(nv_raw.get("pham_vi") or "").strip(),
        "nguon_giao_viec": str(nv_raw.get("nguon_giao_viec") or "").strip()[:300],
        "chu_tri_id": chu_tri_id,
        "phoi_hop_ids": phoi_hop_ids,
        "don_vi": don_vi,
        "han_hoan_thanh": _parse_date_str(han_raw),
        "uu_tien": uu_tien,
        "nguoi_giao_id": nguoi_giao_id,
        "nguoi_duyet_id": nguoi_duyet_id,
        "quyen_quyet_dinh": str(nv_raw.get("quyen_quyet_dinh") or "").strip(),
        "dau_ra": dau_ra,
    }

    return {
        "van_ban": {
            "so_ky_hieu": str(vb_raw.get("so_ky_hieu") or "").strip()[:100],
            "ngay_ban_hanh": _parse_date_str(vb_raw.get("ngay_ban_hanh")),
            "loai": vb_loai,
            "chieu": vb_chieu,
            "co_quan_ban_hanh": str(vb_raw.get("co_quan_ban_hanh") or "").strip()[:255],
            "trich_yeu": vb_trich_yeu,
            "ghi_chu": str(vb_raw.get("ghi_chu") or "").strip()[:500],
        },
        "nhiem_vu": nhiem_vu_out,
        "moc_tien_do": moc_tien_do,
        "phan_tich": {
            "tom_tat": str(pt_raw.get("tom_tat") or "").strip()[:500],
            "luu_y": str(pt_raw.get("luu_y") or "").strip()[:500],
        },
        "danh_gia_6_ro": _danh_gia_6_ro_tu_ket_qua(nhiem_vu_out, has_dau_vao=has_dau_vao),
        "goi_y_chua_khop": goi_y_chua_khop,
    }


def _nhan_phuong_thuc(phuong_thuc_gui, attach_kind=""):
    if phuong_thuc_gui in ("pdf_file", "pdf_file_plain", "pdf_data_uri", "pdf_native"):
        return "Đã gửi trực tiếp tệp PDF"
    if phuong_thuc_gui in ("image", "image_plain", "image_native"):
        return "Đã gửi ảnh văn bản"
    if phuong_thuc_gui == "text_fallback" and attach_kind == "pdf":
        return "Văn bản trích xuất (API không hỗ trợ tệp PDF)"
    if phuong_thuc_gui == "text_fallback" and attach_kind == "image":
        return "Văn bản trích xuất (API không hỗ trợ ảnh)"
    if phuong_thuc_gui == "cli":
        return "Hermes CLI"
    if phuong_thuc_gui == "heuristic":
        return "Quy tắc cục bộ"
    return "Văn bản trích xuất"


def trich_xuat_nhiem_vu_tu_tep(
    uploaded_file=None,
    yeu_cau="",
    text_input="",
    filename="",
    ghi_de_llm=None,
    has_dau_vao=True,
):
    """Chạy Harness trích xuất: đọc tệp/văn bản -> gọi LLM trực tiếp hoặc Hermes -> chuẩn hoá 6 rõ."""
    t0 = time.monotonic()
    ds_can_bo = list(CanBo.objects.filter(con_cong_tac=True))
    ten_tep = os.path.basename(filename or (uploaded_file.name if uploaded_file else "") or "van-ban.txt")

    text_from_file = ""
    attachment = None
    if uploaded_file is not None:
        text_from_file = trich_xuat_van_ban_tho(uploaded_file, ten_tep)
        attachment = _chuan_bi_dinh_kem(uploaded_file, ten_tep, text_from_file)
        try:
            uploaded_file.seek(0)
        except OSError:
            pass

    text = "\n\n".join(p for p in (text_from_file.strip(), (text_input or "").strip()) if p).strip()

    cfg = lay_cau_hinh_llm_hieu_luc(ghi_de=ghi_de_llm)
    mode = cfg["mode"]
    sys_prompt = _build_system_prompt(cfg.get("chi_dan_them", ""))
    prompt = _build_prompt(text, ten_tep, yeu_cau, ds_can_bo, attachment=attachment)

    raw = None
    engine = ""
    warnings = []
    api_failed = False
    meta = {}
    phuong_thuc_gui = "heuristic"

    if mode in ("api", "http", "auto"):
        url_hieu_luc = _endpoint_hieu_luc(cfg)
        should_call_http = bool(url_hieu_luc) and (
            cfg["source"] != "env" or bool(cfg.get("api_url"))
        )
        if should_call_http:
            raw, err = goi_llm_api(
                prompt, system_prompt=sys_prompt, config=cfg, attachment=attachment, meta=meta
            )
            if raw is not None:
                phuong_thuc_gui = meta.get("phuong_thuc_gui") or "text"
                engine = f"{cfg['provider_label']} ({cfg['model']})"
            elif err:
                warnings.append(err)
                if mode == "api":
                    api_failed = True
        elif mode == "api":
            warnings.append("Chưa cấu hình đầy đủ Endpoint/API key cho chế độ API trực tiếp.")
            api_failed = True

    if raw is None and not api_failed:
        # CLI không đính kèm được tệp nhị phân: gửi văn bản đã trích xuất thay cho tệp PDF/ảnh
        prompt_cli = _build_prompt(text, ten_tep, yeu_cau, ds_can_bo, attachment=None) if attachment else prompt
        raw, w_cli, _ = _thu_hermes_cli(cfg, prompt_cli, sys_prompt, mode)
        warnings.extend(w_cli)
        if raw is not None:
            engine = "Hermes CLI"
            phuong_thuc_gui = "cli"

    if raw is None:
        raw = _trich_xuat_quy_tac(text, ten_tep, yeu_cau, ds_can_bo)
        engine = "Phân tích cục bộ" if cfg["source"] != "env" else "Phân tích cục bộ (Hermes CLI không khả dụng)"
        phuong_thuc_gui = "heuristic"
        if not text and not attachment:
            warnings.append(
                "Chưa đọc được chữ từ tệp (có thể là PDF scan hoặc ảnh). "
                "Cấu hình API LLM (Gemini/Claude/OpenAI) trong Quản trị → Cấu hình AI để trích xuất trực tiếp."
            )

    attach_kind = attachment.get("kind") if attachment else ""
    data = chuan_hoa_ket_qua(raw, ten_tep, ds_can_bo, has_dau_vao=has_dau_vao)
    return {
        "engine": engine,
        "warning": "; ".join(warnings),
        "api_failed": api_failed,
        "phuong_thuc_gui": phuong_thuc_gui,
        "nhan_phuong_thuc": _nhan_phuong_thuc(phuong_thuc_gui, attach_kind),
        "thoi_gian_giay": round(time.monotonic() - t0, 2),
        "suy_nghi": meta.get("suy_nghi", ""),
        "van_ban": data["van_ban"],
        "nhiem_vu": data["nhiem_vu"],
        "moc_tien_do": data["moc_tien_do"],
        "phan_tich": data["phan_tich"],
        "danh_gia_6_ro": data["danh_gia_6_ro"],
        "goi_y_chua_khop": data["goi_y_chua_khop"],
    }


def trich_xuat_thong_tin_van_ban(uploaded_file):
    """Trích xuất metadata cho biểu mẫu Văn bản mới (không tạo bản ghi CSDL)."""
    t0 = time.monotonic()
    ten_tep = os.path.basename(uploaded_file.name)
    text = trich_xuat_van_ban_tho(uploaded_file, ten_tep)
    attachment = _chuan_bi_dinh_kem(uploaded_file, ten_tep, text)
    try:
        uploaded_file.seek(0)
    except OSError:
        pass

    cfg = lay_cau_hinh_llm_hieu_luc()
    mode = cfg["mode"]
    raw = None
    engine = ""
    warnings = []
    api_failed = False
    meta = {}
    phuong_thuc_gui = "heuristic"

    if mode in ("api", "http", "auto"):
        url_hieu_luc = _endpoint_hieu_luc(cfg)
        should_call_http = bool(url_hieu_luc) and (
            cfg["source"] != "env" or bool(cfg.get("api_url"))
        )
        if should_call_http:
            prompt = _build_van_ban_prompt(text, ten_tep, attachment=attachment)
            raw, err = goi_llm_api(
                prompt,
                system_prompt=_build_system_prompt(cfg.get("chi_dan_them", "")),
                config=cfg,
                attachment=attachment,
                meta=meta,
            )
            if raw is not None:
                phuong_thuc_gui = meta.get("phuong_thuc_gui") or "text"
                engine = f"{cfg['provider_label']} ({cfg['model']})"
            elif err:
                warnings.append(err)
                if mode == "api":
                    api_failed = True
        elif mode == "api":
            warnings.append("Chưa cấu hình đầy đủ Endpoint/API key cho chế độ API trực tiếp.")
            api_failed = True

    if raw is None and not api_failed:
        raw, w_cli, _ = _thu_hermes_cli(
            cfg,
            _build_van_ban_prompt(text, ten_tep, attachment=None),
            _build_system_prompt(cfg.get("chi_dan_them", "")),
            mode,
        )
        warnings.extend(w_cli)
        if raw is not None:
            engine = "Hermes CLI"
            phuong_thuc_gui = "cli"

    if raw is None:
        raw = _trich_xuat_quy_tac(text, ten_tep, "", [])
        engine = "Phân tích cục bộ"
        phuong_thuc_gui = "heuristic"
        if not text and not attachment:
            warnings.append("Chưa đọc được chữ từ tệp (có thể là PDF scan hoặc ảnh).")

    attach_kind = attachment.get("kind") if attachment else ""
    data = chuan_hoa_ket_qua(raw, ten_tep, [])
    return {
        "engine": engine,
        "warning": "; ".join(warnings),
        "api_failed": api_failed,
        "phuong_thuc_gui": phuong_thuc_gui,
        "nhan_phuong_thuc": _nhan_phuong_thuc(phuong_thuc_gui, attach_kind),
        "thoi_gian_giay": round(time.monotonic() - t0, 2),
        "van_ban": data["van_ban"],
    }

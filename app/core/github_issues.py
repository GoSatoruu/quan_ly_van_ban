"""Tự động tạo hoặc cập nhật GitHub Issue khi hệ thống ghi nhận lỗi mức ERROR trở lên."""

import hashlib
import json
import logging
import os
import queue
import re
import subprocess
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

_log_noi_bo = logging.getLogger("qlvb.github_issues")
_dang_xu_ly = threading.local()

_HANG_DOI = queue.Queue(maxsize=50)
_KHOA_WORKER = threading.Lock()
_LUONG_WORKER = None
_COMMIT_SHA_CACHE = None

_BI_MAT_PATTERNS = (
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{16,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"(Authorization\s*:\s*(?:Bearer|token)\s+)[^\s\r\n]+", re.IGNORECASE),
    re.compile(r"(Cookie\s*:\s*)[^\r\n]+", re.IGNORECASE),
    re.compile(
        r"((?:password|passwd|mat_khau|secret|secret_key|token|api_key|apikey)\s*[=:]\s*['\"]?)[^\s,'\"&;\r\n]+",
        re.IGNORECASE,
    ),
)


def lay_cau_hinh_github():
    """Đọc cấu hình đẩy GitHub Issue từ Django settings."""
    labels_raw = getattr(settings, "GITHUB_ISSUE_LABELS", "auto-error,bug")
    if isinstance(labels_raw, str):
        labels = [x.strip() for x in labels_raw.split(",") if x.strip()]
    else:
        labels = [str(x).strip() for x in labels_raw if str(x).strip()]
    return {
        "enabled": bool(getattr(settings, "GITHUB_ISSUE_ENABLED", False)),
        "repo": str(getattr(settings, "GITHUB_ISSUE_REPO", "")).strip(),
        "token": str(getattr(settings, "GITHUB_ISSUE_TOKEN", "")).strip(),
        "labels": labels,
        "cooldown": max(0, int(getattr(settings, "GITHUB_ISSUE_COOLDOWN", 3600))),
        "max_per_hour": max(1, int(getattr(settings, "GITHUB_ISSUE_MAX_PER_HOUR", 10))),
        "api_base": str(getattr(settings, "GITHUB_ISSUE_API_BASE", "https://api.github.com")).rstrip("/"),
        "timeout": max(1, int(getattr(settings, "GITHUB_ISSUE_TIMEOUT", 8))),
    }


def _lay_commit_sha():
    """Lấy mã commit ngắn hiện tại của repo (cache trong tiến trình)."""
    global _COMMIT_SHA_CACHE
    if _COMMIT_SHA_CACHE is not None:
        return _COMMIT_SHA_CACHE
    try:
        repo_root = str(settings.BASE_DIR.parent)
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        _COMMIT_SHA_CACHE = res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        _COMMIT_SHA_CACHE = ""
    return _COMMIT_SHA_CACHE


def _rut_gon_duong_dan(text):
    """Thay đường dẫn tuyệt đối của repo bằng nhãn ngắn gọn để gọn và không lộ cấu trúc máy chủ."""
    if not text:
        return ""
    repo_root = str(settings.BASE_DIR.parent)
    app_root = str(settings.BASE_DIR)
    for goc, nhan in ((app_root, "<app>"), (repo_root, "<repo>")):
        text = text.replace(goc, nhan).replace(goc.replace("\\", "/"), nhan)
    return text


def che_du_lieu_nhay_cam(text):
    """Che SECRET_KEY, token, cookie và mật khẩu trước khi gửi nội dung lỗi lên GitHub."""
    if not text:
        return ""
    kq = str(text)
    for val in (
        getattr(settings, "SECRET_KEY", ""),
        getattr(settings, "GITHUB_ISSUE_TOKEN", ""),
        os.environ.get("CLOUDFLARE_TUNNEL_TOKEN", ""),
    ):
        if val and len(val) >= 8:
            kq = kq.replace(val, "[REDACTED]")
    for pat in _BI_MAT_PATTERNS:
        if pat.groups:
            kq = pat.sub(r"\1[REDACTED]", kq)
        else:
            kq = pat.sub("[REDACTED]", kq)
    return kq


def tao_fingerprint(record):
    """Sinh mã định danh ổn định (12 ký tự) cho mỗi nhóm lỗi để chống tạo issue trùng."""
    exc_name = ""
    frame_key = ""
    if record.exc_info and record.exc_info[0]:
        exc_type, _, exc_tb = record.exc_info
        exc_name = exc_type.__name__
        frames = traceback.extract_tb(exc_tb)
        if frames:
            repo_root = str(settings.BASE_DIR.parent)
            app_frames = [f for f in frames if repo_root in f.filename]
            target = app_frames[-1] if app_frames else frames[-1]
            frame_key = f"{_rut_gon_duong_dan(target.filename)}:{target.lineno}:{target.name}"
    if not frame_key:
        msg = re.sub(r"\d+", "#", record.getMessage())[:160]
        frame_key = msg
    raw = f"{record.name}|{exc_name}|{frame_key}"
    return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:12]


def tao_noi_dung_issue(record, fingerprint):
    """Tạo tiêu đề và nội dung Markdown sạch cho GitHub Issue từ LogRecord."""
    raw_msg = che_du_lieu_nhay_cam(_rut_gon_duong_dan(record.getMessage()))
    first_line = next((ln.strip() for ln in raw_msg.splitlines() if ln.strip()), "Lỗi hệ thống")
    prefix = f"[QLVB][{record.levelname}] "
    max_msg_len = 120 - len(prefix)
    short_msg = first_line[: max_msg_len - 1] + "…" if len(first_line) > max_msg_len else first_line
    title = f"{prefix}{short_msg}"

    tb_text = ""
    if record.exc_info and any(record.exc_info):
        tb_raw = "".join(traceback.format_exception(*record.exc_info))
        tb_text = che_du_lieu_nhay_cam(_rut_gon_duong_dan(tb_raw))[-3500:]

    req = getattr(record, "request", None)
    req_line = ""
    if req is not None:
        method = getattr(req, "method", "")
        path = che_du_lieu_nhay_cam(getattr(req, "path", ""))
        if method or path:
            req_line = f"- **Request:** `{method} {path}`"

    commit = _lay_commit_sha()
    thoi_gian = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S %z")
    parts = [
        f"<!-- fingerprint:{fingerprint} -->",
        f"- **Thời điểm:** `{thoi_gian}`",
        f"- **Logger:** `{record.name}` (`{record.levelname}`)",
        f"- **Fingerprint:** `fingerprint:{fingerprint}`",
    ]
    if commit:
        parts.append(f"- **Commit:** `{commit}`")
    if req_line:
        parts.append(req_line)
    parts.append("")
    parts.append("### Thông báo lỗi")
    parts.append("```text")
    parts.append(raw_msg[:1500])
    parts.append("```")
    if tb_text:
        parts.append("")
        parts.append("### Traceback")
        parts.append("```python")
        parts.append(tb_text)
        parts.append("```")
    body = "\n".join(parts)[:6000]
    return title, body


def kiem_tra_han_muc(fingerprint, cfg):
    """Kiểm tra cooldown theo fingerprint và giới hạn số issue mỗi giờ."""
    try:
        hour_key = f"gh_issue:hour:{timezone.now().strftime('%Y%m%d%H')}"
        count = cache.get(hour_key, 0)
        if int(count) >= cfg["max_per_hour"]:
            return False, "hourly_limit"

        if cfg["cooldown"] > 0:
            fp_key = f"gh_issue:fp:{fingerprint}"
            if not cache.add(fp_key, 1, timeout=cfg["cooldown"]):
                return False, "cooldown"

        if cache.add(hour_key, 1, timeout=3600) is False:
            try:
                cache.incr(hour_key)
            except ValueError:
                cache.set(hour_key, int(count) + 1, timeout=3600)
        return True, "ok"
    except Exception:
        return True, "cache_bypass"


def _goi_github_api(method, url, token, timeout, payload=None):
    """Gọi GitHub REST API trả về dict/list JSON."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "QLVB-AutoIssue/1.0",
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw else {}


def gui_issue_len_github(title, body, fingerprint, cfg=None):
    """Tìm issue mở có cùng fingerprint để comment, hoặc tạo issue mới trên GitHub."""
    cfg = cfg or lay_cau_hinh_github()
    repo = cfg["repo"]
    token = cfg["token"]
    api_base = cfg["api_base"]
    timeout = cfg["timeout"]
    if not repo or not token:
        return {"ok": False, "error": "Thiếu GITHUB_ISSUE_REPO hoặc GITHUB_ISSUE_TOKEN."}

    try:
        q = f'repo:{repo} is:issue is:open "fingerprint:{fingerprint}"'
        search_url = f"{api_base}/search/issues?{urllib.parse.urlencode({'q': q, 'per_page': 1})}"
        search_res = _goi_github_api("GET", search_url, token, timeout)
        items = search_res.get("items") or []
        if items:
            number = items[0]["number"]
            comment_url = f"{api_base}/repos/{repo}/issues/{number}/comments"
            thoi_gian = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S %z")
            comment_body = f"Lỗi tái diễn lúc `{thoi_gian}` (`fingerprint:{fingerprint}`):\n\n{body}"[:6000]
            res = _goi_github_api("POST", comment_url, token, timeout, {"body": comment_body})
            return {"ok": True, "action": "commented", "number": number, "url": res.get("html_url", "")}

        create_url = f"{api_base}/repos/{repo}/issues"
        payload = {"title": title, "body": body}
        if cfg["labels"]:
            payload["labels"] = cfg["labels"]
        try:
            res = _goi_github_api("POST", create_url, token, timeout, payload)
        except urllib.error.HTTPError as e:
            if e.code == 422 and "labels" in payload:
                payload.pop("labels", None)
                res = _goi_github_api("POST", create_url, token, timeout, payload)
            else:
                raise
        return {
            "ok": True,
            "action": "created",
            "number": res.get("number"),
            "url": res.get("html_url", ""),
        }
    except urllib.error.HTTPError as e:
        err_detail = ""
        try:
            err_detail = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        _log_noi_bo.warning("GitHub API HTTP %s khi đẩy issue %s: %s", e.code, fingerprint, err_detail)
        return {"ok": False, "error": f"HTTP {e.code}: {err_detail or e.reason}"}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as e:
        _log_noi_bo.warning("Không gửi được GitHub issue %s: %s", fingerprint, e)
        return {"ok": False, "error": str(e)}


def _chay_worker():
    """Vòng lặp nền lấy các tác vụ tạo issue từ hàng đợi để không chặn request web."""
    while True:
        item = _HANG_DOI.get()
        try:
            if item is None:
                return
            title, body, fingerprint, cfg = item
            gui_issue_len_github(title, body, fingerprint, cfg)
        except Exception as e:
            _log_noi_bo.warning("Lỗi worker GitHub issue: %s", e)
        finally:
            _HANG_DOI.task_done()


def _dam_bao_worker():
    global _LUONG_WORKER
    with _KHOA_WORKER:
        if _LUONG_WORKER is None or not _LUONG_WORKER.is_alive():
            _LUONG_WORKER = threading.Thread(target=_chay_worker, name="qlvb-github-issue", daemon=True)
            _LUONG_WORKER.start()


def cho_xu_ly_xong(timeout=5):
    """Chờ hàng đợi gửi GitHub issue xử lý xong (dùng trong test hoặc CLI)."""
    import time

    han = time.monotonic() + timeout
    while _HANG_DOI.unfinished_tasks > 0 and time.monotonic() < han:
        time.sleep(0.02)
    return _HANG_DOI.unfinished_tasks == 0


def kiem_tra_ket_noi_github(tao_thu=False):
    """Kiểm tra token và quyền truy cập GitHub Issues của repository đã cấu hình."""
    cfg = lay_cau_hinh_github()
    if not cfg["repo"]:
        return {"ok": False, "error": "Chưa cấu hình GITHUB_ISSUE_REPO."}
    if not cfg["token"]:
        return {"ok": False, "error": "Chưa cấu hình GITHUB_ISSUE_TOKEN."}

    repo_url = f"{cfg['api_base']}/repos/{cfg['repo']}"
    try:
        info = _goi_github_api("GET", repo_url, cfg["token"], cfg["timeout"])
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"GitHub HTTP {e.code}: {e.reason}"}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"ok": False, "error": str(e)}

    if info.get("has_issues") is False:
        return {"ok": False, "error": f"Repository {cfg['repo']} đang tắt tính năng Issues."}

    kq = {
        "ok": True,
        "repo": info.get("full_name", cfg["repo"]),
        "private": bool(info.get("private")),
        "enabled": cfg["enabled"],
    }
    if tao_thu:
        fp = "test-kiem-tra"
        thoi_gian = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S %z")
        res = gui_issue_len_github(
            "[QLVB][TEST] Kiểm tra kết nối tự động báo lỗi GitHub Issue",
            f"<!-- fingerprint:{fp} -->\nKiểm tra kết nối từ máy chủ lúc `{thoi_gian}`.\n`fingerprint:{fp}`",
            fp,
            cfg,
        )
        if not res.get("ok"):
            return res
        kq["issue"] = res
    return kq


class GitHubIssueHandler(logging.Handler):
    """Logging handler mức ERROR+: tự động đẩy lỗi lên GitHub Issue ở luồng nền."""

    def __init__(self, level=logging.ERROR, dong_bo=False):
        super().__init__(level=level)
        self.dong_bo = dong_bo

    def emit(self, record):
        if getattr(_dang_xu_ly, "active", False):
            return
        if record.levelno < logging.ERROR:
            return
        if record.name == "qlvb.github_issues" or record.name.startswith("qlvb.github_issues."):
            return
        _dang_xu_ly.active = True
        try:
            cfg = lay_cau_hinh_github()
            if not cfg["enabled"] or not cfg["token"] or not cfg["repo"]:
                return
            fingerprint = tao_fingerprint(record)
            allowed, _ = kiem_tra_han_muc(fingerprint, cfg)
            if not allowed:
                return
            title, body = tao_noi_dung_issue(record, fingerprint)
            if self.dong_bo:
                gui_issue_len_github(title, body, fingerprint, cfg)
                return
            _dam_bao_worker()
            try:
                _HANG_DOI.put_nowait((title, body, fingerprint, cfg))
            except queue.Full:
                _log_noi_bo.warning("Hàng đợi gửi GitHub issue đã đầy, bỏ qua lỗi %s.", fingerprint)
        except Exception as e:
            _log_noi_bo.warning("Lỗi khi chuẩn bị gửi GitHub issue: %s", e)
        finally:
            _dang_xu_ly.active = False

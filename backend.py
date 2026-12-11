# -*- coding: utf-8 -*-
"""MultiProfile Browser Hub - Cross-Platform Isolated Browser Workspace
======================================================================
Open-source multi-profile Chromium workspace manager (Windows / macOS / Linux):
- Portable relative-path storage for easy cross-machine migration
- Isolated User-Data-Dir sandboxes with independent remote debugging ports
- Configurable browser environment parameters (UA / Screen / Language / WebGL / Canvas / Audio / WebRTC)
- Local TOTP (2FA) token generator vault
- Standard HTTP / HTTPS / SOCKS5 proxy configuration & connectivity tester
- Profile cloning, batch import/export, JSON backup/restore, cookie summary & cache reset
"""

import asyncio
import json
import os
import platform
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cdp_helper import (
    close_browser_via_cdp,
    maintain_cdp_environment,
    test_proxy_connectivity,
)

try:
    import pyotp
except ImportError:
    pyotp = None

# ----------------- Paths -----------------
APP_DIR = Path(__file__).parent.resolve()
DATA_DIR = APP_DIR / "data"
PROFILES_DIR = DATA_DIR / "profiles"
STATIC_DIR = APP_DIR / "static"
LOGS_DIR = DATA_DIR / "logs"
PROFILES_FILE = DATA_DIR / "profiles.json"
SETTINGS_FILE = DATA_DIR / "settings.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
PROFILES_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

CATEGORY_DEFAULT_URLS = {
    "web": "https://example.com",
    "dev": "http://localhost:3000",
    "qa": "https://httpbin.org/headers",
    "work": "https://github.com",
    "custom": "about:blank",
}

# ----------------- FastAPI Init -----------------
app = FastAPI(title="MultiProfile Browser Hub", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ----------------- Settings -----------------
DEFAULT_SETTINGS = {
    "port": 9720,
    "default_proxy_mode": "direct",  # direct | custom
    "default_proxy_server": "",
    "default_landing_page": "https://example.com",
    "auto_stagger_delay_ms": 1200,
    "theme": "dark",
    "browser_executable": "",
}


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return {**DEFAULT_SETTINGS, **data}
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()


def save_settings(s: dict):
    merged = {**DEFAULT_SETTINGS, **(s or {})}
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)


# ----------------- Cross-Platform Browser Discovery -----------------
def _find_windows_registry_browser(exe_name: str) -> Optional[str]:
    if sys.platform != "win32":
        return None
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for sub in (
                rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                rf"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
            ):
                try:
                    with winreg.OpenKey(root, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "")
                        if val and os.path.exists(val):
                            return val
                except OSError:
                    pass
    except Exception:
        pass
    return None


def get_chrome_exe(custom_path: Optional[str] = None) -> str:
    """Detect installed Chromium-based browser across Windows, macOS, and Linux."""
    if not custom_path:
        custom_path = load_settings().get("browser_executable", "")
    if custom_path and os.path.exists(custom_path):
        return custom_path

    if sys.platform == "win32":
        candidates = [
            os.path.expandvars(r"%PROGRAMFILES%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%PROGRAMFILES(X86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%PROGRAMFILES(X86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Chromium\Application\chrome.exe"),
        ]
        for c in candidates:
            if c and os.path.exists(c):
                return c
        for exe_name in ("chrome.exe", "msedge.exe", "brave.exe"):
            reg_hit = _find_windows_registry_browser(exe_name)
            if reg_hit:
                return reg_hit
        for exe_name in ("chrome", "msedge", "chromium", "brave"):
            found = shutil.which(exe_name)
            if found:
                return found
        return ""

    if sys.platform == "darwin":
        home = str(Path.home())
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            f"{home}/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            f"{home}/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
        for c in candidates:
            if os.path.exists(c):
                return c
        for exe_name in ("google-chrome", "chromium", "microsoft-edge"):
            found = shutil.which(exe_name)
            if found:
                return found
        return ""

    for exe_name in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "brave-browser",
    ):
        found = shutil.which(exe_name)
        if found:
            return found
    return ""


# ----------------- Models -----------------
class EnvironmentConfig(BaseModel):
    os: Optional[str] = "Windows"
    ua: Optional[str] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    )
    screen: Optional[str] = "1920x1080"
    lang: Optional[str] = "en-US,en;q=0.9"
    canvas_noise: Optional[bool] = True
    webgl_vendor: Optional[str] = "Google Inc. (NVIDIA)"
    audio_noise: Optional[bool] = True
    webrtc: Optional[str] = "disable_non_proxied_udp"
    hardware_concurrency: Optional[int] = 8
    device_memory: Optional[int] = 8


class ProfileItem(BaseModel):
    id: Optional[str] = None
    name: str
    group: Optional[str] = "默认"
    category: Optional[str] = "web"
    start_url: Optional[str] = "https://example.com"
    username: Optional[str] = ""
    password: Optional[str] = ""
    twofa_secret: Optional[str] = ""
    proxy_mode: Optional[str] = "direct"  # direct | custom
    proxy_server: Optional[str] = ""
    environment: Optional[EnvironmentConfig] = None
    user_data_dir: Optional[str] = ""
    notes: Optional[str] = ""


class BatchImportRequest(BaseModel):
    raw_text: str
    group: Optional[str] = "批量导入"
    category: Optional[str] = "web"
    start_url: Optional[str] = "https://example.com"
    proxy_mode: Optional[str] = "direct"
    proxy_server: Optional[str] = ""
    os_type: Optional[str] = "Auto"


class BatchActionRequest(BaseModel):
    ids: List[str]
    purge_data: Optional[bool] = False


class BatchUpdateRequest(BaseModel):
    ids: List[str]
    group: Optional[str] = None
    proxy_mode: Optional[str] = None
    proxy_server: Optional[str] = None
    start_url: Optional[str] = None


class ActionRequest(BaseModel):
    id: str


class ProxyTestRequest(BaseModel):
    proxy_server: str


class ExportRequest(BaseModel):
    ids: Optional[List[str]] = None
    format: Optional[str] = "text"


class ImportJsonRequest(BaseModel):
    profiles: List[dict]
    overwrite_existing: Optional[bool] = False


# ----------------- Runtime Tracking -----------------
running_processes: Dict[str, Dict[str, Any]] = {}
last_ui_heartbeat: float = time.time()
profiles_lock = asyncio.Lock()
_COOKIE_CACHE: Dict[str, Dict[str, Any]] = {}


# ----------------- Helpers -----------------
def default_os_for_host() -> str:
    return "Mac" if sys.platform == "darwin" else "Windows"


def generate_random_environment(os_type: str = "Auto") -> EnvironmentConfig:
    if os_type in ("Auto", "", None):
        os_type = default_os_for_host()
    elif os_type == "Random":
        os_type = random.choice(["Windows", "Mac"])

    screens = ["1920x1080", "1920x1080", "1440x900", "1536x864", "1680x1050", "2560x1440"]
    chrome_versions = [
        "128.0.6613.138",
        "129.0.6668.100",
        "130.0.6723.92",
        "131.0.6778.86",
        "132.0.6834.110",
    ]
    ver = random.choice(chrome_versions)

    if os_type == "Mac":
        ua = (
            f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{ver} Safari/537.36"
        )
        webgl_vendors = [
            "Google Inc. (Apple M1)",
            "Google Inc. (Apple M2)",
            "Google Inc. (Apple M3)",
        ]
    else:
        os_type = "Windows"
        ua = (
            f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{ver} Safari/537.36"
        )
        webgl_vendors = [
            "Google Inc. (NVIDIA)",
            "Google Inc. (NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0)",
            "Google Inc. (Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0)",
            "Google Inc. (AMD Radeon RX 6700 XT Direct3D11 vs_5_0 ps_5_0)",
        ]

    return EnvironmentConfig(
        os=os_type,
        ua=ua,
        screen=random.choice(screens),
        lang="en-US,en;q=0.9",
        canvas_noise=True,
        webgl_vendor=random.choice(webgl_vendors),
        audio_noise=True,
        webrtc="disable_non_proxied_udp",
        hardware_concurrency=random.choice([4, 8, 8, 12, 16]),
        device_memory=random.choice([8, 8, 16]),
    )


def _portable_rel_path(profile_id: str) -> str:
    return f"data/profiles/profile_{profile_id}"


def _is_abs_path(raw_path: str) -> bool:
    if not raw_path:
        return False
    if raw_path.startswith("/") or raw_path.startswith("\\"):
        return True
    if len(raw_path) >= 3 and raw_path[1] == ":" and raw_path[2] in ("\\", "/"):
        return True
    return False


def get_profile_data_dir(profile_id: str, custom_path: Optional[str] = "") -> Path:
    if custom_path:
        norm = custom_path.replace("\\", "/")
        if not _is_abs_path(custom_path):
            p = (APP_DIR / norm).resolve()
            p.mkdir(parents=True, exist_ok=True)
            return p
        p = Path(custom_path)
        if p.exists():
            return p
    target = (PROFILES_DIR / f"profile_{profile_id}").resolve()
    target.mkdir(parents=True, exist_ok=True)
    return target


def clean_profile_locks(profile_dir: Path):
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
        f = profile_dir / name
        if f.exists() or f.is_symlink():
            try:
                f.unlink()
            except Exception:
                pass


def _is_port_free(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", port))
            return True
    except OSError:
        return False


def allocate_debug_port(preferred_base: int = 9400) -> int:
    used_ports = {
        info.get("port")
        for info in running_processes.values()
        if info.get("proc") and info["proc"].poll() is None
    }
    for candidate in range(preferred_base, preferred_base + 500):
        if candidate not in used_ports and _is_port_free(candidate):
            return candidate
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get_profile_cookies_summary(profile_dir: Path) -> Dict[str, Any]:
    """Read local SQLite cookie counts and domains with fast lock pre-check and mtime cache."""
    total = 0
    domains: Dict[str, int] = {}

    for sub in ["Default", ""]:
        for name in ["Cookies", "Network/Cookies"]:
            p = profile_dir / sub / name if sub else profile_dir / name
            if not p.exists():
                continue
            try:
                st = p.stat()
                cache_key = str(p)
                sig = (st.st_mtime_ns, st.st_size)
                cached = _COOKIE_CACHE.get(cache_key)
                if cached and cached["sig"] == sig:
                    total += cached["total"]
                    for k, v in cached["domains"].items():
                        domains[k] = domains.get(k, 0) + v
                    continue

                try:
                    with open(p, "rb") as test_f:
                        test_f.read(1)
                except PermissionError:
                    if cached:
                        total += cached["total"]
                        for k, v in cached["domains"].items():
                            domains[k] = domains.get(k, 0) + v
                    continue

                file_total = 0
                file_domains: Dict[str, int] = {}
                conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=0.15)
                cur = conn.cursor()
                cur.execute("SELECT host_key, count(*) FROM cookies GROUP BY host_key ORDER BY count(*) DESC LIMIT 40")
                for host, cnt in cur.fetchall():
                    file_domains[host] = file_domains.get(host, 0) + cnt
                    file_total += cnt
                conn.close()

                _COOKIE_CACHE[cache_key] = {"sig": sig, "total": file_total, "domains": file_domains}
                total += file_total
                for k, v in file_domains.items():
                    domains[k] = domains.get(k, 0) + v
            except Exception:
                pass

    return {"total": total, "domains": domains}


def _normalize_profile_paths(profiles: List[dict]) -> bool:
    changed = False
    for p in profiles:
        pid_str = str(p.get("id", ""))
        if not pid_str:
            continue
        raw_dir = p.get("user_data_dir", "") or ""
        if not raw_dir or (_is_abs_path(raw_dir) and not Path(raw_dir).exists()):
            rel = _portable_rel_path(pid_str)
            (APP_DIR / rel).mkdir(parents=True, exist_ok=True)
            p["user_data_dir"] = rel
            changed = True
    return changed


def load_profiles() -> List[dict]:
    if not PROFILES_FILE.exists():
        save_profiles([])
        return []
    try:
        with open(PROFILES_FILE, "r", encoding="utf-8") as f:
            profiles = json.load(f)
        if not isinstance(profiles, list):
            return []
        if _normalize_profile_paths(profiles):
            save_profiles(profiles)
        return profiles
    except Exception:
        return []


def save_profiles(profiles: List[dict]):
    with open(PROFILES_FILE, "w", encoding="utf-8") as f:
        json.dump(profiles, f, ensure_ascii=False, indent=2)


def generate_next_id(profiles: List[dict]) -> str:
    existing = {str(p.get("id")) for p in profiles}
    max_num = 0
    for eid in existing:
        if eid.isdigit():
            max_num = max(max_num, int(eid))
    candidate = max_num + 1
    while str(candidate) in existing:
        candidate += 1
    return str(candidate)


def calculate_totp(secret: str) -> dict:
    clean_secret = (secret or "").strip().replace(" ", "").upper()
    if not clean_secret:
        return {"code": "", "remaining": 0, "error": "密钥为空"}
    try:
        remaining = 30 - (int(time.time()) % 30)
        if pyotp:
            code = pyotp.TOTP(clean_secret).now()
            return {"code": code, "remaining": remaining}
        import base64
        import hashlib
        import hmac
        import struct

        padding = len(clean_secret) % 8
        if padding:
            clean_secret += "=" * (8 - padding)
        key = base64.b32decode(clean_secret, casefold=True)
        t = int(time.time() // 30)
        msg = struct.pack(">Q", t)
        h = hmac.new(key, msg, hashlib.sha1).digest()
        o = h[19] & 15
        token = (struct.unpack(">I", h[o : o + 4])[0] & 0x7FFFFFFF) % 1000000
        return {"code": f"{token:06d}", "remaining": remaining}
    except Exception as e:
        return {"code": "", "remaining": 0, "error": str(e)}


def _refresh_process_states(profiles: List[dict]) -> int:
    active_count = 0
    for p in profiles:
        pid_str = str(p.get("id"))
        if pid_str in running_processes:
            info = running_processes[pid_str]
            proc: subprocess.Popen = info.get("proc")
            if proc and proc.poll() is None:
                p["is_running"] = True
                p["pid"] = proc.pid
                p["port"] = info.get("port")
                active_count += 1
            else:
                running_processes.pop(pid_str, None)
                p["is_running"] = False
        else:
            p["is_running"] = False
    return active_count


def _spawn_cdp_env_task(port: int, pid_str: str, env_cfg: dict, proc: subprocess.Popen):
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(maintain_cdp_environment(port, pid_str, env_cfg, proc))
    except RuntimeError:
        def _runner():
            asyncio.run(maintain_cdp_environment(port, pid_str, env_cfg, proc))
        threading.Thread(target=_runner, daemon=True).start()


# ----------------- API Routes -----------------
@app.get("/")
def get_workbench():
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse("<h2>MultiProfile Browser Hub is ready.</h2>")


@app.get("/api/health")
def health_check():
    return {"success": True, "app_id": "multiprofile-browser-hub", "version": "1.0.0"}


@app.post("/api/ui/heartbeat")
def ui_heartbeat():
    global last_ui_heartbeat
    last_ui_heartbeat = time.time()
    return {"success": True}


@app.get("/api/status")
def get_system_status():
    profiles = load_profiles()
    active_count = _refresh_process_states(profiles)
    settings = load_settings()
    chrome_exe = get_chrome_exe(settings.get("browser_executable"))
    return {
        "success": True,
        "app_id": "multiprofile-browser-hub",
        "version": "1.0.0",
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "python_version": platform.python_version(),
        "total_profiles": len(profiles),
        "active_windows": active_count,
        "chrome_exe": chrome_exe,
        "chrome_available": bool(chrome_exe),
        "profiles_dir": str(PROFILES_DIR.resolve()),
        "app_dir": str(APP_DIR),
        "settings": settings,
    }


@app.get("/api/system/diagnostics")
def get_system_diagnostics():
    settings = load_settings()
    chrome_exe = get_chrome_exe(settings.get("browser_executable"))
    return {
        "success": True,
        "os": platform.system(),
        "platform": sys.platform,
        "machine": platform.machine(),
        "python": sys.executable,
        "python_version": platform.python_version(),
        "app_dir": str(APP_DIR),
        "profiles_dir": str(PROFILES_DIR.resolve()),
        "logs_dir": str(LOGS_DIR.resolve()),
        "chrome_exe": chrome_exe or "未检测到 Chrome / Edge / Chromium",
        "chrome_available": bool(chrome_exe),
        "pyotp_mode": "pyotp" if pyotp else "builtin-hmac",
    }


@app.get("/api/profiles")
def list_profiles():
    profiles = load_profiles()
    _refresh_process_states(profiles)
    for p in profiles:
        pid_str = str(p["id"])
        p_dir = get_profile_data_dir(pid_str, p.get("user_data_dir"))
        summary = get_profile_cookies_summary(p_dir)
        p["cookies_count"] = summary["total"]
        p["has_data"] = summary["total"] > 0
        sec = p.get("twofa_secret", "")
        p["twofa_info"] = calculate_totp(sec) if sec else None
    return {"success": True, "profiles": profiles}


@app.post("/api/profiles/add")
async def add_profile(req: ProfileItem):
    async with profiles_lock:
        profiles = load_profiles()
        new_id = generate_next_id(profiles)
        rel_dir = _portable_rel_path(new_id)
        (APP_DIR / rel_dir).mkdir(parents=True, exist_ok=True)

        env_cfg = (
            req.environment.model_dump()
            if req.environment
            else generate_random_environment().model_dump()
        )
        default_url = CATEGORY_DEFAULT_URLS.get(req.category or "web", "https://example.com")
        settings = load_settings()

        new_profile = {
            "id": new_id,
            "name": req.name or f"Profile-{new_id}",
            "group": req.group or "默认",
            "category": req.category or "web",
            "start_url": req.start_url or default_url,
            "username": req.username or "",
            "password": req.password or "",
            "twofa_secret": req.twofa_secret or "",
            "proxy_mode": req.proxy_mode or settings.get("default_proxy_mode", "direct"),
            "proxy_server": req.proxy_server or settings.get("default_proxy_server", ""),
            "environment": env_cfg,
            "user_data_dir": rel_dir,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_used": None,
            "notes": req.notes or "",
        }
        profiles.append(new_profile)
        save_profiles(profiles)
        return {"success": True, "profile": new_profile}


@app.post("/api/profiles/clone")
async def clone_profile(req: ActionRequest):
    async with profiles_lock:
        profiles = load_profiles()
        src = next((p for p in profiles if str(p["id"]) == str(req.id)), None)
        if not src:
            return {"success": False, "error": "源配置不存在"}

        new_id = generate_next_id(profiles)
        rel_dir = _portable_rel_path(new_id)
        (APP_DIR / rel_dir).mkdir(parents=True, exist_ok=True)
        os_type = (src.get("environment") or {}).get("os", "Auto")

        cloned = {
            **json.loads(json.dumps(src)),
            "id": new_id,
            "name": f"{src.get('name', 'Profile')}-Copy",
            "environment": generate_random_environment(os_type).model_dump(),
            "user_data_dir": rel_dir,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_used": None,
        }
        profiles.append(cloned)
        save_profiles(profiles)
        return {"success": True, "profile": cloned}


@app.post("/api/profiles/update")
async def update_profile(req: ProfileItem):
    if not req.id:
        return {"success": False, "error": "缺少 profile ID"}

    async with profiles_lock:
        profiles = load_profiles()
        found = False
        for p in profiles:
            if str(p["id"]) == str(req.id):
                p["name"] = req.name
                p["group"] = req.group or p.get("group", "默认")
                p["category"] = req.category or p.get("category", "web")
                p["start_url"] = req.start_url or p.get("start_url", "")
                p["username"] = req.username or ""
                p["password"] = req.password or ""
                p["twofa_secret"] = req.twofa_secret or ""
                p["proxy_mode"] = req.proxy_mode or "direct"
                p["proxy_server"] = req.proxy_server or ""
                p["notes"] = req.notes or ""
                if req.environment:
                    p["environment"] = req.environment.model_dump()
                found = True
                break

        if not found:
            return {"success": False, "error": "未找到对应配置"}

        save_profiles(profiles)
        return {"success": True}


@app.post("/api/profiles/batch-update")
async def batch_update_profiles(req: BatchUpdateRequest):
    id_set = {str(x) for x in req.ids}
    async with profiles_lock:
        profiles = load_profiles()
        updated = 0
        for p in profiles:
            if str(p.get("id")) in id_set:
                if req.group is not None and req.group.strip():
                    p["group"] = req.group.strip()
                if req.proxy_mode is not None and req.proxy_mode.strip():
                    p["proxy_mode"] = req.proxy_mode.strip()
                if req.proxy_server is not None:
                    p["proxy_server"] = req.proxy_server.strip()
                if req.start_url is not None and req.start_url.strip():
                    p["start_url"] = req.start_url.strip()
                updated += 1
        save_profiles(profiles)
        return {"success": True, "updated": updated}


@app.get("/api/profiles/{profile_id}/cookies")
def get_profile_cookies_info(profile_id: str):
    profiles = load_profiles()
    prof = next((p for p in profiles if str(p["id"]) == str(profile_id)), None)
    if not prof:
        return {"success": False, "error": "配置不存在"}
    p_dir = get_profile_data_dir(profile_id, prof.get("user_data_dir"))
    summary = get_profile_cookies_summary(p_dir)
    return {"success": True, "id": profile_id, "name": prof.get("name"), **summary}


@app.post("/api/profiles/{profile_id}/clear-cache")
async def clear_profile_cache(profile_id: str):
    if profile_id in running_processes:
        await close_browser_profile(ActionRequest(id=profile_id))

    profiles = load_profiles()
    prof = next((p for p in profiles if str(p["id"]) == str(profile_id)), None)
    if not prof:
        return {"success": False, "error": "配置不存在"}
    p_dir = get_profile_data_dir(profile_id, prof.get("user_data_dir"))
    if p_dir.exists():
        shutil.rmtree(p_dir, ignore_errors=True)
        p_dir.mkdir(parents=True, exist_ok=True)
    return {"success": True, "message": f"已清空 {prof.get('name')} 的本地浏览器缓存"}


@app.post("/api/profiles/delete")
async def delete_profile(req: ActionRequest, purge_data: bool = False):
    return await _delete_profiles_impl([str(req.id)], purge_data=purge_data)


@app.post("/api/profiles/batch-delete")
async def batch_delete_profiles(req: BatchActionRequest):
    return await _delete_profiles_impl([str(i) for i in req.ids], purge_data=bool(req.purge_data))


async def _delete_profiles_impl(ids: List[str], purge_data: bool = False):
    id_set = set(ids)
    async with profiles_lock:
        for pid_str in id_set:
            if pid_str in running_processes:
                info = running_processes.pop(pid_str, None)
                proc = info.get("proc") if info else None
                if proc:
                    try:
                        proc.terminate()
                    except Exception:
                        pass

        profiles = load_profiles()
        deleted_items = []
        new_list = []
        for p in profiles:
            if str(p["id"]) in id_set:
                deleted_items.append(p)
            else:
                new_list.append(p)
        save_profiles(new_list)

        if purge_data:
            for d in deleted_items:
                p_dir = get_profile_data_dir(str(d["id"]), d.get("user_data_dir"))
                if p_dir.exists():
                    shutil.rmtree(p_dir, ignore_errors=True)

        return {"success": True, "deleted_count": len(deleted_items)}


@app.post("/api/profiles/batch-import")
async def batch_import(req: BatchImportRequest):
    lines = [l.strip() for l in req.raw_text.splitlines() if l.strip()]
    if not lines:
        return {"success": False, "error": "输入内容为空"}

    cat = req.category or "web"
    start_url = req.start_url or CATEGORY_DEFAULT_URLS.get(cat, "https://example.com")
    imported = []

    async with profiles_lock:
        profiles = load_profiles()
        for line in lines:
            username, password, twofa_secret = "", "", ""
            if "----" in line:
                parts = [p.strip() for p in line.split("----")]
            elif "\t" in line:
                parts = [p.strip() for p in line.split("\t")]
            elif ":" in line and not line.startswith("http"):
                parts = [p.strip() for p in line.split(":")]
            elif "," in line:
                parts = [p.strip() for p in line.split(",")]
            else:
                parts = [line]

            if len(parts) >= 1:
                username = parts[0]
            if len(parts) >= 2:
                password = parts[1]
            if len(parts) >= 3:
                twofa_secret = parts[2]

            new_id = generate_next_id(profiles)
            rel_dir = _portable_rel_path(new_id)
            (APP_DIR / rel_dir).mkdir(parents=True, exist_ok=True)
            pname = username.split("@")[0] if "@" in username else (username or f"Profile-{new_id}")

            item = {
                "id": new_id,
                "name": pname,
                "group": req.group or "批量导入",
                "category": cat,
                "start_url": start_url,
                "username": username,
                "password": password,
                "twofa_secret": twofa_secret,
                "proxy_mode": req.proxy_mode or "direct",
                "proxy_server": req.proxy_server or "",
                "environment": generate_random_environment(req.os_type or "Auto").model_dump(),
                "user_data_dir": rel_dir,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "last_used": None,
                "notes": "批量导入创建",
            }
            profiles.append(item)
            imported.append(item)

        save_profiles(profiles)
        return {"success": True, "count": len(imported), "profiles": imported}


@app.post("/api/profiles/export")
def export_profiles(req: ExportRequest):
    profiles = load_profiles()
    if req.ids:
        id_set = {str(x) for x in req.ids}
        selected = [p for p in profiles if str(p.get("id")) in id_set]
    else:
        selected = profiles

    if req.format == "json":
        return {"success": True, "format": "json", "count": len(selected), "content": json.dumps(selected, ensure_ascii=False, indent=2)}

    lines = []
    for p in selected:
        u = p.get("username", "")
        pw = p.get("password", "")
        sec = p.get("twofa_secret", "")
        if sec:
            lines.append(f"{u}----{pw}----{sec}")
        elif pw:
            lines.append(f"{u}----{pw}")
        elif u:
            lines.append(u)
        else:
            lines.append(p.get("name", ""))
    return {"success": True, "format": "text", "count": len(lines), "content": "\n".join(lines)}


@app.post("/api/profiles/import-json")
async def import_profiles_json(req: ImportJsonRequest):
    async with profiles_lock:
        profiles = load_profiles()
        existing_by_id = {str(p["id"]): i for i, p in enumerate(profiles)}
        added = 0
        updated = 0
        for raw in req.profiles:
            if not isinstance(raw, dict):
                continue
            item = dict(raw)
            pid = str(item.get("id") or "")
            if pid and pid in existing_by_id:
                if req.overwrite_existing:
                    profiles[existing_by_id[pid]] = item
                    updated += 1
                else:
                    pid = generate_next_id(profiles)
                    item["id"] = pid
                    item["user_data_dir"] = _portable_rel_path(pid)
                    (APP_DIR / item["user_data_dir"]).mkdir(parents=True, exist_ok=True)
                    profiles.append(item)
                    added += 1
            else:
                if not pid:
                    pid = generate_next_id(profiles)
                    item["id"] = pid
                item["user_data_dir"] = _portable_rel_path(pid)
                (APP_DIR / item["user_data_dir"]).mkdir(parents=True, exist_ok=True)
                profiles.append(item)
                existing_by_id[pid] = len(profiles) - 1
                added += 1

        _normalize_profile_paths(profiles)
        save_profiles(profiles)
        return {"success": True, "added": added, "updated": updated}


# ----------------- Browser Launch & Control -----------------
@app.post("/api/browser/launch")
async def launch_browser_profile(req: ActionRequest):
    profiles = load_profiles()
    profile = next((p for p in profiles if str(p["id"]) == str(req.id)), None)
    if not profile:
        return {"success": False, "error": "配置不存在"}

    pid_str = str(req.id)
    if pid_str in running_processes:
        info = running_processes[pid_str]
        proc = info.get("proc")
        if proc and proc.poll() is None:
            return {
                "success": True,
                "message": "该浏览器窗口已处于打开状态",
                "pid": proc.pid,
                "port": info.get("port"),
                "user_data_dir": info.get("profile_dir"),
            }

    settings = load_settings()
    chrome_exe = get_chrome_exe(settings.get("browser_executable"))
    if not chrome_exe:
        return {
            "success": False,
            "error": "未检测到 Chrome / Edge / Chromium 浏览器，请在全局设置中指定浏览器路径或先安装 Chrome / Edge。",
        }

    p_dir = get_profile_data_dir(pid_str, profile.get("user_data_dir"))
    clean_profile_locks(p_dir)
    port = allocate_debug_port(9400)

    env_cfg: dict = profile.get("environment") or {}
    cmd = [
        chrome_exe,
        f"--user-data-dir={p_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
    ]

    screen_size = env_cfg.get("screen", "1920x1080")
    if "x" in str(screen_size).lower():
        try:
            w, h = str(screen_size).lower().split("x")[:2]
            cmd.append(f"--window-size={int(w)},{int(h)}")
        except Exception:
            pass

    if env_cfg.get("ua"):
        cmd.append(f"--user-agent={env_cfg['ua']}")

    if env_cfg.get("lang"):
        primary_lang = env_cfg["lang"].split(",")[0].strip()
        if primary_lang:
            cmd.append(f"--lang={primary_lang}")

    if env_cfg.get("webrtc", "disable_non_proxied_udp") != "default":
        cmd.append("--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
        cmd.append("--webrtc-ip-handling-policy=disable_non_proxied_udp")

    proxy_mode = profile.get("proxy_mode", settings.get("default_proxy_mode", "direct"))
    proxy_server = (profile.get("proxy_server") or "").strip()
    if proxy_mode == "custom" and proxy_server:
        cmd.append(f"--proxy-server={proxy_server}")

    landing_url = profile.get("start_url") or settings.get("default_landing_page") or "https://example.com"
    cmd.append(landing_url)

    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        running_processes[pid_str] = {
            "proc": proc,
            "pid": proc.pid,
            "port": port,
            "profile_dir": str(p_dir),
            "start_time": time.time(),
        }

        _spawn_cdp_env_task(port, pid_str, env_cfg, proc)

        async with profiles_lock:
            fresh_profiles = load_profiles()
            for p in fresh_profiles:
                if str(p["id"]) == pid_str:
                    p["last_used"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    break
            save_profiles(fresh_profiles)

        return {
            "success": True,
            "pid": proc.pid,
            "port": port,
            "user_data_dir": str(p_dir),
            "message": f"已启动独立窗口：{profile['name']}",
        }
    except Exception as e:
        return {"success": False, "error": f"启动失败: {str(e)}"}


@app.post("/api/browser/close")
async def close_browser_profile(req: ActionRequest):
    pid_str = str(req.id)
    info = running_processes.pop(pid_str, None)
    if not info:
        return {"success": True, "message": "窗口未运行"}

    proc: subprocess.Popen = info.get("proc")
    port = info.get("port")

    if port and proc and proc.poll() is None:
        try:
            await close_browser_via_cdp(port, timeout=1.8)
            for _ in range(15):
                if proc.poll() is not None:
                    break
                await asyncio.sleep(0.15)
        except Exception:
            pass

    if proc and proc.poll() is None:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except Exception:
                proc.kill()
        except Exception:
            pass

    return {"success": True, "message": "窗口已安全关闭"}


@app.post("/api/browser/batch-launch")
async def batch_launch_browsers(req: BatchActionRequest):
    launched = []
    settings = load_settings()
    delay = max(0.2, settings.get("auto_stagger_delay_ms", 1200) / 1000.0)
    for idx, aid in enumerate(req.ids):
        res = await launch_browser_profile(ActionRequest(id=aid))
        launched.append({"id": aid, "result": res})
        if idx < len(req.ids) - 1:
            await asyncio.sleep(delay)
    return {"success": True, "launched": launched}


@app.post("/api/browser/batch-close")
async def batch_close_browsers(req: BatchActionRequest):
    closed = []
    for aid in req.ids:
        res = await close_browser_profile(ActionRequest(id=aid))
        closed.append({"id": aid, "result": res})
    return {"success": True, "closed": closed}


# ----------------- TOTP, Proxy & Folder Utilities -----------------
@app.post("/api/2fa/calculate")
def calc_totp_direct(secret: str = Query(...)):
    return calculate_totp(secret)


@app.post("/api/proxy/test")
def test_proxy(req: ProxyTestRequest):
    return test_proxy_connectivity(req.proxy_server)


@app.post("/api/open-folder")
def open_folder(path: Optional[str] = None, profile_id: Optional[str] = None, kind: Optional[str] = None):
    if kind == "logs":
        target = LOGS_DIR
    elif profile_id:
        profiles = load_profiles()
        prof = next((p for p in profiles if str(p["id"]) == str(profile_id)), None)
        target = get_profile_data_dir(profile_id, prof.get("user_data_dir") if prof else "")
    elif path:
        target = (APP_DIR / path.replace("\\", "/")).resolve() if not _is_abs_path(path) else Path(path)
        if not target.exists():
            target = PROFILES_DIR
    else:
        target = PROFILES_DIR

    target.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(str(target))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return {"success": True, "path": str(target)}
    except Exception as e:
        return {"success": False, "error": f"打开目录失败: {e}"}


@app.post("/api/settings/update")
def update_settings(settings: dict):
    save_settings(settings)
    return {"success": True, "settings": load_settings()}


if __name__ == "__main__":
    import uvicorn

    cfg = load_settings()
    port = int(os.environ.get("PORT", cfg.get("port", 9720)))
    uvicorn.run("backend:app", host="127.0.0.1", port=port, log_level="info")

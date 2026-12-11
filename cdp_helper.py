# -*- coding: utf-8 -*-
"""Lightweight pure-Python CDP (Chrome DevTools Protocol) & proxy helper.

Provides:
1. Minimal RFC-6455 WebSocket client over asyncio (zero third-party dependencies).
2. Deterministic per-profile browser environment override via CDP (Canvas/WebGL/Audio/Navigator/Screen)
   for local multi-environment web testing and privacy isolation.
3. Graceful Browser.close over CDP so Chromium flushes SQLite storage before exit.
4. Standard HTTP(S) and SOCKS5 proxy connectivity testing.
"""

import asyncio
import base64
import hashlib
import json
import os
import re
import socket
import struct
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get_json_local(url: str, timeout: float = 1.5) -> Optional[Any]:
    """Fetch JSON from localhost without routing through system HTTP proxy."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MultiProfile-Browser-Hub/1.0"})
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return None


class AsyncCDPClient:
    """Minimal pure-Python RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self._msg_id = 0
        self._pending: Dict[int, asyncio.Future] = {}
        self._recv_task: Optional[asyncio.Task] = None
        self._event_callbacks = []
        self._closed = False

    async def connect(self, timeout: float = 5.0):
        parsed = urllib.parse.urlparse(self.ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout=timeout
        )

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.writer.write(handshake.encode("ascii"))
        await self.writer.drain()

        header_bytes = await asyncio.wait_for(self.reader.readuntil(b"\r\n\r\n"), timeout=timeout)
        status_line = header_bytes.split(b"\r\n", 1)[0]
        if b"101" not in status_line:
            raise ConnectionError(f"WebSocket handshake failed: {status_line!r}")

        self._recv_task = asyncio.create_task(self._recv_loop())

    def on_event(self, cb):
        self._event_callbacks.append(cb)

    async def _send_frame(self, opcode: int, payload: bytes):
        if self._closed or not self.writer:
            return
        header = bytearray()
        header.append(0x80 | (opcode & 0x0F))
        length = len(payload)
        mask_bit = 0x80
        if length < 126:
            header.append(mask_bit | length)
        elif length < 65536:
            header.append(mask_bit | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(mask_bit | 127)
            header.extend(struct.pack("!Q", length))

        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.writer.write(bytes(header) + masked)
        await self.writer.drain()

    async def _read_frame(self) -> Tuple[int, bytes]:
        assert self.reader is not None
        first_two = await self.reader.readexactly(2)
        b1, b2 = first_two[0], first_two[1]
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        mask = await self.reader.readexactly(4) if masked else b""
        data = await self.reader.readexactly(length) if length else b""
        if masked and data:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return opcode, data

    async def _recv_loop(self):
        try:
            while not self._closed:
                opcode, data = await self._read_frame()
                if opcode == 0x8:
                    break
                if opcode == 0x9:
                    await self._send_frame(0xA, data)
                    continue
                if opcode in (0x1, 0x2):
                    try:
                        msg = json.loads(data.decode("utf-8", errors="ignore"))
                    except Exception:
                        continue
                    msg_id = msg.get("id")
                    if msg_id is not None and msg_id in self._pending:
                        fut = self._pending.pop(msg_id)
                        if not fut.done():
                            fut.set_result(msg)
                    elif "method" in msg:
                        for cb in self._event_callbacks:
                            try:
                                cb(msg)
                            except Exception:
                                pass
        except Exception:
            pass
        finally:
            self._closed = True
            for fut in self._pending.values():
                if not fut.done():
                    fut.cancel()
            self._pending.clear()

    async def call(self, method: str, params: Optional[dict] = None, session_id: Optional[str] = None, timeout: float = 5.0) -> dict:
        if self._closed:
            raise ConnectionError("CDP WebSocket closed")
        self._msg_id += 1
        cid = self._msg_id
        payload: Dict[str, Any] = {"id": cid, "method": method, "params": params or {}}
        if session_id:
            payload["sessionId"] = session_id
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        self._pending[cid] = fut
        await self._send_frame(0x1, json.dumps(payload).encode("utf-8"))
        return await asyncio.wait_for(fut, timeout=timeout)

    async def close(self):
        self._closed = True
        if self._recv_task and not self._recv_task.done():
            self._recv_task.cancel()
        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass


def build_environment_script(profile_id: str, fp: Dict[str, Any]) -> str:
    """Build deterministic per-profile JS environment override payload for privacy/QA testing."""
    seed_bytes = hashlib.sha256(f"mpbh-env-{profile_id}".encode("utf-8")).digest()
    seed_int = int.from_bytes(seed_bytes[:4], "big")

    os_type = fp.get("os", "Windows")
    platform_str = "MacIntel" if os_type == "Mac" else "Win32"
    screen_str = fp.get("screen", "1920x1080")
    try:
        sw, sh = [int(x) for x in screen_str.lower().split("x")]
    except Exception:
        sw, sh = 1920, 1080

    lang_raw = fp.get("lang", "en-US,en;q=0.9")
    primary_lang = lang_raw.split(",")[0].strip() or "en-US"
    langs = [x.split(";")[0].strip() for x in lang_raw.split(",") if x.split(";")[0].strip()] or ["en-US", "en"]

    webgl_raw = fp.get("webgl_vendor", "Google Inc. (NVIDIA)")
    if "(" in webgl_raw and webgl_raw.endswith(")"):
        vendor = webgl_raw.split("(", 1)[0].strip() or "Google Inc."
        renderer = f"ANGLE ({webgl_raw})" if not webgl_raw.startswith("ANGLE") else webgl_raw
    else:
        vendor = "Google Inc."
        renderer = webgl_raw

    hw_cores = fp.get("hardware_concurrency") or [4, 8, 8, 12, 16][seed_int % 5]
    dev_mem = fp.get("device_memory") or [8, 8, 16][seed_int % 3]
    canvas_noise = bool(fp.get("canvas_noise", True))
    audio_noise = bool(fp.get("audio_noise", True))

    config = {
        "seed": seed_int,
        "platform": platform_str,
        "sw": sw,
        "sh": sh,
        "lang": primary_lang,
        "langs": langs,
        "webglVendor": vendor,
        "webglRenderer": renderer,
        "cores": int(hw_cores),
        "memory": int(dev_mem),
        "canvasNoise": canvas_noise,
        "audioNoise": audio_noise,
    }

    return f"""
(() => {{
  if (window.__mpbh_env_applied) return;
  window.__mpbh_env_applied = true;
  const cfg = {json.dumps(config, ensure_ascii=False)};

  function mulberry32(a) {{
    return function() {{
      let t = a += 0x6D2B79F5;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    }};
  }}

  const defProp = (obj, prop, getter) => {{
    try {{ Object.defineProperty(obj, prop, {{ get: getter, configurable: true }}); }} catch (_) {{}}
  }};

  defProp(Navigator.prototype, 'platform', () => cfg.platform);
  defProp(Navigator.prototype, 'language', () => cfg.lang);
  defProp(Navigator.prototype, 'languages', () => Object.freeze([...cfg.langs]));
  defProp(Navigator.prototype, 'hardwareConcurrency', () => cfg.cores);
  defProp(Navigator.prototype, 'deviceMemory', () => cfg.memory);

  defProp(Screen.prototype, 'width', () => cfg.sw);
  defProp(Screen.prototype, 'height', () => cfg.sh);
  defProp(Screen.prototype, 'availWidth', () => cfg.sw);
  defProp(Screen.prototype, 'availHeight', () => Math.max(400, cfg.sh - 40));

  const patchWebGL = (proto) => {{
    if (!proto || !proto.getParameter) return;
    const orig = proto.getParameter;
    proto.getParameter = function(param) {{
      if (param === 37445) return cfg.webglVendor;
      if (param === 37446) return cfg.webglRenderer;
      return orig.apply(this, arguments);
    }};
  }};
  if (typeof WebGLRenderingContext !== 'undefined') patchWebGL(WebGLRenderingContext.prototype);
  if (typeof WebGL2RenderingContext !== 'undefined') patchWebGL(WebGL2RenderingContext.prototype);

  if (cfg.canvasNoise && typeof HTMLCanvasElement !== 'undefined') {{
    const applyNoise = (canvas) => {{
      try {{
        if (!canvas.width || !canvas.height || canvas.width > 2048 || canvas.height > 2048) return;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        const rng = mulberry32(cfg.seed);
        const w = Math.min(canvas.width, 16);
        const h = Math.min(canvas.height, 16);
        const img = ctx.getImageData(0, 0, w, h);
        for (let i = 0; i < img.data.length; i += 16) {{
          const delta = rng() > 0.5 ? 1 : -1;
          img.data[i] = Math.max(0, Math.min(255, img.data[i] + delta));
        }}
        ctx.putImageData(img, 0, 0);
      }} catch (_) {{}}
    }};
    const origToDataURL = HTMLCanvasElement.prototype.toDataURL;
    HTMLCanvasElement.prototype.toDataURL = function() {{
      applyNoise(this);
      return origToDataURL.apply(this, arguments);
    }};
    const origToBlob = HTMLCanvasElement.prototype.toBlob;
    HTMLCanvasElement.prototype.toBlob = function() {{
      applyNoise(this);
      return origToBlob.apply(this, arguments);
    }};
  }}

  if (cfg.audioNoise && typeof AudioBuffer !== 'undefined') {{
    const origGetChannelData = AudioBuffer.prototype.getChannelData;
    AudioBuffer.prototype.getChannelData = function() {{
      const data = origGetChannelData.apply(this, arguments);
      if (data && data.length > 0 && !data.__mpbh_noised) {{
        const rng = mulberry32(cfg.seed ^ data.length);
        const step = Math.max(1, Math.floor(data.length / 64));
        for (let i = 0; i < data.length; i += step) {{
          data[i] += (rng() - 0.5) * 1e-7;
        }}
        try {{ Object.defineProperty(data, '__mpbh_noised', {{ value: true }}); }} catch (_) {{}}
      }}
      return data;
    }};
  }}
}})();
"""


def build_ua_override_params(fp: Dict[str, Any]) -> dict:
    """Build Emulation.setUserAgentOverride parameters including Client Hints."""
    ua = fp.get("ua", "")
    os_type = fp.get("os", "Windows")
    lang_raw = fp.get("lang", "en-US,en;q=0.9")
    platform_name = "macOS" if os_type == "Mac" else "Windows"
    nav_platform = "MacIntel" if os_type == "Mac" else "Win32"
    m = re.search(r"Chrome/(\d+)\.", ua)
    major = m.group(1) if m else "130"
    full_ver = re.search(r"Chrome/([\d.]+)", ua)
    full_version = full_ver.group(1) if full_ver else f"{major}.0.0.0"

    return {
        "userAgent": ua,
        "acceptLanguage": lang_raw,
        "platform": nav_platform,
        "userAgentMetadata": {
            "brands": [
                {"brand": "Chromium", "version": major},
                {"brand": "Google Chrome", "version": major},
                {"brand": "Not?A_Brand", "version": "99"},
            ],
            "fullVersionList": [
                {"brand": "Chromium", "version": full_version},
                {"brand": "Google Chrome", "version": full_version},
                {"brand": "Not?A_Brand", "version": "99.0.0.0"},
            ],
            "fullVersion": full_version,
            "platform": platform_name,
            "platformVersion": "14.5.0" if os_type == "Mac" else "15.0.0",
            "architecture": "arm" if os_type == "Mac" else "x86",
            "model": "",
            "mobile": False,
            "bitness": "64",
            "wow64": False,
        },
    }


async def maintain_cdp_environment(port: int, profile_id: str, fp: Dict[str, Any], proc):
    """Attach to browser CDP and apply per-profile environment parameters across tabs."""
    script = build_environment_script(profile_id, fp)
    ua_params = build_ua_override_params(fp)

    browser_ws = None
    for _ in range(40):
        if proc.poll() is not None:
            return
        info = await asyncio.to_thread(http_get_json_local, f"http://127.0.0.1:{port}/json/version", 0.8)
        if info and info.get("webSocketDebuggerUrl"):
            browser_ws = info["webSocketDebuggerUrl"]
            break
        await asyncio.sleep(0.2)

    if not browser_ws:
        return

    client = AsyncCDPClient(browser_ws)
    attached_sessions = set()

    async def apply_to_session(sid: str):
        if sid in attached_sessions:
            return
        attached_sessions.add(sid)
        try:
            await client.call("Page.enable", {}, session_id=sid)
            await client.call("Page.addScriptToEvaluateOnNewDocument", {"source": script}, session_id=sid)
            if ua_params.get("userAgent"):
                await client.call("Emulation.setUserAgentOverride", ua_params, session_id=sid)
            await client.call("Runtime.evaluate", {"expression": script}, session_id=sid)
        except Exception:
            pass

    def handle_event(msg: dict):
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "Target.attachedToTarget":
            sid = params.get("sessionId")
            tinfo = params.get("targetInfo", {})
            if sid and tinfo.get("type") in ("page", "iframe"):
                asyncio.create_task(apply_to_session(sid))
                asyncio.create_task(client.call("Runtime.runIfWaitingForDebugger", {}, session_id=sid))
        elif method == "Target.targetCreated":
            tinfo = params.get("targetInfo", {})
            tid = tinfo.get("targetId")
            if tid and tinfo.get("type") == "page":
                asyncio.create_task(client.call("Target.attachToTarget", {"targetId": tid, "flatten": True}))

    try:
        await client.connect(timeout=3.0)
        client.on_event(handle_event)
        await client.call("Target.setAutoAttach", {
            "autoAttach": True,
            "waitForDebuggerOnStart": False,
            "flatten": True,
        })
        await client.call("Target.setDiscoverTargets", {"discover": True})

        targets_resp = await client.call("Target.getTargets")
        for t in targets_resp.get("result", {}).get("targetInfos", []):
            if t.get("type") == "page":
                try:
                    att = await client.call("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})
                    sid = att.get("result", {}).get("sessionId")
                    if sid:
                        await apply_to_session(sid)
                except Exception:
                    pass

        while proc.poll() is None and not client._closed:
            await asyncio.sleep(1.5)
    except Exception:
        pass
    finally:
        await client.close()


async def close_browser_via_cdp(port: int, timeout: float = 2.0) -> bool:
    """Ask Chromium to close gracefully via CDP Browser.close so storage flushes cleanly."""
    info = await asyncio.to_thread(http_get_json_local, f"http://127.0.0.1:{port}/json/version", 0.8)
    ws_url = info.get("webSocketDebuggerUrl") if info else None
    if not ws_url:
        return False
    client = AsyncCDPClient(ws_url)
    try:
        await client.connect(timeout=timeout)
        await client.call("Browser.close", {}, timeout=timeout)
        return True
    except Exception:
        return False
    finally:
        await client.close()


def _test_socks5_proxy(host: str, port: int, username: Optional[str], password: Optional[str], timeout: float = 6.0) -> dict:
    """Minimal SOCKS5 handshake + HTTP GET http://api.ipify.org?format=json."""
    t0 = time.time()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        if username is not None and password is not None:
            sock.sendall(b"\x05\x02\x00\x02")
        else:
            sock.sendall(b"\x05\x01\x00")
        resp = sock.recv(2)
        if len(resp) < 2 or resp[0] != 5:
            raise ValueError("非标准 SOCKS5 服务端响应")
        method = resp[1]
        if method == 0xFF:
            raise PermissionError("SOCKS5 代理拒绝认证方式")
        if method == 0x02:
            u_b = (username or "").encode("utf-8")
            p_b = (password or "").encode("utf-8")
            sock.sendall(bytes([1, len(u_b)]) + u_b + bytes([len(p_b)]) + p_b)
            auth_resp = sock.recv(2)
            if len(auth_resp) < 2 or auth_resp[1] != 0:
                raise PermissionError("SOCKS5 用户名或密码认证失败")

        target = b"api.ipify.org"
        req = b"\x05\x01\x00\x03" + bytes([len(target)]) + target + struct.pack("!H", 80)
        sock.sendall(req)
        rep = sock.recv(4)
        if len(rep) < 4 or rep[1] != 0:
            raise ConnectionError(f"SOCKS5 连接目标失败 (code={rep[1] if len(rep) > 1 else 'unknown'})")
        atyp = rep[3]
        if atyp == 1:
            sock.recv(4)
        elif atyp == 3:
            ln = sock.recv(1)[0]
            sock.recv(ln)
        elif atyp == 4:
            sock.recv(16)
        sock.recv(2)

        http_req = (
            b"GET /?format=json HTTP/1.1\r\n"
            b"Host: api.ipify.org\r\n"
            b"User-Agent: Mozilla/5.0\r\n"
            b"Connection: close\r\n\r\n"
        )
        sock.sendall(http_req)
        chunks = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
        raw = b"".join(chunks).decode("utf-8", errors="ignore")
        body = raw.split("\r\n\r\n", 1)[-1].strip()
        m = re.search(r'\{.*"ip"\s*:\s*"([^"]+)"', body, re.S)
        if not m:
            raise ValueError(f"未能解析出口 IP: {body[:100]}")
        elapsed = round((time.time() - t0) * 1000)
        return {"success": True, "ip": m.group(1), "latency_ms": elapsed}


def test_proxy_connectivity(proxy_server: str) -> dict:
    """Test HTTP/HTTPS or SOCKS5 proxy connectivity and measure exit IP & latency."""
    proxy = (proxy_server or "").strip()
    if not proxy:
        return {"success": False, "error": "代理地址不能为空"}

    if "://" not in proxy:
        proxy = f"http://{proxy}"

    parsed = urllib.parse.urlparse(proxy)
    scheme = (parsed.scheme or "http").lower()

    try:
        if scheme in ("socks5", "socks5h"):
            if not parsed.hostname or not parsed.port:
                return {"success": False, "error": "SOCKS5 地址格式错误，应为 socks5://host:port"}
            res = _test_socks5_proxy(
                parsed.hostname,
                parsed.port,
                urllib.parse.unquote(parsed.username) if parsed.username else None,
                urllib.parse.unquote(parsed.password) if parsed.password else None,
            )
            res["proxy"] = proxy
            return res

        t0 = time.time()
        proxy_handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        opener = urllib.request.build_opener(proxy_handler)
        req_obj = urllib.request.Request(
            "http://api.ipify.org?format=json",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with opener.open(req_obj, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            elapsed = round((time.time() - t0) * 1000)
            return {
                "success": True,
                "ip": data.get("ip"),
                "latency_ms": elapsed,
                "proxy": proxy,
            }
    except Exception as e:
        return {"success": False, "error": f"代理无法连通: {str(e)}"}

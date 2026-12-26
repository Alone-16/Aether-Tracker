"""
games/silver_palace/live_capture.py
Local scoped-PAC + verbatim HTTPS capture proxy for Silver Palace Revelation Records.

Why this exists:
  Silver Palace's `/gacha/redirect?...&ticket=...` uses a single-use `ticket`
  that is consumed immediately when the in-game CEF browser loads Revelation Records.
  The reusable `Bearer` access token is sent on `/server/index.php/gacha/get_list`
  and never written cleanly to Chromium's History or disk cache.

How it works safely:
  1. Generates a local CA certificate (`data/certs/sp_ca.cer`) and leaf certificate
     for `*.silverpalacegame.com` (`data/certs/sp_leaf.crt` + `sp_leaf.key`) using
     Windows PKI (`New-SelfSignedCertificate`).
  2. Only when explicitly started by the user, temporarily sets Windows' PAC URL
     (`AutoConfigURL` under `HKCU\\...\\Internet Settings`) to `http://127.0.0.1:<port>/sp.pac?<guid>`.
     Only `pd-release-*-gacha.silverpalacegame.com` / `*gacha*.silverpalacegame.com`
     is routed through the local proxy; all other traffic goes `DIRECT`.
  3. For target gacha hosts, forwards TLS bytes verbatim in both directions without
     altering headers, compression, or chunked encoding, passively sniffing outbound
     HTTP request heads for `/gacha/redirect` pool metadata and `Authorization: Bearer`
     tokens on `/server/index.php/gacha/get_list`.
  4. Always restores the user's original Windows `AutoConfigURL` / proxy settings
     on stop, server exit, or crash.
"""
from __future__ import annotations

import atexit
import base64
import ctypes
import json
import logging
import re
import select
import socket
import socketserver
import ssl
import subprocess
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from backend.config import ROOT_DIR
from games.silver_palace.fetch import DEFAULT_LIST_PATH, fetch_pool_pages
from games.silver_palace.parser import POOL_ID_TO_CANONICAL

logger = logging.getLogger(__name__)

CERTS_DIR = ROOT_DIR / "data" / "certs"
CA_CERT_PATH = CERTS_DIR / "sp_ca.cer"
LEAF_CERT_PATH = CERTS_DIR / "sp_leaf.crt"
LEAF_KEY_PATH = CERTS_DIR / "sp_leaf.key"
CA_META_PATH = CERTS_DIR / "sp_ca_meta.json"
PROXY_BACKUP_PATH = CERTS_DIR / "proxy_backup.json"

CA_SUBJECT = "CN=Aether Tracker Local Capture CA"


# ---------------------------------------------------------------------------
# Minimal ASN.1 DER encoder for RSA PKCS#1 private key PEM
# ---------------------------------------------------------------------------

def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _der_int(val_bytes: bytes) -> bytes:
    if not val_bytes:
        val_bytes = b"\x00"
    if val_bytes[0] & 0x80:
        val_bytes = b"\x00" + val_bytes
    return b"\x02" + _der_len(len(val_bytes)) + val_bytes


def _der_seq(items: list[bytes]) -> bytes:
    body = b"".join(items)
    return b"\x30" + _der_len(len(body)) + body


def _rsa_params_to_pem(params: dict[str, str]) -> str:
    """Encode base64 RSA parameters (Modulus, Exponent, D, P, Q, DP, DQ, InverseQ) as PKCS#1 PEM."""
    seq = _der_seq([
        _der_int(b"\x00"),
        _der_int(base64.b64decode(params["Modulus"])),
        _der_int(base64.b64decode(params["Exponent"])),
        _der_int(base64.b64decode(params["D"])),
        _der_int(base64.b64decode(params["P"])),
        _der_int(base64.b64decode(params["Q"])),
        _der_int(base64.b64decode(params["DP"])),
        _der_int(base64.b64decode(params["DQ"])),
        _der_int(base64.b64decode(params["InverseQ"])),
    ])
    b64 = base64.encodebytes(seq).decode("ascii")
    return "-----BEGIN RSA PRIVATE KEY-----\n" + b64 + "-----END RSA PRIVATE KEY-----\n"


def _der_cert_to_pem(der_bytes: bytes) -> str:
    b64 = base64.encodebytes(der_bytes).decode("ascii")
    return "-----BEGIN CERTIFICATE-----\n" + b64 + "-----END CERTIFICATE-----\n"


# ---------------------------------------------------------------------------
# Certificate lifecycle (Windows PKI + certutil CurrentUser\Root)
# ---------------------------------------------------------------------------

def ensure_capture_certs(force_regen: bool = False) -> dict[str, Any]:
    """
    Ensure local CA + wildcard leaf cert (`*.silverpalacegame.com`) exist on disk.
    Does NOT modify Windows Trusted Root store by itself.
    """
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    if (
        not force_regen
        and CA_CERT_PATH.is_file()
        and LEAF_CERT_PATH.is_file()
        and LEAF_KEY_PATH.is_file()
        and CA_META_PATH.is_file()
    ):
        try:
            meta = json.loads(CA_META_PATH.read_text(encoding="utf-8"))
            if meta.get("thumbprint") and meta.get("expires_at", 0) > time.time() + 86400:
                return meta
        except Exception:
            pass

    ps_script = r"""
$ErrorActionPreference = 'Stop'
$ca = New-SelfSignedCertificate -Subject "CN=Aether Tracker Local Capture CA" -CertStoreLocation "Cert:\CurrentUser\My" -KeyUsage CertSign,CRLSign -KeyExportPolicy Exportable -NotAfter (Get-Date).AddYears(2) -TextExtension @("2.5.29.19={text}CA=TRUE&pathlength=1")
$leaf = New-SelfSignedCertificate -DnsName "*.silverpalacegame.com","pd-release-asia-gacha.silverpalacegame.com","pd-release-na-gacha.silverpalacegame.com","pd-release-eu-gacha.silverpalacegame.com","pd-release-jp-gacha.silverpalacegame.com","pd-release-kr-gacha.silverpalacegame.com","pd-release-tw-gacha.silverpalacegame.com" -Signer $ca -CertStoreLocation "Cert:\CurrentUser\My" -KeyExportPolicy Exportable -NotAfter (Get-Date).AddYears(1) -KeyUsage DigitalSignature,KeyEncipherment -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.1")
$rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($leaf)
$p = $rsa.ExportParameters($true)
$obj = @{
    thumbprint = $ca.Thumbprint
    ca_der = [Convert]::ToBase64String($ca.RawData)
    leaf_der = [Convert]::ToBase64String($leaf.RawData)
    rsa = @{
        Modulus = [Convert]::ToBase64String($p.Modulus)
        Exponent = [Convert]::ToBase64String($p.Exponent)
        D = [Convert]::ToBase64String($p.D)
        P = [Convert]::ToBase64String($p.P)
        Q = [Convert]::ToBase64String($p.Q)
        DP = [Convert]::ToBase64String($p.DP)
        DQ = [Convert]::ToBase64String($p.DQ)
        InverseQ = [Convert]::ToBase64String($p.InverseQ)
    }
}
Remove-Item "Cert:\CurrentUser\My\$($leaf.Thumbprint)" -Force -ErrorAction SilentlyContinue
Remove-Item "Cert:\CurrentUser\My\$($ca.Thumbprint)" -Force -ErrorAction SilentlyContinue
$obj | ConvertTo-Json -Compress
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed generating local capture certificate: {res.stderr.strip()}")

    data = json.loads(res.stdout.strip())
    ca_der = base64.b64decode(data["ca_der"])
    leaf_der = base64.b64decode(data["leaf_der"])

    CA_CERT_PATH.write_bytes(ca_der)
    LEAF_CERT_PATH.write_text(_der_cert_to_pem(leaf_der), encoding="utf-8")
    LEAF_KEY_PATH.write_text(_rsa_params_to_pem(data["rsa"]), encoding="utf-8")

    # Verify Python SSLContext can load the cert chain
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=str(LEAF_CERT_PATH), keyfile=str(LEAF_KEY_PATH))

    meta = {
        "thumbprint": data["thumbprint"],
        "subject": CA_SUBJECT,
        "created_at": int(time.time()),
        "expires_at": int(time.time()) + 365 * 86400,
    }
    CA_META_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def is_ca_trusted() -> bool:
    """Return True if our local capture CA is installed in Windows CurrentUser\\Root store."""
    if not CA_META_PATH.is_file():
        return False
    try:
        meta = json.loads(CA_META_PATH.read_text(encoding="utf-8"))
        thumb = meta.get("thumbprint", "")
        if not thumb:
            return False
        res = subprocess.run(
            ["certutil", "-user", "-verifystore", "Root", thumb],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return res.returncode == 0
    except Exception:
        return False


def install_ca_cert() -> tuple[bool, str]:
    """
    Install the local capture CA into Windows CurrentUser\\Root.
    Windows displays its native user confirmation prompt before trusting.
    """
    meta = ensure_capture_certs()
    if is_ca_trusted():
        return True, "Capture CA is already trusted."
    res = subprocess.run(
        ["certutil", "-user", "-addstore", "Root", str(CA_CERT_PATH)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if res.returncode == 0 or is_ca_trusted():
        return True, f"Capture CA installed ({meta['thumbprint'][:8]}…)."
    msg = (res.stderr or res.stdout or "Certificate installation was cancelled.").strip()
    return False, msg


def uninstall_ca_cert() -> tuple[bool, str]:
    """Remove the local capture CA from Windows CurrentUser\\Root."""
    if not CA_META_PATH.is_file():
        return True, "No capture CA configured."
    meta = json.loads(CA_META_PATH.read_text(encoding="utf-8"))
    thumb = meta.get("thumbprint", "")
    if not thumb:
        return True, "No thumbprint recorded."
    res = subprocess.run(
        ["certutil", "-user", "-delstore", "Root", thumb],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if res.returncode == 0 or not is_ca_trusted():
        return True, "Capture CA removed from Windows trust store."
    return False, (res.stderr or res.stdout or "Failed to remove CA").strip()


# ---------------------------------------------------------------------------
# Windows System Proxy Management (with crash-safe restore)
# ---------------------------------------------------------------------------

def _notify_wininet_proxy_changed() -> None:
    try:
        wininet = ctypes.windll.wininet
        INTERNET_OPTION_SETTINGS_CHANGED = 39
        INTERNET_OPTION_REFRESH = 37
        wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)
    except Exception:
        pass


def build_pac_script(port: int) -> str:
    """Build a scoped Windows PAC script so only Silver Palace gacha hosts hit localhost."""
    return (
        "function FindProxyForURL(url, host) {\n"
        '  if (shExpMatch(host, "pd-release-*-gacha.silverpalacegame.com") '
        '|| shExpMatch(host, "*gacha*.silverpalacegame.com")) {\n'
        f'    return "PROXY 127.0.0.1:{port}";\n'
        "  }\n"
        '  return "DIRECT";\n'
        "}\n"
    )


def _read_windows_proxy_state() -> dict[str, Any]:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as k:
        def _get(name: str, default: Any) -> tuple[bool, Any]:
            try:
                val, _ = winreg.QueryValueEx(k, name)
                return True, val
            except FileNotFoundError:
                return False, default

        has_pac, pac_val = _get("AutoConfigURL", "")
        _, proxy_enable = _get("ProxyEnable", 0)
        _, proxy_server = _get("ProxyServer", "")
        _, proxy_override = _get("ProxyOverride", "")
        return {
            "mode": "pac",
            "has_auto_config_url": has_pac,
            "AutoConfigURL": str(pac_val or ""),
            "ProxyEnable": int(proxy_enable),
            "ProxyServer": str(proxy_server),
            "ProxyOverride": str(proxy_override),
        }


def _set_windows_pac_url(pac_url: Optional[str]) -> None:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as k:
        if pac_url:
            winreg.SetValueEx(k, "AutoConfigURL", 0, winreg.REG_SZ, pac_url)
        else:
            try:
                winreg.DeleteValue(k, "AutoConfigURL")
            except FileNotFoundError:
                pass
    _notify_wininet_proxy_changed()


def _write_windows_proxy_state(enable: int, server: str, override: str) -> None:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(enable))
        if server:
            winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, server)
        else:
            try:
                winreg.DeleteValue(k, "ProxyServer")
            except FileNotFoundError:
                pass
        if override:
            winreg.SetValueEx(k, "ProxyOverride", 0, winreg.REG_SZ, override)
        else:
            try:
                winreg.DeleteValue(k, "ProxyOverride")
            except FileNotFoundError:
                pass
    _notify_wininet_proxy_changed()


def enable_windows_proxy(port: int) -> dict[str, Any]:
    """Save current Windows `AutoConfigURL` state and enable scoped `sp.pac`."""
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    if PROXY_BACKUP_PATH.is_file():
        try:
            prev = json.loads(PROXY_BACKUP_PATH.read_text(encoding="utf-8"))
        except Exception:
            prev = _read_windows_proxy_state()
    else:
        prev = _read_windows_proxy_state()
        if str(prev.get("AutoConfigURL", "")).startswith("http://127.0.0.1:"):
            prev["has_auto_config_url"] = False
            prev["AutoConfigURL"] = ""
        PROXY_BACKUP_PATH.write_text(json.dumps(prev, indent=2), encoding="utf-8")

    # Random query token prevents Windows WinINet from caching stale PAC port numbers.
    pac_url = f"http://127.0.0.1:{port}/sp.pac?{uuid.uuid4().hex}"
    _set_windows_pac_url(pac_url)
    return prev


def restore_windows_proxy() -> None:
    """Restore Windows PAC / proxy settings from backup (safe to call repeatedly)."""
    if not PROXY_BACKUP_PATH.is_file():
        return
    try:
        prev = json.loads(PROXY_BACKUP_PATH.read_text(encoding="utf-8"))
        if prev.get("mode") == "pac" or "AutoConfigURL" in prev:
            if prev.get("has_auto_config_url") and prev.get("AutoConfigURL"):
                _set_windows_pac_url(str(prev["AutoConfigURL"]))
            else:
                _set_windows_pac_url(None)
        else:
            # Backward-compatible cleanup for legacy ProxyServer backup files
            _write_windows_proxy_state(
                enable=int(prev.get("ProxyEnable", 0)),
                server=str(prev.get("ProxyServer", "")),
                override=str(prev.get("ProxyOverride", "")),
            )
        PROXY_BACKUP_PATH.unlink(missing_ok=True)
    except Exception as exc:
        logger.warning("Failed restoring Windows proxy: %s", exc)


atexit.register(restore_windows_proxy)


# ---------------------------------------------------------------------------
# HTTP / TLS Intercept Proxy Server
# ---------------------------------------------------------------------------

def _is_target_gacha_host(host: str) -> bool:
    h = host.lower().strip()
    return h.endswith("silverpalacegame.com") and "gacha" in h


def _read_http_message(
    sock: socket.socket,
    buf: bytearray,
    is_response: bool = False,
) -> Optional[tuple[bytes, bytes, dict[str, str], bytes]]:
    """
    Read one HTTP/1.1 request or response from `sock` using persistent `buf`.
    Returns `(start_line, raw_header_block, lower_headers, body_bytes)` or None on EOF.
    """
    while b"\r\n\r\n" not in buf:
        chunk = sock.recv(8192)
        if not chunk:
            return None
        buf.extend(chunk)
        if len(buf) > 262144:
            raise ValueError("HTTP header too large")

    hdr_end = buf.index(b"\r\n\r\n")
    raw_headers = bytes(buf[:hdr_end])
    del buf[:hdr_end + 4]

    lines = raw_headers.split(b"\r\n")
    start_line = lines[0]
    headers: dict[str, str] = {}
    for ln in lines[1:]:
        if b":" in ln:
            k, v = ln.split(b":", 1)
            headers[k.decode("latin-1").strip().lower()] = v.decode("latin-1").strip()

    # Check body framing
    te = headers.get("transfer-encoding", "").lower()
    if "chunked" in te:
        body = bytearray()
        while True:
            while b"\r\n" not in buf:
                chunk = sock.recv(8192)
                if not chunk:
                    raise EOFError("Truncated chunked body")
                buf.extend(chunk)
            line_end = buf.index(b"\r\n")
            size_str = bytes(buf[:line_end]).split(b";", 1)[0].strip()
            chunk_size = int(size_str, 16)
            del buf[:line_end + 2]
            if chunk_size == 0:
                while len(buf) < 2:
                    more = sock.recv(4096)
                    if not more:
                        break
                    buf.extend(more)
                if bytes(buf[:2]) == b"\r\n":
                    del buf[:2]
                break
            while len(buf) < chunk_size + 2:
                more = sock.recv(8192)
                if not more:
                    raise EOFError("Truncated chunk payload")
                buf.extend(more)
            body.extend(buf[:chunk_size])
            del buf[:chunk_size + 2]
        return start_line, raw_headers, headers, bytes(body)

    content_len = headers.get("content-length")
    if content_len is not None:
        need = int(content_len)
        while len(buf) < need:
            more = sock.recv(min(65536, need - len(buf)))
            if not more:
                break
            buf.extend(more)
        body_out = bytes(buf[:need])
        del buf[:need]
        return start_line, raw_headers, headers, body_out

    if is_response:
        status_parts = start_line.decode("latin-1", errors="ignore").split(" ")
        status_code = int(status_parts[1]) if len(status_parts) > 1 and status_parts[1].isdigit() else 200
        if status_code in (204, 304) or 100 <= status_code < 200:
            return start_line, raw_headers, headers, b""
        if headers.get("connection", "").lower() == "close":
            while True:
                more = sock.recv(8192)
                if not more:
                    break
                buf.extend(more)
            body_out = bytes(buf)
            buf.clear()
            return start_line, raw_headers, headers, body_out

    return start_line, raw_headers, headers, b""


class _HttpRequestSniffer:
    """
    Passive incremental HTTP/1.x request-head scanner.
    Observes outbound client bytes without delaying or rewriting any traffic.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        self._skip_body = 0

    def feed(self, chunk: bytes) -> list[tuple[str, str, dict[str, str]]]:
        if not chunk:
            return []
        self._buf.extend(chunk)
        results: list[tuple[str, str, dict[str, str]]] = []

        while self._buf:
            if self._skip_body > 0:
                take = min(self._skip_body, len(self._buf))
                del self._buf[:take]
                self._skip_body -= take
                continue

            sep = self._buf.find(b"\r\n\r\n")
            if sep < 0:
                if len(self._buf) > 65536:
                    self._buf.clear()
                break

            head_bytes = bytes(self._buf[:sep])
            del self._buf[:sep + 4]

            lines = head_bytes.decode("latin-1", errors="ignore").split("\r\n")
            if not lines:
                continue
            parts = lines[0].split(" ")
            if len(parts) < 2:
                continue
            method = parts[0].upper()
            path = parts[1]
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            cl_str = headers.get("content-length", "")
            if cl_str.isdigit():
                self._skip_body = int(cl_str)

            results.append((method, path, headers))

        return results


def _ssl_sendall_nonblocking(dst: ssl.SSLSocket, data: bytes) -> None:
    """Send all `data` over a non-blocking `SSLSocket`, waiting on select as needed."""
    view = memoryview(data)
    sent = 0
    while sent < len(view):
        try:
            n = dst.send(view[sent:])
            if n <= 0:
                raise ConnectionResetError("SSL socket closed during write")
            sent += n
        except ssl.SSLWantWriteError:
            select.select([], [dst], [], 10.0)
        except ssl.SSLWantReadError:
            select.select([dst], [], [], 10.0)


def _relay_raw_tunnel(client_sock: socket.socket, upstream_sock: socket.socket) -> None:
    """Bidirectional zero-inspection TCP relay for all non-target hosts."""
    sockets = [client_sock, upstream_sock]
    try:
        while True:
            readable, _, exceptional = select.select(sockets, [], sockets, 30.0)
            if exceptional:
                break
            if not readable:
                continue
            for s in readable:
                data = s.recv(32768)
                if not data:
                    return
                target = upstream_sock if s is client_sock else client_sock
                target.sendall(data)
    except Exception:
        pass


@dataclass
class CapturedPool:
    pool_id: str
    pool_name: str
    origin: str
    list_path: str
    access_token: str = ""
    role_id: str = ""
    world_id: str = ""
    captured_at: float = field(default_factory=time.time)
    captured_rows: list[dict] = field(default_factory=list)


class _CaptureProxyServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: Any, session: "LiveCaptureSession"):
        self.session = session
        super().__init__(server_address, handler_cls)


class _CaptureProxyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        client_sock: socket.socket = self.request
        session: LiveCaptureSession = self.server.session  # type: ignore[attr-defined]
        client_sock.settimeout(30.0)

        try:
            client_buf = bytearray()
            msg = _read_http_message(client_sock, client_buf, is_response=False)
            if msg is None:
                return
            start_line, raw_headers, headers, body = msg
            parts = start_line.decode("latin-1").split(" ")
            if len(parts) < 2:
                return
            method, target = parts[0].upper(), parts[1]

            parsed_target = urllib.parse.urlparse(target)
            if method in ("GET", "HEAD") and not parsed_target.scheme and parsed_target.path == "/sp.pac":
                pac_body = build_pac_script(session.port).encode("utf-8")
                hdr = (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: application/x-ns-proxy-autoconfig\r\n"
                    "Cache-Control: no-store, no-cache\r\n"
                    f"Content-Length: {len(pac_body)}\r\n"
                    "Connection: close\r\n\r\n"
                ).encode("latin-1")
                client_sock.sendall(hdr if method == "HEAD" else hdr + pac_body)
                return

            if method == "CONNECT":
                host, _, port_str = target.partition(":")
                port = int(port_str or 443)
                upstream = socket.create_connection((host, port), timeout=15.0)
                try:
                    client_sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    if _is_target_gacha_host(host):
                        self._intercept_tls(client_sock, upstream, host, port, session)
                    else:
                        if client_buf:
                            upstream.sendall(bytes(client_buf))
                        _relay_raw_tunnel(client_sock, upstream)
                finally:
                    try:
                        upstream.close()
                    except Exception:
                        pass
            else:
                # Plain HTTP proxy fallback (forward without inspection)
                parsed = urllib.parse.urlparse(target)
                host = parsed.hostname or headers.get("host", "").split(":")[0]
                port = parsed.port or 80
                if not host:
                    return
                upstream = socket.create_connection((host, port), timeout=15.0)
                try:
                    path = parsed.path or "/"
                    if parsed.query:
                        path += "?" + parsed.query
                    req_lines = raw_headers.split(b"\r\n")
                    req_lines[0] = f"{method} {path} HTTP/1.1".encode("latin-1")
                    upstream.sendall(b"\r\n".join(req_lines) + b"\r\n\r\n" + body + bytes(client_buf))
                    _relay_raw_tunnel(client_sock, upstream)
                finally:
                    try:
                        upstream.close()
                    except Exception:
                        pass
        except Exception as exc:
            logger.debug("Proxy handler closed: %s", exc)

    def _intercept_tls(
        self,
        client_sock: socket.socket,
        upstream_sock: socket.socket,
        host: str,
        port: int,
        session: "LiveCaptureSession",
    ) -> None:
        server_ctx = session.get_server_ssl_context()
        client_ssl = server_ctx.wrap_socket(client_sock, server_side=True)
        upstream_ctx = ssl.create_default_context()
        upstream_ssl = upstream_ctx.wrap_socket(upstream_sock, server_hostname=host)
        sniffer = _HttpRequestSniffer()

        def _drain_pending(src: ssl.SSLSocket, dst: ssl.SSLSocket, from_client: bool) -> bool:
            """Drain buffered plaintext from `src` and forward verbatim to `dst`. Returns False on EOF."""
            while True:
                try:
                    chunk = src.recv(65536)
                except (ssl.SSLWantReadError, BlockingIOError):
                    return True
                except ssl.SSLWantWriteError:
                    select.select([], [src], [], 10.0)
                    continue
                if not chunk:
                    return False
                _ssl_sendall_nonblocking(dst, chunk)
                if from_client:
                    for _, req_path, req_hdrs in sniffer.feed(chunk):
                        try:
                            session.inspect_request_head(
                                host=host,
                                req_path=req_path,
                                req_headers=req_hdrs,
                            )
                        except Exception as exc:
                            logger.debug("Inspect request head notice: %s", exc)
                if src.pending() == 0:
                    return True

        try:
            client_ssl.settimeout(0.0)
            upstream_ssl.settimeout(0.0)
            sockets = [client_ssl, upstream_ssl]

            while session.active:
                if client_ssl.pending() > 0:
                    if not _drain_pending(client_ssl, upstream_ssl, from_client=True):
                        break
                if upstream_ssl.pending() > 0:
                    if not _drain_pending(upstream_ssl, client_ssl, from_client=False):
                        break

                readable, _, exceptional = select.select(sockets, [], sockets, 1.0)
                if exceptional:
                    break
                for sock in readable:
                    if sock is client_ssl:
                        if not _drain_pending(client_ssl, upstream_ssl, from_client=True):
                            return
                    else:
                        if not _drain_pending(upstream_ssl, client_ssl, from_client=False):
                            return
        finally:
            for s in (client_ssl, upstream_ssl):
                try:
                    s.close()
                except Exception:
                    pass


class LiveCaptureSession:
    """Manages an active Silver Palace live capture proxy session."""

    def __init__(self, use_windows_proxy: bool = True) -> None:
        self.use_windows_proxy = use_windows_proxy
        self.active: bool = False
        self.port: int = 0
        self.started_at: float = 0.0
        self.captured_pools: dict[str, CapturedPool] = {}
        self.last_event: str = ""
        self._lock = threading.Lock()
        self._server: Optional[_CaptureProxyServer] = None
        self._thread: Optional[threading.Thread] = None
        self._server_ssl_ctx: Optional[ssl.SSLContext] = None
        self._last_pool_id: str = ""
        self._last_role_id: str = ""
        self._last_world_id: str = ""
        self._pending_redirect: Optional[tuple[str, str, str]] = None

    def get_server_ssl_context(self) -> ssl.SSLContext:
        if self._server_ssl_ctx is None:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile=str(LEAF_CERT_PATH), keyfile=str(LEAF_KEY_PATH))
            self._server_ssl_ctx = ctx
        return self._server_ssl_ctx

    def start(self) -> dict[str, Any]:
        ensure_capture_certs()
        if self.use_windows_proxy and not is_ca_trusted():
            ok, msg = install_ca_cert()
            if not ok:
                raise RuntimeError(f"Capture CA certificate must be trusted to intercept HTTPS: {msg}")

        self._server = _CaptureProxyServer(("127.0.0.1", 0), _CaptureProxyHandler, self)
        self.port = int(self._server.server_address[1])
        self.active = True
        self.started_at = time.time()
        self.last_event = "Proxy listening — open Revelation Records in Silver Palace and click each banner."

        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

        if self.use_windows_proxy:
            enable_windows_proxy(self.port)

        logger.info("Silver Palace live capture proxy started on 127.0.0.1:%d", self.port)
        return self.status()

    def stop(self) -> dict[str, Any]:
        self.active = False
        if self.use_windows_proxy:
            restore_windows_proxy()
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        logger.info("Silver Palace live capture proxy stopped")
        return self.status()

    def inspect_request_head(
        self,
        host: str,
        req_path: str,
        req_headers: dict[str, str],
    ) -> None:
        """
        Passively inspect an outbound HTTP request head on `*gacha*.silverpalacegame.com`.
        Extracts `/gacha/redirect` metadata (`pool_id`, `role_id`, `world_id`) and
        `Authorization: Bearer <token>` from `/server/index.php/gacha/get_list`.
        """
        origin = f"https://{host}"
        parsed = urllib.parse.urlparse(req_path)
        params = urllib.parse.parse_qs(parsed.query)

        if "/gacha/redirect" in parsed.path:
            pool_id = params.get("pool_id", [""])[0] or "unknown"
            role_id = params.get("role_id", [""])[0]
            world_id = params.get("world_id", [""])[0]
            with self._lock:
                self._last_pool_id = pool_id
                if role_id:
                    self._last_role_id = role_id
                if world_id:
                    self._last_world_id = world_id
                self._pending_redirect = (pool_id, role_id, world_id)
                existing = self.captured_pools.get(pool_id)
                if existing is not None:
                    if role_id:
                        existing.role_id = role_id
                    if world_id:
                        existing.world_id = world_id
            return

        if "/gacha/get_list" in parsed.path:
            auth = req_headers.get("authorization", "")
            token = auth.split(" ", 1)[1].strip() if auth.lower().startswith("bearer ") else ""
            if not token:
                return

            with self._lock:
                # Pagination or repeat call with an already-captured token
                for cp in self.captured_pools.values():
                    if cp.access_token == token:
                        return

                pending = self._pending_redirect
                self._pending_redirect = None

                if pending is not None and pending[0]:
                    pool_id, role_id, world_id = pending
                else:
                    pool_id = f"tok_{len(self.captured_pools) + 1}"
                    role_id = self._last_role_id
                    world_id = self._last_world_id

                _, pool_name = POOL_ID_TO_CANONICAL.get(pool_id, (pool_id, f"Pool {pool_id}"))
                existing = self.captured_pools.get(pool_id)
                rows = existing.captured_rows if existing else []
                self.captured_pools[pool_id] = CapturedPool(
                    pool_id=pool_id,
                    pool_name=pool_name,
                    origin=origin,
                    list_path=parsed.path or DEFAULT_LIST_PATH,
                    access_token=token,
                    role_id=role_id or self._last_role_id,
                    world_id=world_id or self._last_world_id,
                    captured_rows=rows,
                )
                self._last_pool_id = pool_id
                self.last_event = f"Captured token for {pool_name} (pool {pool_id})"
            logger.info("Captured Silver Palace Bearer token for pool_id=%s", pool_id)

    def inspect_exchange(
        self,
        host: str,
        req_path: str,
        req_headers: dict[str, str],
        resp_body: bytes,
    ) -> None:
        origin = f"https://{host}"
        parsed = urllib.parse.urlparse(req_path)
        params = urllib.parse.parse_qs(parsed.query)

        if "/gacha/redirect" in parsed.path:
            pool_id = params.get("pool_id", [""])[0] or "unknown"
            role_id = params.get("role_id", [""])[0]
            world_id = params.get("world_id", [""])[0]
            html = resp_body.decode("utf-8", errors="ignore")
            tok_m = re.search(r'window\.GACHA_ACCESS_TOKEN\s*=\s*"([^"]*)"', html)
            list_m = re.search(r'window\.GACHA_LIST_URL\s*=\s*"([^"]*)"', html)
            token = tok_m.group(1) if tok_m else ""
            list_path = list_m.group(1) if list_m else DEFAULT_LIST_PATH

            if token:
                _, pool_name = POOL_ID_TO_CANONICAL.get(pool_id, (pool_id, f"Pool {pool_id}"))
                with self._lock:
                    existing = self.captured_pools.get(pool_id)
                    rows = existing.captured_rows if existing else []
                    self.captured_pools[pool_id] = CapturedPool(
                        pool_id=pool_id,
                        pool_name=pool_name,
                        origin=origin,
                        list_path=list_path,
                        access_token=token,
                        role_id=role_id,
                        world_id=world_id,
                        captured_rows=rows,
                    )
                    self._last_pool_id = pool_id
                    self.last_event = f"Captured token for {pool_name} (pool {pool_id})"
                logger.info("Captured Silver Palace token for pool_id=%s", pool_id)

        elif "/gacha/get_list" in parsed.path:
            auth = req_headers.get("authorization", "")
            token = auth.split(" ", 1)[1].strip() if auth.lower().startswith("bearer ") else ""
            try:
                payload = json.loads(resp_body.decode("utf-8", errors="ignore"))
            except Exception:
                return
            if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
                return
            log_data = payload["data"].get("log_data") or []

            with self._lock:
                # Identify pool by token match or pool_type_name or most recent redirect
                target_pool: Optional[CapturedPool] = None
                if token:
                    for cp in self.captured_pools.values():
                        if cp.access_token == token:
                            target_pool = cp
                            break
                if target_pool is None and self._last_pool_id:
                    target_pool = self.captured_pools.get(self._last_pool_id)

                if target_pool is None and token:
                    inferred_name = log_data[0].get("pool_type_name", "Captured Banner") if log_data else "Captured Banner"
                    key = f"tok_{len(self.captured_pools) + 1}"
                    target_pool = CapturedPool(
                        pool_id=key,
                        pool_name=inferred_name,
                        origin=origin,
                        list_path=parsed.path,
                        access_token=token,
                    )
                    self.captured_pools[key] = target_pool

                if target_pool is not None:
                    if log_data and log_data[0].get("pool_type_name"):
                        target_pool.pool_name = log_data[0]["pool_type_name"]
                    for row in log_data:
                        r_copy = dict(row)
                        if target_pool.pool_id:
                            r_copy["_pool_id"] = target_pool.pool_id
                        if target_pool.role_id:
                            r_copy["_role_id"] = target_pool.role_id
                        if r_copy not in target_pool.captured_rows:
                            target_pool.captured_rows.append(r_copy)
                    self.last_event = f"Captured {len(target_pool.captured_rows)} sample row(s) for {target_pool.pool_name}"

    def fetch_all_captured_records(self) -> tuple[list[dict], list[str]]:
        """
        Use captured `GACHA_ACCESS_TOKEN`s to paginate EVERY page (`1..total_page`)
        of each captured banner. Falls back to already-captured live rows if a token fails.
        """
        with self._lock:
            pools = list(self.captured_pools.values())

        all_rows: list[dict] = []
        warnings: list[str] = []

        for cp in pools:
            if cp.access_token:
                try:
                    pages = fetch_pool_pages(
                        origin=cp.origin,
                        list_path=cp.list_path,
                        access_token=cp.access_token,
                        pool_id=cp.pool_id,
                        role_id=cp.role_id,
                        world_id=cp.world_id,
                    )
                    all_rows.extend(pages)
                    continue
                except Exception as exc:
                    warnings.append(f"{cp.pool_name}: {exc}")

            if cp.captured_rows:
                all_rows.extend(cp.captured_rows)

        return all_rows, warnings

    def status(self) -> dict[str, Any]:
        with self._lock:
            pools_out = [
                {
                    "pool_id": cp.pool_id,
                    "pool_name": cp.pool_name,
                    "has_token": bool(cp.access_token),
                    "captured_rows": len(cp.captured_rows),
                }
                for cp in self.captured_pools.values()
            ]
        return {
            "active": self.active,
            "port": self.port,
            "ca_trusted": is_ca_trusted(),
            "captured_count": len(pools_out),
            "pools": pools_out,
            "last_event": self.last_event,
        }


# Singleton active session for the server
_active_session: Optional[LiveCaptureSession] = None
_session_lock = threading.Lock()


def get_live_capture_status() -> dict[str, Any]:
    with _session_lock:
        if _active_session is not None:
            return _active_session.status()
    return {
        "active": False,
        "port": 0,
        "ca_trusted": is_ca_trusted(),
        "captured_count": 0,
        "pools": [],
        "last_event": "",
    }


def start_live_capture(use_windows_proxy: bool = True) -> dict[str, Any]:
    global _active_session
    with _session_lock:
        if _active_session is not None and _active_session.active:
            return _active_session.status()
        sess = LiveCaptureSession(use_windows_proxy=use_windows_proxy)
        status = sess.start()
        _active_session = sess
        return status


def stop_live_capture(fetch_and_clear: bool = False) -> tuple[dict[str, Any], list[dict], list[str]]:
    global _active_session
    with _session_lock:
        sess = _active_session
        if sess is None:
            restore_windows_proxy()
            return get_live_capture_status(), [], []
        sess.stop()
        rows: list[dict] = []
        warnings: list[str] = []
        if fetch_and_clear:
            rows, warnings = sess.fetch_all_captured_records()
            _active_session = None
        return sess.status(), rows, warnings

"""
Voithea Host Agent (Windows)
Serves this PC's stats and runs a few fixed actions for the Voithea phone app.
Needs: pip install psutil pywin32
"""

import ctypes
import hmac
import json
import os
import platform
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tkinter import messagebox

import psutil

PORT = 8765
SAMPLE_SECONDS = 1.0
PROCESS_SCAN_SECONDS = 5.0
WIFI_SCAN_SECONDS = 10.0
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Voithea")
TOKEN_FILE = os.path.join(APP_DIR, "host_token.txt")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Used only if Windows cannot list the Wi-Fi adapters.
WIFI_NAME_PATTERN = re.compile(r"wi-?fi|wlan|wireless", re.IGNORECASE)

# Lists physical Wi-Fi adapters by hardware type, not by name.
WIFI_ADAPTER_SCRIPT = (
    "Get-NetAdapter -Physical | Where-Object { $_.NdisPhysicalMedium -eq 9 -or "
    "$_.InterfaceDescription -match 'Wi-?Fi|Wireless|802\\.11' } | "
    "Select-Object -ExpandProperty Name"
)

# Stream dock: the only sites the phone can open. Anything else is refused.
SITE_URLS = {
    "open_youtube": "https://www.youtube.com",
    "open_ytmusic": "https://music.youtube.com",
    "open_spotify": "https://open.spotify.com",
    "open_gmail": "https://mail.google.com",
    "open_claude": "https://claude.ai",
    "open_chatgpt": "https://chatgpt.com",
    "open_gemini": "https://gemini.google.com",
    "open_github": "https://github.com",
}
VK_VOLUME_MUTE = 0xAD
KEYEVENTF_KEYUP = 0x0002

TOKEN = ""
SAMPLER = None


def run_command(args, timeout=8):
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
        return result.stdout
    except Exception:
        return ""


def run_powershell(command):
    return run_command(["powershell", "-NoProfile", "-Command", command]).strip()


def parse_netsh(text):
    """Returns {adapter name: {ssid, signalPercent, linkMbps, state}} from 'netsh wlan show interfaces'."""
    details = {}
    current = None
    for line in text.splitlines():
        match = re.match(r"^\s*([A-Za-z][A-Za-z ()]*?)\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        key, value = match.group(1).strip(), match.group(2)

        if key == "Name":
            current = {}
            details[value] = current
            continue
        if current is None:
            continue

        if key == "State":
            current["state"] = value.lower()
        elif key == "SSID":
            current["ssid"] = value
        elif key == "Signal":
            digits = re.match(r"(\d+)", value)
            current["signalPercent"] = int(digits.group(1)) if digits else None
        elif key == "Receive rate (Mbps)":
            try:
                current["linkMbps"] = float(value)
            except ValueError:
                current["linkMbps"] = None
    return details


def run_action(action):
    """Runs one fixed action. Returns a message, or None if the action is not allowed."""
    if action in SITE_URLS:
        os.startfile(SITE_URLS[action])  # opens in the PC's default browser
        return "Opened on your PC."

    if action == "lock":
        ctypes.windll.user32.LockWorkStation()
        return "PC locked."

    if action == "mute_toggle":
        # Presses the hardware mute key, so it toggles the PC's real mute state.
        ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, KEYEVENTF_KEYUP, 0)
        return "Mute toggled."

    if action == "task_manager":
        subprocess.Popen(["taskmgr.exe"], creationflags=NO_WINDOW)
        return "Task Manager opened."

    return None


class GpuCounter:
    """Reads Windows GPU Engine counters (works for Intel UHD, NVIDIA and AMD)."""

    def __init__(self):
        self.pdh = None
        self.query = None
        self.counters = []
        try:
            import win32pdh
            self.pdh = win32pdh
            self.query = win32pdh.OpenQuery()
            paths = win32pdh.ExpandCounterPath(r"\GPU Engine(*)\Utilization Percentage")
            self.counters = [(p, win32pdh.AddCounter(self.query, p)) for p in paths]
            win32pdh.CollectQueryData(self.query)
        except Exception:
            self.query = None

    def sample(self):
        """Returns (overall_percent, [(engine_name, percent), ...])."""
        if self.query is None:
            return 0.0, []
        try:
            self.pdh.CollectQueryData(self.query)
        except Exception:
            return 0.0, []

        per_engine = {}
        for path, handle in self.counters:
            try:
                _, value = self.pdh.GetFormattedCounterValue(handle, self.pdh.PDH_FMT_DOUBLE)
            except Exception:
                continue
            instance = path.split("(", 1)[1].rsplit(")", 1)[0]
            engine = instance.split("engtype_")[-1] if "engtype_" in instance else instance
            per_engine[engine] = per_engine.get(engine, 0.0) + value

        engines = sorted(
            ((name, min(100.0, total)) for name, total in per_engine.items() if total > 0.05),
            key=lambda item: item[1],
            reverse=True,
        )
        overall = engines[0][1] if engines else 0.0
        return overall, engines[:6]


class WifiScanner(threading.Thread):
    """Finds the Wi-Fi adapters and their connection details. Runs slowly, away from the sampler."""

    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.adapter_names = set()
        self.details = {}

    def run(self):
        while True:
            try:
                self.refresh()
            except Exception:
                pass
            time.sleep(WIFI_SCAN_SECONDS)

    def refresh(self):
        output = run_powershell(WIFI_ADAPTER_SCRIPT)
        names = {line.strip() for line in output.splitlines() if line.strip()}
        details = parse_netsh(run_command(["netsh", "wlan", "show", "interfaces"]))
        with self.lock:
            self.adapter_names = names
            self.details = details

    def snapshot(self):
        with self.lock:
            return set(self.adapter_names), dict(self.details)


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.lock = threading.Lock()
        self.snapshot = None

        self.cpu_name = run_powershell("(Get-CimInstance Win32_Processor).Name") or platform.processor()
        self.gpu_name = run_powershell(
            "(Get-CimInstance Win32_VideoController | Select-Object -First 1).Name"
        ) or "GPU"
        self.gpu = GpuCounter()
        self.wifi = WifiScanner()
        self.wifi.start()

        self.cores = psutil.cpu_count(logical=False) or 1
        self.logical = psutil.cpu_count(logical=True) or 1
        freq = psutil.cpu_freq()
        self.base_ghz = round((freq.max or freq.current) / 1000, 2) if freq else 0.0

        self.last_disk = psutil.disk_io_counters()
        self.last_net = psutil.net_io_counters(pernic=True)
        self.last_time = time.time()
        self.last_process_scan = 0.0
        self.processes = self.threads = self.handles = 0

    def run(self):
        psutil.cpu_percent(percpu=True)  # prime the counter
        while True:
            time.sleep(SAMPLE_SECONDS)
            try:
                self.take_sample()
            except Exception:
                pass  # one bad reading must not stop the sampler

    def scan_processes(self):
        processes = threads = handles = 0
        for proc in psutil.process_iter():
            processes += 1
            try:
                threads += proc.num_threads()
                handles += proc.num_handles()
            except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
        self.processes, self.threads, self.handles = processes, threads, handles

    def take_sample(self):
        now = time.time()
        dt = max(now - self.last_time, 0.001)
        self.last_time = now

        per_core = psutil.cpu_percent(percpu=True, interval=None)
        overall = sum(per_core) / len(per_core) if per_core else 0.0
        freq = psutil.cpu_freq()
        speed = freq.current / 1000 if freq else 0.0

        if now - self.last_process_scan >= PROCESS_SCAN_SECONDS:
            self.scan_processes()
            self.last_process_scan = now

        vm = psutil.virtual_memory()

        disk_now = psutil.disk_io_counters()
        disk_read = max(0.0, (disk_now.read_bytes - self.last_disk.read_bytes) / dt)
        disk_write = max(0.0, (disk_now.write_bytes - self.last_disk.write_bytes) / dt)
        self.last_disk = disk_now
        try:
            disk_percent = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").percent
        except OSError:
            disk_percent = 0.0

        # Network: find the Wi-Fi adapter that is up, has an IPv4 address, and carries the most traffic.
        adapter_names, wifi_details = self.wifi.snapshot()
        addresses = psutil.net_if_addrs()
        net_now = psutil.net_io_counters(pernic=True)
        if_stats = psutil.net_if_stats()
        networks = []
        for name, counters in net_now.items():
            previous = self.last_net.get(name)
            if previous is None or "loopback" in name.lower():
                continue
            stats = if_stats.get(name)
            is_up = bool(stats and stats.isup)
            has_ipv4 = any(
                addr.family == socket.AF_INET and not addr.address.startswith("169.254")
                for addr in addresses.get(name, [])
            )
            if adapter_names:
                is_wifi = name in adapter_names
            else:
                is_wifi = bool(WIFI_NAME_PATTERN.search(name))

            networks.append({
                "name": name,
                "isWifi": is_wifi,
                "up": is_up,
                "connected": is_up and has_ipv4,
                "active": False,
                "sentBps": round(max(0.0, (counters.bytes_sent - previous.bytes_sent) / dt)),
                "recvBps": round(max(0.0, (counters.bytes_recv - previous.bytes_recv) / dt)),
            })
        self.last_net = net_now

        candidates = [n for n in networks if n["isWifi"] and n["connected"]]
        active = max(candidates, key=lambda n: n["sentBps"] + n["recvBps"], default=None)
        wifi_info = None
        if active is not None:
            active["active"] = True
            wifi_info = {"adapter": active["name"], **wifi_details.get(active["name"], {})}

        gpu_overall, engines = self.gpu.sample()

        data = {
            "host": socket.gethostname(),
            "timestamp": now,
            "cpu": {
                "name": self.cpu_name,
                "percent": round(overall, 1),
                "perCore": [round(v, 1) for v in per_core],
                "speedGhz": round(speed, 2),
                "baseGhz": self.base_ghz,
                "cores": self.cores,
                "logical": self.logical,
                "processes": self.processes,
                "threads": self.threads,
                "handles": self.handles,
                "uptimeSeconds": int(now - psutil.boot_time()),
            },
            "memory": {
                "totalGb": round(vm.total / 1024 ** 3, 2),
                "usedGb": round((vm.total - vm.available) / 1024 ** 3, 2),
                "percent": round(vm.percent, 1),
            },
            "disk": {
                "name": "Disk (C:)",
                "percent": round(disk_percent, 1),
                "readBps": round(disk_read),
                "writeBps": round(disk_write),
            },
            "networks": networks,
            "wifi": wifi_info,
            "gpu": {
                "name": self.gpu_name,
                "percent": round(gpu_overall, 1),
                "engines": [{"name": n, "percent": round(p, 1)} for n, p in engines],
            },
        }

        with self.lock:
            self.snapshot = data


class Handler(BaseHTTPRequestHandler):
    server_version = "VoithreaHost/1.0"

    def _authorized(self):
        supplied = self.headers.get("Authorization", "").encode()
        expected = ("Bearer " + TOKEN).encode()
        return hmac.compare_digest(supplied, expected)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True, "host": socket.gethostname()})

        if self.path != "/stats":
            return self._send(404, {"ok": False, "error": "Not found."})

        if not self._authorized():
            return self._send(401, {"ok": False, "error": "Bad token."})

        with SAMPLER.lock:
            data = SAMPLER.snapshot
        if data is None:
            return self._send(503, {"ok": False, "error": "Still starting, try again."})

        self._send(200, {"ok": True, **data})

    def do_POST(self):
        if self.path != "/command":
            return self._send(404, {"ok": False, "error": "Not found."})

        if not self._authorized():
            return self._send(401, {"ok": False, "error": "Bad token."})

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > 4096:
            return self._send(400, {"ok": False, "error": "Bad request."})

        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            action = str(body.get("action", ""))
        except Exception:
            return self._send(400, {"ok": False, "error": "Bad request."})

        try:
            message = run_action(action)
        except Exception as exc:
            return self._send(500, {"ok": False, "error": f"Could not run that: {exc}"})

        if message is None:
            return self._send(400, {"ok": False, "error": "Unknown action."})

        self._send(200, {"ok": True, "message": message})

    def _send(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def load_or_create_token():
    os.makedirs(APP_DIR, exist_ok=True)
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, "r", encoding="utf-8") as f:
            token = f.read().strip()
        if token:
            return token, False
    token = secrets.token_urlsafe(18)
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(token)
    return token, True


def local_ip():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))  # no packets are sent
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def show_info(title, message):
    root = tk.Tk()
    root.withdraw()
    messagebox.showinfo(title, message, parent=root)
    root.destroy()


def main():
    global TOKEN, SAMPLER

    token, first_run = load_or_create_token()
    info = (
        f"PC address: {local_ip()}:{PORT}\n"
        f"Token: {token}\n\n"
        "Paste the address and token into Voithea. Keep the token private."
    )

    if "--show-token" in sys.argv:
        show_info("Voithea Host", info)
        return

    TOKEN = token
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError:
        show_info("Voithea Host", f"Voithea Host is already running on port {PORT}.")
        return

    SAMPLER = Sampler()
    SAMPLER.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()

    if first_run:
        show_info(
            "Voithea Host",
            "Voithea Host is running in the background.\n\n" + info +
            "\n\nIf Windows asks about the firewall, allow access on Private networks."
        )

    threading.Event().wait()  # keep the process alive


if __name__ == "__main__":
    main()
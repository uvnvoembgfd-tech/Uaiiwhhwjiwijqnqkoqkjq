import os
import io
import sys
import glob
import time
import subprocess
import importlib

# Fix buat exe --noconsole: tanpa jendela CMD, stdout/stderr jadi None,
# dan beberapa library (speedtest-cli dll) error saat import karena itu.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

# Biar subprocess nggak munculin jendela CMD sekilas pas exe --noconsole
CREATE_NO_WINDOW = 0x08000000


def ensure(package, module):
    """Install otomatis kalau library belum ada (hanya efektif saat dijalankan
    lewat python biasa; di dalam exe, pastikan semua lib sudah di-pip install
    SEBELUM proses build PyInstaller, karena baris ini tidak akan bisa install
    apa pun di dalam exe)."""
    try:
        importlib.import_module(module)
    except ImportError:
        print(f"Menginstall {package}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", package])


ensure("pyTelegramBotAPI", "telebot")
ensure("psutil", "psutil")
ensure("pillow", "PIL")
ensure("pycaw", "pycaw")
ensure("comtypes", "comtypes")
ensure("pyautogui", "pyautogui")
ensure("opencv-python", "cv2")
ensure("numpy", "numpy")
ensure("speedtest-cli", "speedtest")

import ctypes
import socket
import winreg
import threading

import psutil
import telebot
from PIL import ImageGrab

# ====== KONFIGURASI ======
TOKEN = "8958125111:AAHhntk7_W_1F4q6bdbbm09jK3f_pltsLhM"
MY_CHAT_ID = 8785834532

# ====== DAFTAR SERVER API — COBA SATU-SATU OTOMATIS ======
SERVER_LIST = [
    None,  # API resmi Telegram
    'https://tgapi.duckdns.org/',
    'https://tg.345673.xyz/',
    'https://api.tg.rip/',
    'https://tg-api.vercel.app/',
    'https://telegram-api.your-org.workers.dev/',
    'https://tg-api.rf.gd/',
    'https://telegram-bot-api.dev/',
]

bot = None
for server_url in SERVER_LIST:
    nama_server = server_url if server_url else 'API Telegram Resmi'
    print(f"Mencoba: {nama_server}...")
    try:
        if server_url:
            bot = telebot.TeleBot(TOKEN, server=server_url)
        else:
            bot = telebot.TeleBot(TOKEN)
        # Tes koneksi
        bot.get_me()
        print(f"✅ BERHASIL pakai: {nama_server}")
        break
    except Exception as e:
        print(f"❌ Gagal: {nama_server} — {type(e).__name__}")
        bot = None

if bot is None:
    print("⚠️ SEMUA server gagal nyambung. Coba nyalakan VPN lalu jalankan ulang.")
    time.sleep(5)
    sys.exit(1)


def is_authorized(message):
    return message.from_user.id == MY_CHAT_ID


# ====== DAFTAR APP (di-cache 5 menit) ======
_apps_cache = {"data": {}, "time": 0}
CACHE_TTL = 300


def get_installed_apps(force=False):
    if not force and time.time() - _apps_cache["time"] < CACHE_TTL and _apps_cache["data"]:
        return _apps_cache["data"]

    paths = [
        r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\**\*.lnk",
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\**\*.lnk"),
        os.path.expandvars(r"%USERPROFILE%\Desktop\*.lnk"),
        os.path.expandvars(r"%USERPROFILE%\Desktop\*.url"),
        r"C:\Users\Public\Desktop\*.lnk",
        r"C:\Users\Public\Desktop\*.url",
    ]
    apps = {}
    for path in paths:
        for file in glob.glob(path, recursive=True):
            name = os.path.splitext(os.path.basename(file))[0].lower()
            apps[name] = file

    _apps_cache["data"] = apps
    _apps_cache["time"] = time.time()
    return apps


@bot.message_handler(commands=['openapp'])
def open_app(message):
    if not is_authorized(message):
        return
    try:
        app_name = message.text.split(' ', 1)[1].strip().lower()
    except IndexError:
        bot.reply_to(message, "Format: /openapp nama_app\nKetik /listapps buat liat semua app.")
        return

    apps = get_installed_apps()
    match = apps.get(app_name)

    if not match:
        matches = sorted((k for k in apps if app_name in k), key=len)
        if len(matches) == 1:
            match = apps[matches[0]]
        elif len(matches) > 1:
            daftar = "\n".join(f"- {m}" for m in matches[:10])
            bot.reply_to(message, f"Ada beberapa yang cocok:\n{daftar}\nSebutkan lebih spesifik.")
            return

    if match:
        try:
            os.startfile(match)
            bot.reply_to(message, f"Membuka {app_name}...")
        except Exception as e:
            bot.reply_to(message, f"Gagal membuka: {e}")
    else:
        bot.reply_to(message, f"App '{app_name}' nggak ketemu.")


@bot.message_handler(commands=['listapps'])
def list_apps(message):
    if not is_authorized(message):
        return
    names = sorted(get_installed_apps(force=True).keys())
    teks = f"{len(names)} app terdeteksi:\n" + "\n".join(f"- {k}" for k in names)
    for i in range(0, len(teks), 4000):
        bot.reply_to(message, teks[i:i + 4000])


# ====== /close ======
PROTECTED = {
    "system", "explorer.exe", "csrss.exe", "winlogon.exe",
    "services.exe", "svchost.exe", "lsass.exe",
    "python.exe", "pythonw.exe",
}


@bot.message_handler(commands=['close'])
def close_app(message):
    if not is_authorized(message):
        return
    try:
        target = message.text.split(' ', 1)[1].strip().lower()
    except IndexError:
        bot.reply_to(message, "Format: /close nama_proses\nContoh: /close chrome\nLiat daftar proses: /taskmanager")
        return

    procs = []
    for p in psutil.process_iter(['name']):
        name = (p.info['name'] or '').lower()
        if target in name and name not in PROTECTED:
            procs.append(p)

    if not procs:
        bot.reply_to(message, f"Proses '{target}' nggak ketemu.")
        return

    nama_set = sorted({p.info['name'] for p in procs})
    if len(nama_set) > 3:
        daftar = "\n".join(f"- {n}" for n in nama_set[:15])
        bot.reply_to(message, f"Terlalu banyak yang cocok:\n{daftar}\nSebutkan lebih spesifik.")
        return

    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=3)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass

    bot.reply_to(message, f"Ditutup: {', '.join(nama_set)} ({len(procs)} proses)")


# ====== /taskmanager (CPU, GPU, RAM) ======
def get_gpu_info():
    # NVIDIA
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            text=True, timeout=5, creationflags=CREATE_NO_WINDOW
        ).strip()
        hasil = []
        for line in out.splitlines():
            name, util, mu, mt, temp = [x.strip() for x in line.split(",")]
            hasil.append(f"{name}\n  Usage: {util}% | VRAM: {mu}/{mt} MB | Suhu: {temp}°C")
        return "\n".join(hasil)
    except Exception:
        pass

    # Fallback AMD/Intel
    try:
        ps = ("(Get-Counter '\\GPU Engine(*engtype_3D*)\\Utilization Percentage')"
              ".CounterSamples | Measure-Object CookedValue -Sum | "
              "Select-Object -ExpandProperty Sum")
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True, timeout=10, creationflags=CREATE_NO_WINDOW
        ).strip()
        return f"GPU 3D usage: {min(float(out.replace(',', '.')), 100):.0f}%"
    except Exception:
        return "GPU: data nggak bisa dibaca."


@bot.message_handler(commands=['taskmanager'])
def task_manager(message):
    if not is_authorized(message):
        return

    try:
        subprocess.Popen(["taskmgr.exe"])
    except Exception:
        pass

    per_core = psutil.cpu_percent(interval=1, percpu=True)
    total = sum(per_core) / len(per_core)
    freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()

    teks = (
        f"CPU: {total:.0f}%"
        + (f" @ {freq.current / 1000:.2f} GHz" if freq else "")
        + f"\nCore: {' '.join(f'{c:.0f}' for c in per_core)}\n\n"
        f"GPU:\n{get_gpu_info()}\n\n"
        f"RAM: {mem.percent}% ({mem.used / 1e9:.1f}/{mem.total / 1e9:.1f} GB)"
    )
    bot.reply_to(message, teks)


# ====== /shutdown & /batal ======
@bot.message_handler(commands=['shutdown'])
def shutdown_pc(message):
    if not is_authorized(message):
        return
    subprocess.Popen(["shutdown", "/s", "/t", "15"], creationflags=CREATE_NO_WINDOW)
    bot.reply_to(message, "PC mati 15 detik lagi. Batalin: /batal")


@bot.message_handler(commands=['batal'])
def cancel_shutdown(message):
    if not is_authorized(message):
        return
    subprocess.Popen(["shutdown", "/a"], creationflags=CREATE_NO_WINDOW)
    bot.reply_to(message, "Shutdown dibatalkan.")


# ====== /screenshot ======
def send_screenshot(chat_id):
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    buf.seek(0)
    bot.send_photo(chat_id, buf)


@bot.message_handler(commands=['screenshot'])
def screenshot(message):
    if not is_authorized(message):
        return
    try:
        send_screenshot(message.chat.id)
    except Exception as e:
        bot.reply_to(message, f"Gagal screenshot: {e}")


# ====== /volume & /mute ======
def set_volume(percent):
    from ctypes import cast, POINTER
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    volume = cast(interface, POINTER(IAudioEndpointVolume))
    volume.SetMasterVolumeLevelScalar(percent / 100, None)


def set_mute(mute):
    from ctypes import cast, POINTER
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    devices = AudioUtilities.GetSpeakers()
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    volume = cast(interface, POINTER(IAudioEndpointVolume))
    volume.SetMute(1 if mute else 0, None)


@bot.message_handler(commands=['volume'])
def volume_cmd(message):
    if not is_authorized(message):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(message, "Format: /volume 0-100")
        return
    persen = max(0, min(100, int(parts[1])))
    try:
        ensure("pycaw", "pycaw")
        ensure("comtypes", "comtypes")
        set_volume(persen)
        bot.reply_to(message, f"Volume diatur ke {persen}%")
    except Exception as e:
        bot.reply_to(message, f"Gagal atur volume: {e}")


@bot.message_handler(commands=['mute'])
def mute_cmd(message):
    if not is_authorized(message):
        return
    try:
        ensure("pycaw", "pycaw")
        ensure("comtypes", "comtypes")
        set_mute(True)
        bot.reply_to(message, "Suara di-mute.")
    except Exception as e:
        bot.reply_to(message, f"Gagal mute: {e}")


@bot.message_handler(commands=['unmute'])
def unmute_cmd(message):
    if not is_authorized(message):
        return
    try:
        ensure("pycaw", "pycaw")
        ensure("comtypes", "comtypes")
        set_mute(False)
        bot.reply_to(message, "Suara di-unmute.")
    except Exception as e:
        bot.reply_to(message, f"Gagal unmute: {e}")


# ====== /lock ======
@bot.message_handler(commands=['lock'])
def lock_cmd(message):
    if not is_authorized(message):
        return
    try:
        ctypes.windll.user32.LockWorkStation()
        bot.reply_to(message, "Layar PC dikunci.")
    except Exception as e:
        bot.reply_to(message, f"Gagal mengunci: {e}")


# ====== /restart ======
@bot.message_handler(commands=['restart'])
def restart_pc(message):
    if not is_authorized(message):
        return
    subprocess.Popen(["shutdown", "/r", "/t", "15"], creationflags=CREATE_NO_WINDOW)
    bot.reply_to(message, "PC restart 15 detik lagi. Batalin: /batal")


# ====== /status ======
def get_gpu_temp():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            text=True, timeout=5, creationflags=CREATE_NO_WINDOW
        ).strip().splitlines()
        return max(float(x) for x in out)
    except Exception:
        return None


@bot.message_handler(commands=['status'])
def status_cmd(message):
    if not is_authorized(message):
        return
    try:
        cpu = psutil.cpu_percent(interval=1)
        mem = psutil.virtual_memory()
        batt = psutil.sensors_battery()
        uptime = time.time() - psutil.boot_time()
        jam = int(uptime // 3600)
        menit = int((uptime % 3600) // 60)
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            ip = "?"
        teks = (
            f"CPU: {cpu:.0f}%\n"
            f"RAM: {mem.percent}% ({mem.used/1e9:.1f}/{mem.total/1e9:.1f} GB)\n"
        )
        if batt:
            status_batt = "Charging" if batt.power_plugged else "Discharging"
            teks += f"Baterai: {batt.percent}% ({status_batt})\n"
        teks += f"Uptime: {jam}j {menit}m\nIP lokal: {ip}\n\nGPU:\n{get_gpu_info()}"
        bot.reply_to(message, teks)
    except Exception as e:
        bot.reply_to(message, f"Gagal ambil status: {e}")


# ====== /kirimfile ======
@bot.message_handler(commands=['kirimfile'])
def kirimfile_cmd(message):
    if not is_authorized(message):
        return
    try:
        path = message.text.split(' ', 1)[1].strip()
    except IndexError:
        bot.reply_to(message, "Format: /kirimfile path_file\nContoh: /kirimfile C:\\Users\\Administrator\\Downloads\\foto.jpg")
        return
    if not os.path.isfile(path):
        bot.reply_to(message, "File nggak ketemu. Cek lagi path-nya.")
        return
    ukuran = os.path.getsize(path) / 1e6
    if ukuran > 49:
        bot.reply_to(message, f"File {ukuran:.0f} MB, kebesaran buat Telegram (maks 50 MB).")
        return
    try:
        with open(path, "rb") as f:
            bot.send_document(message.chat.id, f, timeout=180)
    except Exception as e:
        bot.reply_to(message, f"Gagal kirim: {e}")


# ====== /download (terima file dari Telegram, simpan ke PC) ======
DOWNLOAD_DIR = os.path.expandvars(r"%USERPROFILE%\Downloads\dari_telegram")


@bot.message_handler(commands=['download'])
def download_help(message):
    if not is_authorized(message):
        return
    bot.reply_to(message, f"Kirim file apa aja ke chat ini, nanti otomatis tersimpan di PC:\n{DOWNLOAD_DIR}")


@bot.message_handler(content_types=['document', 'photo', 'video'])
def receive_file(message):
    if not is_authorized(message):
        return
    try:
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        if message.content_type == 'document':
            file_info

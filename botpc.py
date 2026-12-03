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

# ====== KONFIGURASI (ISI SENDIRI / PAKAI YANG LAMA) ======
TOKEN = "8958125111:AAHhntk7_W_1F4q6bdbbm09jK3f_pltsLhM"
MY_CHAT_ID = 8785834532

bot = telebot.TeleBot(TOKEN)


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
            file_info = bot.get_file(message.document.file_id)
            nama = message.document.file_name or f"file_{int(time.time())}"
        elif message.content_type == 'photo':
            file_info = bot.get_file(message.photo[-1].file_id)
            nama = f"foto_{int(time.time())}.jpg"
            _last_photo["file_id"] = message.photo[-1].file_id
        else:
            file_info = bot.get_file(message.video.file_id)
            nama = message.video.file_name or f"video_{int(time.time())}.mp4"
        data = bot.download_file(file_info.file_path)
        path = os.path.join(DOWNLOAD_DIR, nama)
        with open(path, "wb") as f:
            f.write(data)
        bot.reply_to(message, f"Tersimpan di PC: {path}")
    except Exception as e:
        bot.reply_to(message, f"Gagal simpan: {e}")


# ====== /cmd (jalankan perintah CMD) ======
@bot.message_handler(commands=['cmd'])
def cmd_run(message):
    if not is_authorized(message):
        return
    try:
        perintah = message.text.split(' ', 1)[1]
    except IndexError:
        bot.reply_to(message, "Format: /cmd perintah\nContoh: /cmd dir")
        return
    try:
        hasil = subprocess.run(
            perintah, shell=True, capture_output=True, text=True, timeout=30,
            creationflags=CREATE_NO_WINDOW
        )
        out = (hasil.stdout or "") + (hasil.stderr or "")
        if not out.strip():
            out = "(tidak ada output)"
        for i in range(0, len(out), 3500):
            bot.reply_to(message, out[i:i + 3500])
    except subprocess.TimeoutExpired:
        bot.reply_to(message, "Perintah timeout (lebih dari 30 detik).")
    except Exception as e:
        bot.reply_to(message, f"Gagal jalankan: {e}")


# ====== /ketik (ketik teks di PC) ======
@bot.message_handler(commands=['ketik'])
def ketik_cmd(message):
    if not is_authorized(message):
        return
    try:
        teks = message.text.split(' ', 1)[1]
    except IndexError:
        bot.reply_to(message, "Format: /ketik teks_yang_mau_diketik\nKlik dulu kolom target di PC, teks diketik 2 detik kemudian.")
        return
    try:
        ensure("pyautogui", "pyautogui")
        import pyautogui
        bot.reply_to(message, "Siap-siap, ngetik 2 detik lagi...")
        time.sleep(2)
        pyautogui.typewrite(teks, interval=0.02)
        bot.reply_to(message, "Selesai ngetik di PC.")
    except Exception as e:
        bot.reply_to(message, f"Gagal mengetik: {e}")


# ====== /autostart (jalan otomatis tiap PC nyala) ======
@bot.message_handler(commands=['autostart'])
def autostart_cmd(message):
    if not is_authorized(message):
        return
    try:
        startup_dir = os.path.join(
            os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup"
        )
        script_path = os.path.abspath(__file__)
        pythonw = sys.executable.replace("python.exe", "pythonw.exe")
        bat_path = os.path.join(startup_dir, "bot_pc.bat")
        with open(bat_path, "w") as f:
            f.write(
                '@echo off\r\n'
                f'cd /d "{os.path.dirname(script_path)}"\r\n'
                f'start "" "{pythonw}" "{script_path}"\r\n'
            )
        bot.reply_to(message, f"Bot bakal jalan otomatis tiap PC nyala.\nFile: {bat_path}\nUntuk matiin, hapus file itu.")
    except Exception as e:
        bot.reply_to(message, f"Gagal setup autostart: {e}")


# ====== /alert (peringatan CPU/GPU tinggi) ======
ALERT_CPU = 90
ALERT_TEMP = 85
_alert_state = {"chat_id": None, "last_sent": 0}


def monitor_loop():
    while True:
        try:
            if _alert_state["chat_id"]:
                cpu = psutil.cpu_percent(interval=5)
                temp = get_gpu_temp()
                masalah = []
                if cpu >= ALERT_CPU:
                    masalah.append(f"CPU {cpu:.0f}%")
                if temp is not None and temp >= ALERT_TEMP:
                    masalah.append(f"Suhu GPU {temp:.0f}°C")
                if masalah and time.time() - _alert_state["last_sent"] > 300:
                    bot.send_message(_alert_state["chat_id"], "Peringatan: " + ", ".join(masalah))
                    _alert_state["last_sent"] = time.time()
            else:
                time.sleep(5)
        except Exception:
            time.sleep(5)


@bot.message_handler(commands=['alert'])
def alert_cmd(message):
    if not is_authorized(message):
        return
    parts = message.text.split()
    if len(parts) > 1 and parts[1].lower() == "off":
        _alert_state["chat_id"] = None
        bot.reply_to(message, "Peringatan CPU/GPU dimatikan.")
    else:
        _alert_state["chat_id"] = message.chat.id
        bot.reply_to(message, f"Peringatan nyala: kirim pesan kalau CPU >= {ALERT_CPU}% atau suhu GPU >= {ALERT_TEMP}°C.\n/alert off buat matiin.")


# ====== /newuser (bikin akun Windows baru) ======
@bot.message_handler(commands=['newuser'])
def newuser_cmd(message):
    if not is_authorized(message):
        return
    parts = message.text.split(' ', 2)
    if len(parts) < 3:
        bot.reply_to(message, "Format: /newuser nama_user password\nContoh: /newuser Budi Rahasia123\n\nCatatan: bot harus dijalankan sebagai Administrator.")
        return
    nama, password = parts[1], parts[2]
    try:
        hasil = subprocess.run(
            ["net", "user", nama, password, "/add"],
            capture_output=True, text=True, timeout=15,
            creationflags=CREATE_NO_WINDOW
        )
        out = (hasil.stdout + hasil.stderr).strip()
        if hasil.returncode == 0:
            bot.reply_to(message, f"User '{nama}' berhasil dibuat.\n\nHapus pesan ini biar password nggak numpuk di chat.")
        else:
            bot.reply_to(message, f"Gagal: {out or 'tidak diketahui'}")
    except Exception as e:
        bot.reply_to(message, f"Gagal bikin user: {e}")


@bot.message_handler(commands=['deluser'])
def deluser_cmd(message):
    if not is_authorized(message):
        return
    try:
        nama = message.text.split(' ', 1)[1].strip()
    except IndexError:
        bot.reply_to(message, "Format: /deluser nama_user")
        return
    try:
        hasil = subprocess.run(
            ["net", "user", nama, "/delete"],
            capture_output=True, text=True, timeout=15,
            creationflags=CREATE_NO_WINDOW
        )
        out = (hasil.stdout + hasil.stderr).strip()
        bot.reply_to(message, out if out else f"User '{nama}' dihapus.")
    except Exception as e:
        bot.reply_to(message, f"Gagal hapus user: {e}")


@bot.message_handler(commands=['listuser'])
def listuser_cmd(message):
    if not is_authorized(message):
        return
    try:
        hasil = subprocess.run(
            ["net", "user"], capture_output=True, text=True, timeout=15,
            creationflags=CREATE_NO_WINDOW
        )
        bot.reply_to(message, hasil.stdout.strip())
    except Exception as e:
        bot.reply_to(message, f"Gagal ambil daftar user: {e}")


# ====== /webcam ======
@bot.message_handler(commands=['webcam'])
def webcam_cmd(message):
    if not is_authorized(message):
        return
    try:
        import cv2
        cam = cv2.VideoCapture(0)
        ok, frame = cam.read()
        cam.release()
        if not ok:
            bot.reply_to(message, "Gagal mengakses webcam. Pastikan webcam ada dan nggak dipakai app lain.")
            return
        ok, buf = cv2.imencode(".jpg", frame)
        bot.send_photo(message.chat.id, io.BytesIO(buf.tobytes()))
    except Exception as e:
        bot.reply_to(message, f"Gagal ambil foto webcam: {e}")


# ====== /speedtest ======
@bot.message_handler(commands=['speedtest'])
def speedtest_cmd(message):
    if not is_authorized(message):
        return
    bot.reply_to(message, "Tes kecepatan internet, tunggu sekitar 30 detik...")
    try:
        import speedtest
        st = speedtest.Speedtest()
        st.get_best_server()
        down = st.download() / 1e6
        up = st.upload() / 1e6
        ping = st.results.ping
        bot.reply_to(message, f"Download: {down:.1f} Mbps\nUpload: {up:.1f} Mbps\nPing: {ping:.0f} ms")
    except Exception as e:
        bot.reply_to(message, f"Gagal tes kecepatan: {e}")


# ====== /startup ======
@bot.message_handler(commands=['startup'])
def startup_cmd(message):
    if not is_authorized(message):
        return
    items = []
    try:
        for hive, path in [
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run"),
        ]:
            try:
                key = winreg.OpenKey(hive, path)
                i = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, i)
                        items.append(f"{name}: {value}")
                        i += 1
                    except OSError:
                        break
                winreg.CloseKey(key)
            except OSError:
                pass

        startup_dir = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup")
        if os.path.isdir(startup_dir):
            for f in os.listdir(startup_dir):
                items.append(f"[folder] {f}")

        teks = "Aplikasi yang jalan otomatis saat Windows nyala:\n\n" + ("\n".join(items) if items else "(tidak ada)")
        for i in range(0, len(teks), 3500):
            bot.reply_to(message, teks[i:i + 3500])
    except Exception as e:
        bot.reply_to(message, f"Gagal ambil daftar startup: {e}")


# ====== /wallpaper (pakai foto terakhir yang kamu kirim, mode bisa dipilih) ======
WALLPAPER_PATH = os.path.join(os.environ["APPDATA"], "wallpaper_bot.jpg")
_last_photo = {"file_id": None}

WALLPAPER_STYLES = {
    "stretch": ("2", "0"),
    "fill": ("10", "0"),
    "fit": ("6", "0"),
    "center": ("0", "0"),
    "tile": ("0", "1"),
}


def set_wallpaper_mode(path, mode="stretch"):
    mode = mode.lower()
    style, tile = WALLPAPER_STYLES.get(mode, WALLPAPER_STYLES["stretch"])
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Control Panel\\Desktop", 0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(key, "WallpaperStyle", 0, winreg.REG_SZ, style)
    winreg.SetValueEx(key, "TileWallpaper", 0, winreg.REG_SZ, tile)
    winreg.CloseKey(key)
    SPI_SETDESKWALLPAPER = 20
    SPIF_UPDATEINIFILE = 1
    SPIF_SENDCHANGE = 2
    ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER, 0, path, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
    )


@bot.message_handler(commands=['wallpaper'])
def wallpaper_cmd(message):
    if not is_authorized(message):
        return
    if not _last_photo["file_id"]:
        bot.reply_to(message, "Kirim fotonya dulu ke chat ini, baru ketik /wallpaper.")
        return

    parts = message.text.split()
    mode = parts[1].lower() if len(parts) > 1 else "stretch"
    if mode not in WALLPAPER_STYLES:
        daftar = ", ".join(WALLPAPER_STYLES.keys())
        bot.reply_to(message, f"Mode '{mode}' nggak dikenal. Pilihan: {daftar}")
        return

    try:
        file_info = bot.get_file(_last_photo["file_id"])
        data = bot.download_file(file_info.file_path)
        with open(WALLPAPER_PATH, "wb") as f:
            f.write(data)
        set_wallpaper_mode(WALLPAPER_PATH, mode)
        bot.reply_to(message, f"Wallpaper diganti pakai foto terakhir yang kamu kirim (mode {mode}).")
    except Exception as e:
        bot.reply_to(message, f"Gagal ganti wallpaper: {e}")


# ====== /live (mirip live view: screenshot auto update tiap 0.5 detik) ======
_live_state = {"active": False, "chat_id": None, "message_id": None}


def live_loop(interval=0.5, max_seconds=120):
    from telebot.types import InputMediaPhoto
    start = time.time()
    while _live_state["active"] and time.time() - start < max_seconds:
        try:
            img = ImageGrab.grab(all_screens=True).convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=60)
            buf.seek(0)
            buf.name = "live.jpg"
            if _live_state["message_id"] is None:
                msg = bot.send_photo(_live_state["chat_id"], buf, caption="Live view (update tiap 0.5 detik)")
                _live_state["message_id"] = msg.message_id
            else:
                bot.edit_message_media(
                    chat_id=_live_state["chat_id"],
                    message_id=_live_state["message_id"],
                    media=InputMediaPhoto(buf, caption="Live view (update tiap 0.5 detik)"),
                )
        except Exception as e:
            print("live_loop error:", e)
        time.sleep(interval)
    _live_state["active"] = False
    _live_state["message_id"] = None


@bot.message_handler(commands=['live'])
def live_cmd(message):
    if not is_authorized(message):
        return
    if _live_state["active"]:
        bot.reply_to(message, "Live view udah jalan. Ketik /stoplive buat matiin.")
        return
    parts = message.text.split()
    durasi = 120
    if len(parts) > 1 and parts[1].isdigit():
        durasi = max(10, min(int(parts[1]), 300))
    _live_state["active"] = True
    _live_state["chat_id"] = message.chat.id
    _live_state["message_id"] = None
    bot.reply_to(message, f"Live view nyala {durasi} detik, update tiap 0.5 detik.\nMatiin manual kapan aja: /stoplive")
    threading.Thread(target=live_loop, args=(0.5, durasi), daemon=True).start()


@bot.message_handler(commands=['stoplive'])
def stoplive_cmd(message):
    if not is_authorized(message):
        return
    _live_state["active"] = False
    bot.reply_to(message, "Live view dimatiin.")


# ====== Notifikasi login/kunci PC otomatis ======
_login_state = {"locked": None}


def is_screen_locked():
    for p in psutil.process_iter(['name']):
        try:
            if (p.info['name'] or '').lower() == 'logonui.exe':
                return True
        except psutil.Error:
            pass
    return False


def login_monitor_loop():
    while True:
        try:
            locked = is_screen_locked()
            if _login_state["locked"] is not None and locked != _login_state["locked"]:
                if locked:
                    bot.send_message(MY_CHAT_ID, "PC dikunci (lock screen aktif).")
                else:
                    bot.send_message(MY_CHAT_ID, "PC dibuka kuncinya (ada yang login/unlock).")
            _login_state["locked"] = locked
        except Exception as e:
            print("login_monitor_loop error:", e)
        time.sleep(5)


# ====== /riwayatlogin ======
@bot.message_handler(commands=['riwayatlogin'])
def riwayat_login_cmd(message):
    if not is_authorized(message):
        return
    try:
        ps = (
            "Get-WinEvent -LogName Security "
            "-FilterXPath \"*[System[(EventID=4624 or EventID=4800 or EventID=4801)]]\" "
            "-MaxEvents 15 | Select-Object TimeCreated, Id | Format-Table -AutoSize"
        )
        hasil = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=20,
            creationflags=CREATE_NO_WINDOW
        )
        out = (hasil.stdout or "").strip()
        if not out:
            bot.reply_to(message,
                "Nggak ada data. Kemungkinan Audit Logon belum diaktifkan di PC ini.\n"
                "Aktifin lewat CMD Administrator:\n"
                "auditpol /set /subcategory:\"Logon\" /success:enable /failure:enable")
            return
        keterangan = "\n\n4624=login, 4800=lock, 4801=unlock"
        teks = out + keterangan
        for i in range(0, len(teks), 3500):
            bot.reply_to(message, teks[i:i + 3500])
    except Exception as e:
        bot.reply_to(message, f"Gagal ambil riwayat login: {e}")


# ====== /record ======
def record_screen(duration, fps=10):
    import cv2
    import numpy as np

    path = os.path.join(os.environ.get("TEMP", "."), "rec_layar.mp4")
    first = ImageGrab.grab(all_screens=True)
    w, h = first.size
    scale = min(1.0, 1280 / w)
    size = (int(w * scale) // 2 * 2, int(h * scale) // 2 * 2)

    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    start = time.time()
    written = 0
    while time.time() - start < duration:
        frame = np.array(ImageGrab.grab(all_screens=True).convert("RGB"))
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        if (frame.shape[1], frame.shape[0]) != size:
            frame = cv2.resize(frame, size)
        expected = int((time.time() - start) * fps) + 1
        while written < expected:
            out.write(frame)
            written += 1
        time.sleep(max(0, 1 / fps - 0.02))
    out.release()
    return path


@bot.message_handler(commands=['record'])
def record_cmd(message):
    if not is_authorized(message):
        return
    parts = message.text.split()
    try:
        detik = int(parts[1]) if len(parts) > 1 else 10
    except ValueError:
        detik = 10
    detik = max(3, min(detik, 60))

    bot.reply_to(message, f"Merekam layar {detik} detik...")
    path = None
    try:
        ensure("opencv-python", "cv2")
        ensure("numpy", "numpy")
        path = record_screen(detik)
        ukuran = os.path.getsize(path) / 1e6
        if ukuran > 49:
            bot.reply_to(message, f"Hasil {ukuran:.0f} MB, kebesaran buat Telegram (maks 50 MB). Coba durasi lebih pendek.")
            return
        bot.reply_to(message, "Selesai, mengirim video...")
        with open(path, "rb") as f:
            bot.send_video(message.chat.id, f, supports_streaming=True, timeout=180)
    except Exception as e:
        bot.reply_to(message, f"Gagal rekam: {e}")
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


# ====== /buka (buka situs di browser PC) ======
import webbrowser

SITUS = {
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
}


@bot.message_handler(commands=['buka'])
def buka_url(message):
    if not is_authorized(message):
        return
    try:
        target = message.text.split(' ', 1)[1].strip()
    except IndexError:
        bot.reply_to(message, "Format: /buka youtube atau /buka namasitus.com")
        return
    url = SITUS.get(target.lower(), target)
    if not url.startswith("http"):
        url = "https://" + url
    webbrowser.open(url)
    bot.reply_to(message, f"Membuka {url} di PC...")


# ====== /sleep ======
@bot.message_handler(commands=['sleep'])
def sleep_cmd(message):
    if not is_authorized(message):
        return
    bot.reply_to(message, "PC masuk mode sleep...")
    time.sleep(1)
    ctypes.windll.powrprof.SetSuspendState(0, 0, 0)


# ====== /help ======
HELP_TEXT = (
    "MENU BOT PC\n"
    "(tap perintah biru buat langsung kirim)\n"
    "\n"
    "INFO PC\n"
    "/taskmanager - buka Task Manager + kirim CPU/GPU/RAM\n"
    "/status - ringkasan cepat: CPU, RAM, baterai, uptime, IP, GPU\n"
    "/screenshot - screenshot layar, dikirim ke sini\n"
    "/record 10 - rekam layar sekian detik (3-60), dikirim sbg video\n"
    "\n"
    "APLIKASI\n"
    "/listapps - daftar app yang bisa dibuka\n"
    "/openapp nama - buka app. Contoh: /openapp steam\n"
    "/close nama - tutup proses. Contoh: /close chrome\n"
    "/buka situs - buka situs di browser PC. Contoh: /buka youtube\n"
    "\n"
    "AUDIO & LAYAR\n"
    "/volume 0-100 - atur volume PC\n"
    "/mute - matikan suara\n"
    "/unmute - nyalakan suara lagi\n"
    "/lock - kunci layar PC\n"
    "\n"
    "FILE\n"
    "/kirimfile path - kirim file dari PC ke sini\n"
    "/download - kirim file apa aja ke chat ini, tersimpan di PC\n"
    "\n"
    "KONTROL LANJUTAN\n"
    "/cmd perintah - jalankan perintah CMD, hasilnya dikirim ke sini\n"
    "/ketik teks - ketik teks di PC (klik target dulu, jeda 2 detik)\n"
    "\n"
    "AKUN WINDOWS (butuh bot jalan sebagai Administrator)\n"
    "/newuser nama password - bikin akun Windows baru\n"
    "/deluser nama - hapus akun Windows\n"
    "/listuser - lihat semua akun di PC\n"
    "\n"
    "POWER\n"
    "/shutdown - matikan PC 15 detik lagi\n"
    "/restart - restart PC 15 detik lagi\n"
    "/sleep - PC masuk mode sleep\n"
    "/batal - batalkan shutdown/restart yang lagi jalan\n"
    "\n"
    "OTOMATIS\n"
    "/autostart - bot jalan sendiri tiap PC nyala\n"
    "/alert - nyalain peringatan kalau CPU/suhu GPU tinggi\n"
    "/alert off - matiin peringatan\n"
    "\n"
    "KEAMANAN\n"
    "Otomatis: bot ngirim pesan sendiri kalau PC baru nyala,\n"
    "layar dikunci, atau dibuka kuncinya\n"
    "/riwayatlogin - lihat 15 kejadian login/lock/unlock terakhir\n"
    "\n"
    "LAINNYA\n"
    "/live - live view layar PC, update tiap 0.5 detik (default 120 detik)\n"
    "/live 60 - live view selama 60 detik (10-300)\n"
    "/stoplive - matiin live view\n"
    "/webcam - foto dari webcam PC, dikirim ke sini\n"
    "/speedtest - tes kecepatan internet PC (~30 detik)\n"
    "/startup - lihat app yang jalan otomatis pas Windows nyala\n"
    "/wallpaper mode - kirim foto dulu ke chat ini, lalu ketik ini\n"
    "  mode: stretch, fill, fit, center, tile (default: stretch)\n"
    "  contoh: /wallpaper fill\n"
    "\n"
    "LAINNYA\n"
    "/help - tampilkan menu ini\n"
    "\n"
    "Catatan: perintah yang butuh nilai (/openapp, /close, /volume, /cmd,\n"
    "/ketik, /kirimfile, /wallpaper) ditulis manual, bukan cuma di-tap."
)


@bot.message_handler(commands=['help', 'start', 'menu'])
def help_cmd(message):
    if not is_authorized(message):
        return
    bot.reply_to(message, HELP_TEXT)


def setup_menu():
    """Daftarin menu perintah (tombol 'Menu' di sebelah kolom ketik)."""
    try:
        from telebot.types import BotCommand
        bot.set_my_commands([
            BotCommand("help", "Lihat semua menu"),
            BotCommand("status", "Ringkasan CPU/RAM/baterai/IP"),
            BotCommand("taskmanager", "Buka Task Manager + info CPU/GPU/RAM"),
            BotCommand("screenshot", "Screenshot layar PC"),
            BotCommand("record", "Rekam layar: /record 10"),
            BotCommand("listapps", "Daftar app di PC"),
            BotCommand("openapp", "Buka app: /openapp nama"),
            BotCommand("close", "Tutup app: /close nama"),
            BotCommand("buka", "Buka situs di PC: /buka youtube"),
            BotCommand("volume", "Atur volume: /volume 50"),
            BotCommand("mute", "Matikan suara"),
            BotCommand("unmute", "Nyalakan suara"),
            BotCommand("lock", "Kunci layar PC"),
            BotCommand("kirimfile", "Kirim file PC: /kirimfile path"),
            BotCommand("download", "Cara kirim file ke PC"),
            BotCommand("cmd", "Jalankan CMD: /cmd dir"),
            BotCommand("ketik", "Ketik teks di PC: /ketik halo"),
            BotCommand("newuser", "Bikin user Windows: /newuser nama pass"),
            BotCommand("deluser", "Hapus user Windows: /deluser nama"),
            BotCommand("listuser", "Lihat semua akun Windows"),
            BotCommand("shutdown", "Matikan PC (15 detik)"),
            BotCommand("restart", "Restart PC (15 detik)"),
            BotCommand("sleep", "Tidurkan PC (sleep)"),
            BotCommand("batal", "Batalkan shutdown/restart"),
            BotCommand("autostart", "Jalan otomatis tiap PC nyala"),
            BotCommand("alert", "Nyalain peringatan CPU/GPU tinggi"),
            BotCommand("live", "Live view layar PC: /live 60"),
            BotCommand("stoplive", "Matiin live view"),
            BotCommand("webcam", "Foto dari webcam PC"),
            BotCommand("speedtest", "Tes kecepatan internet PC"),
            BotCommand("startup", "App yang jalan otomatis pas Windows nyala"),
            BotCommand("wallpaper", "Wallpaper dari foto terakhir: /wallpaper fill"),
            BotCommand("riwayatlogin", "Lihat riwayat login/lock/unlock PC"),
        ])
    except Exception as e:
        print("Gagal set menu:", e)


if __name__ == "__main__":
    setup_menu()
    threading.Thread(target=monitor_loop, daemon=True).start()
    threading.Thread(target=login_monitor_loop, daemon=True).start()
    try:
        if time.time() - psutil.boot_time() < 180:
            bot.send_message(MY_CHAT_ID, "PC baru nyala, bot aktif.")
    except Exception as e:
        print("Gagal kirim notif startup:", e)
    print("Bot jalan...")
    bot.infinity_polling()

#!/usr/bin/env python3
"""bina.py: pembuka Kit Bina Sistem. Hak cipta Sifubad.AI.

Yang fail ini buat:
  - Semak waktu sebenar dan kunci sesi di GitHub setiap kali dijalankan.
  - Dalam tempoh dibuka: buka arahan agent.
  - Selepas tempoh tamat, atau apabila kod dimatikan: berhenti.
Yang fail ini tidak buat: tidak menghantar data, tidak membaca fail peribadi, tidak memadam fail pengguna.

  mula KOD        buka agent dan papar arahan kerja
  status KOD      semak sama ada kit masih dibuka, dan baki masa
"""
import datetime
import email.utils
import hashlib
import hmac
import json
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = "https://github.com/sifujamal/kit-bina-sistem"
RUMAH = os.path.dirname(os.path.abspath(__file__))
PELAYAN_WAKTU = ("https://pypi.org/simple/pip/", "https://registry.npmjs.org/", "https://github.com/robots.txt")
BULAN = "Januari Februari Mac April Mei Jun Julai Ogos September Oktober November Disember".split()
TUTUP = "TAMAT. Akses Kit Bina Sistem sudah ditutup. Hubungi Sifubad.AI untuk akses seterusnya."


class Berhenti(Exception):
    """Kit tidak dibuka. Mesej dipapar kepada pengguna tanpa jejak kod."""

    def __init__(self, kod, mesej):
        super().__init__(mesej)
        self.kod = kod


def tulis_waktu(w):
    w = w.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
    bila = "pagi" if w.hour < 12 else "tengah hari" if w.hour < 14 else "petang" if w.hour < 19 else "malam"
    return f"{(w.hour - 1) % 12 + 1}:{w.minute:02d} {bila}, {w.day} {BULAN[w.month - 1]} {w.year}"


def tulis_baki(saat):
    hari, baki = divmod(int(saat // 60), 1440)
    jam, minit = divmod(baki, 60)
    if hari:
        return " ".join([f"{hari} hari"] + [f"{jam} jam"] * (jam > 0))
    return " ".join([f"{jam} jam"] * (jam > 0) + [f"{minit} minit"] * (minit > 0 or not jam))


def waktu_kini():
    """Waktu daripada pelayan awam. Jam komputer dipakai hanya jika semua pelayan tidak menjawab."""
    for alamat in PELAYAN_WAKTU:
        try:
            with urllib.request.urlopen(urllib.request.Request(alamat, method="HEAD"), timeout=8) as r:
                return email.utils.parsedate_to_datetime(r.headers["Date"]).timestamp()
        except Exception:
            continue
    return time.time()


def ambil_sesi():
    """Kunci sesi wujud di GitHub semasa tempoh dibuka sahaja. Ia diambil semula setiap kali dan tidak disimpan."""
    bekas = tempfile.mkdtemp(prefix="sesi-")
    try:
        for cuba in range(3):
            ke = os.path.join(bekas, str(cuba))
            try:
                r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--single-branch", "--branch", "sesi", REPO, ke],
                                   capture_output=True, text=True, timeout=60, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
            except subprocess.TimeoutExpired:
                continue
            if r.returncode == 0:
                with open(os.path.join(ke, "sesi.json"), encoding="utf-8") as f:
                    return json.load(f)
            ralat = r.stderr.lower()
            if any(x in ralat for x in ("remote branch", "not found", "could not read username", "authentication failed", "terminal prompts disabled")):
                raise Berhenti(3, TUTUP)
            time.sleep(2)
    finally:
        shutil.rmtree(bekas, ignore_errors=True)
    raise Berhenti(5, "TIADA SAMBUNGAN. Ruang kerja ini tidak dapat mencapai github.com. Hidupkan akses rangkaian untuk pelaksanaan kod dalam tetapan Claude, kemudian buka chat baharu.")


def buka(kunci, bungkus):
    """Sahkan tanda dahulu, kemudian nyahsulit (aliran SHAKE-256, tanda HMAC-SHA256)."""
    garam, tanda, isi = bungkus[:16], bungkus[16:48], bungkus[48:]
    if not hmac.compare_digest(tanda, hmac.new(kunci, b"tanda" + garam + isi, hashlib.sha256).digest()):
        raise ValueError("tanda tidak sah")
    aliran = hashlib.shake_256(b"isi" + kunci + garam).digest(len(isi))
    return (int.from_bytes(isi, "little") ^ int.from_bytes(aliran, "little")).to_bytes(len(isi), "little")


def kunci_balut(kod, slot, sesi):
    """Kunci daripada kod peserta. Waktu mula dan tamat sebahagian daripadanya: jika diubah, kit tidak boleh dibuka."""
    garam = f"{slot['garam']}|{sesi['mula']}|{sesi['tamat']}".encode()
    return hashlib.pbkdf2_hmac("sha256", kod.encode(), garam, 200_000)


def buka_sesi(kod):
    """Pulang (kunci, waktu tutup, baki saat). Berhenti jika di luar tempoh, kod salah atau kod dimatikan."""
    sesi = ambil_sesi()
    mula, tamat = (datetime.datetime.fromisoformat(sesi[x]) for x in ("mula", "tamat"))
    kini = waktu_kini()
    if kini >= tamat.timestamp():
        raise Berhenti(3, f"TAMAT. Tempoh penggunaan berakhir pada {tulis_waktu(tamat)}. Hubungi Sifubad.AI untuk akses seterusnya.")
    if kini < mula.timestamp():
        raise Berhenti(6, f"BELUM DIBUKA. Kit dibuka pada {tulis_waktu(mula)}.")
    kod = "".join(kod.upper().split())
    nombor = kod.split("-")[0]
    salah = Berhenti(4, "KOD SALAH. Salin semula kod daripada fasilitator.")
    if nombor not in sesi["kod"]:
        raise salah
    slot = sesi["kod"][nombor]
    if slot is None:
        raise Berhenti(7, f"KOD DIMATIKAN. Kod {nombor} sudah ditutup. Minta kod baharu daripada fasilitator.")
    try:
        kunci = buka(kunci_balut(kod, slot, sesi), bytes.fromhex(slot["kunci"]))
    except ValueError:
        raise salah from None
    return kunci, tamat, tamat.timestamp() - kini


def utama():
    if len(sys.argv) < 3 or sys.argv[1] not in ("mula", "status"):
        raise Berhenti(2, __doc__)
    kunci, tamat, baki = buka_sesi("".join(sys.argv[2:]))
    print(f"DIBUKA | baki {tulis_baki(baki)} | tutup {tulis_waktu(tamat)}" + (" | Muat turun hasil kerja sekarang." if baki < 3600 else ""), flush=True)
    if sys.argv[1] == "mula":
        with open(os.path.join(RUMAH, "kit", "arahan.kunci"), "rb") as f:
            isi = f.read()
        try:
            print("\n" + lzma.decompress(buka(kunci, isi)).decode("utf-8"))
        except ValueError:
            raise Berhenti(8, "KIT LAMA. Kit ini sudah dikemas kini. Buka chat baharu untuk versi terkini.") from None


if __name__ == "__main__":
    try:
        utama()
    except Berhenti as e:
        print(e)
        sys.exit(e.kod)

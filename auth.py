import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta

import streamlit as st
from mysql.connector import Error, IntegrityError

from database import buat_koneksi

ITERASI = 600_000            # PBKDF2-HMAC-SHA256
BATAS_GAGAL = 5              # percobaan login gagal sebelum akun dikunci sementara
DURASI_KUNCI_MENIT = 5
MIN_PANJANG_PASSWORD = 8
POLA_USERNAME = re.compile(r"^[a-z0-9._-]{3,50}$")
# Pesan sama untuk password salah, username tidak ada, dan akun terkunci,
# agar penyerang tidak bisa mengetahui username mana yang terdaftar.
PESAN_SALAH = (
    f"Username atau password salah. Setelah {BATAS_GAGAL} kali gagal, "
    f"akun dikunci sementara selama {DURASI_KUNCI_MENIT} menit."
)

_hash_palsu_cache = None


def hash_password(password, iterasi=None):
    iterasi = iterasi or ITERASI
    garam = os.urandom(16)
    hasil = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), garam, iterasi)
    return f"pbkdf2_sha256${iterasi}${garam.hex()}${hasil.hex()}"


def verifikasi_password(password, tersimpan):
    try:
        algo, iterasi, garam_hex, hash_hex = tersimpan.split("$")
        if algo != "pbkdf2_sha256":
            return False
        hasil = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(garam_hex), int(iterasi))
        return hmac.compare_digest(hasil.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def _hash_palsu():
    """Hash tiruan agar waktu respons sama untuk username yang tidak ada (mencegah penebakan username)."""
    global _hash_palsu_cache
    if _hash_palsu_cache is None:
        _hash_palsu_cache = hash_password("tidak-dipakai")
    return _hash_palsu_cache


def normalisasi_username(username):
    return (username or "").strip().lower()


def buat_pengguna(username, nama, password, role="siswa"):
    """Buat akun. Mengembalikan (berhasil, pesan)."""
    username = normalisasi_username(username)
    nama = (nama or "").strip()
    if role not in ("dosen", "siswa"):
        return False, "Peran tidak valid."
    if not POLA_USERNAME.match(username):
        return False, "Username 3-50 karakter: huruf kecil, angka, titik, garis bawah, atau strip."
    if not nama:
        return False, "Nama tidak boleh kosong."
    if len(password or "") < MIN_PANJANG_PASSWORD:
        return False, f"Password minimal {MIN_PANJANG_PASSWORD} karakter."

    conn = buat_koneksi()
    if conn is None:
        return False, "Koneksi database gagal."
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM pengguna WHERE username = %s", (username,))
        if cursor.fetchone():
            return False, "Username sudah terdaftar."
        cursor.execute(
            "INSERT INTO pengguna (username, nama, role, password_hash) VALUES (%s, %s, %s, %s)",
            (username, nama, role, hash_password(password)),
        )
        conn.commit()
        return True, "Akun berhasil dibuat."
    except IntegrityError:
        return False, "Username sudah terdaftar."
    except Error as e:
        return False, f"Gagal membuat akun: {e}"
    finally:
        conn.close()


def kode_pendaftaran_siswa():
    """Kode kelas opsional dari secrets.toml: [auth] kode_pendaftaran = "..." (kosong = tanpa kode)."""
    try:
        return str(st.secrets["auth"]["kode_pendaftaran"]).strip()
    except Exception:
        return ""


def daftar_siswa(username, nama, password, ulangi_password, kode_input=""):
    """Pendaftaran mandiri. Peran SELALU siswa; akun dosen hanya dibuat lewat siapkan_login.py."""
    if password != ulangi_password:
        return False, "Konfirmasi password tidak sama."
    kode_benar = kode_pendaftaran_siswa()
    if kode_benar and not hmac.compare_digest(kode_benar.encode("utf-8"), (kode_input or "").strip().encode("utf-8")):
        return False, "Kode pendaftaran salah."
    return buat_pengguna(username, nama, password, role="siswa")


def masuk(username, password):
    """Login. Mengembalikan (data_pengguna, pesan); data_pengguna None jika gagal."""
    username = normalisasi_username(username)
    if not username or not password:
        return None, "Isi username dan password."

    conn = buat_koneksi()
    if conn is None:
        return None, "Koneksi database gagal. Coba lagi."
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, username, nama, role, password_hash, percobaan_gagal, terkunci_sampai "
            "FROM pengguna WHERE username = %s",
            (username,),
        )
        baris = cursor.fetchone()
        sekarang = datetime.now()

        if baris is None:
            verifikasi_password(password, _hash_palsu())
            return None, PESAN_SALAH

        if baris["terkunci_sampai"] and baris["terkunci_sampai"] > sekarang:
            verifikasi_password(password, _hash_palsu())  # waktu respons tetap sama
            return None, PESAN_SALAH

        if verifikasi_password(password, baris["password_hash"]):
            cursor.execute(
                "UPDATE pengguna SET percobaan_gagal = 0, terkunci_sampai = NULL WHERE id = %s", (baris["id"],)
            )
            conn.commit()
            return {"id": baris["id"], "username": baris["username"], "nama": baris["nama"], "role": baris["role"]}, "OK"

        gagal = (baris["percobaan_gagal"] or 0) + 1
        if gagal >= BATAS_GAGAL:
            cursor.execute(
                "UPDATE pengguna SET percobaan_gagal = 0, terkunci_sampai = %s WHERE id = %s",
                (sekarang + timedelta(minutes=DURASI_KUNCI_MENIT), baris["id"]),
            )
        else:
            cursor.execute("UPDATE pengguna SET percobaan_gagal = %s WHERE id = %s", (gagal, baris["id"]))
        conn.commit()
        return None, PESAN_SALAH
    except Error as e:
        return None, f"Kesalahan database: {e}"
    finally:
        conn.close()
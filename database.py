import mysql.connector
from mysql.connector import Error, IntegrityError
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta, timezone

# "Hari ini" dan waktu percobaan siswa selalu memakai WIB (UTC+7), tidak bergantung zona waktu server
WIB = timezone(timedelta(hours=7))

def sekarang_wib():
    return datetime.now(WIB).replace(tzinfo=None)

def buat_koneksi():
    try:
        cfg = st.secrets["mysql"]
        return mysql.connector.connect(
            host=cfg["host"],
            database=cfg["database"],
            user=cfg["user"],
            password=cfg["password"]
        )
    except KeyError as e:
        st.error(f"Konfigurasi MySQL tidak lengkap di secrets.toml, kunci hilang: {e}")
        return None
    except Error as e:
        st.error(f"Error koneksi MySQL: {e}")
        return None

def muat_bank():
    """{nama_rubrik: {...}}; dict kosong = bank memang kosong; None = database bermasalah."""
    conn = buat_koneksi()
    if not conn:
        return None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT nama_rubrik, teks_rubrik, catatan_tambahan_ai FROM bank_rubrik ORDER BY created_at DESC")
        hasil = {}
        for row in cursor.fetchall():
            if row['nama_rubrik'] in hasil:
                continue  # nama ganda (tabel lama tanpa UNIQUE): pakai yang terbaru
            hasil[row['nama_rubrik']] = {
                'teks_rubrik': row['teks_rubrik'],
                'catatan_tambahan_ai': row['catatan_tambahan_ai'] or ""
            }
        return hasil
    except Error as e:
        st.error(f"Gagal memuat bank rubrik: {e}")
        return None
    finally:
        conn.close()


def simpan_ke_bank(nama_rubrik, teks_rubrik, catatan_tambahan_ai=""):
    conn = buat_koneksi()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        query = "INSERT INTO bank_rubrik (nama_rubrik, teks_rubrik, catatan_tambahan_ai) VALUES (%s, %s, %s)"
        cursor.execute(query, (nama_rubrik, teks_rubrik, catatan_tambahan_ai))
        conn.commit()
        return True
    except IntegrityError as e:
        if e.errno == 1062:  # nama_rubrik sudah ada (UNIQUE)
            st.error("Nama rubrik sudah dipakai. Gunakan nama lain.")
        else:
            st.error(f"Gagal menyimpan rubrik: {e}")
        return False
    except Error as e:
        st.error(f"Gagal menyimpan rubrik: {e}")
        return False
    finally:
        conn.close()


def hapus_dari_bank(nama_rubrik):
    conn = buat_koneksi()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM bank_rubrik WHERE nama_rubrik = %s", (nama_rubrik,))
        conn.commit()
        return True
    except Error as e:
        st.error(f"Gagal menghapus rubrik: {e}")
        return False
    finally:
        conn.close()


# ==========================================
# AKSES SISWA (percobaan mandiri)
# ==========================================
def muat_status_akses_siswa():
    """{nama_rubrik: True/False} - rubrik mana yang dibuka dosen untuk percobaan siswa."""
    conn = buat_koneksi()
    if not conn:
        return {}
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT nama_rubrik, tersedia_untuk_siswa FROM bank_rubrik")
        return {r["nama_rubrik"]: bool(r["tersedia_untuk_siswa"]) for r in cursor.fetchall()}
    except Error as e:
        st.error(f"Gagal membaca pengaturan akses siswa: {e}. Jalankan siapkan_login.py terlebih dahulu.")
        return {}
    finally:
        conn.close()


def atur_akses_siswa(nama_rubrik, boleh):
    conn = buat_koneksi()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE bank_rubrik SET tersedia_untuk_siswa = %s WHERE nama_rubrik = %s",
            (1 if boleh else 0, nama_rubrik),
        )
        conn.commit()
        return True
    except Error as e:
        st.error(f"Gagal mengubah akses siswa: {e}")
        return False
    finally:
        conn.close()


def muat_rubrik_untuk_siswa():
    """Hanya rubrik yang dibuka dosen. Dipakai halaman siswa."""
    conn = buat_koneksi()
    if not conn:
        return {}
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT nama_rubrik, teks_rubrik, catatan_tambahan_ai FROM bank_rubrik "
            "WHERE tersedia_untuk_siswa = 1 ORDER BY created_at DESC"
        )
        hasil = {}
        for r in cursor.fetchall():
            if r["nama_rubrik"] in hasil:
                continue  # nama ganda: pakai yang terbaru
            hasil[r["nama_rubrik"]] = {
                "teks_rubrik": r["teks_rubrik"],
                "catatan_tambahan_ai": r["catatan_tambahan_ai"] or "",
            }
        return hasil
    except Error as e:
        st.error(f"Gagal memuat rubrik: {e}")
        return {}
    finally:
        conn.close()


def hitung_percobaan_hari_ini(pengguna_id):
    """Jumlah percobaan siswa hari ini, atau None jika database bermasalah."""
    conn = buat_koneksi()
    if not conn:
        return None
    try:
        awal_hari = datetime.combine(sekarang_wib().date(), datetime.min.time())
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM percobaan_siswa WHERE pengguna_id = %s AND created_at >= %s",
            (pengguna_id, awal_hari),
        )
        return int(cursor.fetchone()[0])
    except Error:
        return None
    finally:
        conn.close()


def catat_percobaan(pengguna_id, nama_rubrik, nilai):
    """nilai None = percobaan gagal yang tetap mengurangi jatah."""
    conn = buat_koneksi()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO percobaan_siswa (pengguna_id, nama_rubrik, nilai, created_at) VALUES (%s, %s, %s, %s)",
            (pengguna_id, nama_rubrik, nilai, sekarang_wib()),
        )
        conn.commit()
        return True
    except Error:
        return False
    finally:
        conn.close()


def riwayat_percobaan(pengguna_id, batas=10):
    conn = buat_koneksi()
    if not conn:
        return []
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT nama_rubrik, nilai, created_at FROM percobaan_siswa WHERE pengguna_id = %s "
            "ORDER BY created_at DESC LIMIT %s",
            (pengguna_id, batas),
        )
        return cursor.fetchall()
    except Error:
        return []
    finally:
        conn.close()
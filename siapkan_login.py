"""
Jalankan SEKALI dari folder proyek (yang berisi folder .streamlit):
    python siapkan_login.py

Skrip ini aman dijalankan ulang. Fungsinya:
  1. membuat tabel `pengguna`, `percobaan_siswa`, dan `bank_rubrik` bila belum ada,
  2. menambah kolom `tersedia_untuk_siswa` di `bank_rubrik` bila belum ada
     (rubrik yang sudah ada TIDAK dibuka untuk siswa sampai dosen mengizinkannya),
     menambah UNIQUE pada `bank_rubrik.nama_rubrik` bila belum ada, dan membuat
     `percobaan_siswa.nilai` boleh NULL (percobaan gagal tetap dihitung),
  3. membuat akun dosen (akun dosen tidak bisa dibuat lewat halaman pendaftaran).
"""
import getpass
import sys

from database import buat_koneksi
from auth import buat_pengguna, MIN_PANJANG_PASSWORD

TABEL = [
    """
    CREATE TABLE IF NOT EXISTS pengguna (
        id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(50) NOT NULL UNIQUE,
        nama VARCHAR(100) NOT NULL,
        role VARCHAR(10) NOT NULL DEFAULT 'siswa',
        password_hash VARCHAR(255) NOT NULL,
        percobaan_gagal INT NOT NULL DEFAULT 0,
        terkunci_sampai DATETIME NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS percobaan_siswa (
        id INT AUTO_INCREMENT PRIMARY KEY,
        pengguna_id INT NOT NULL,
        nama_rubrik VARCHAR(150) NOT NULL,
        nilai DECIMAL(5,2) NULL,
        created_at DATETIME NOT NULL,
        INDEX idx_pengguna_waktu (pengguna_id, created_at),
        FOREIGN KEY (pengguna_id) REFERENCES pengguna(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS bank_rubrik (
        id INT AUTO_INCREMENT PRIMARY KEY,
        nama_rubrik VARCHAR(150) NOT NULL,
        teks_rubrik TEXT NOT NULL,
        catatan_tambahan_ai TEXT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        tersedia_untuk_siswa TINYINT(1) NOT NULL DEFAULT 0,
        UNIQUE KEY uq_nama_rubrik (nama_rubrik)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]


def siapkan_tabel():
    conn = buat_koneksi()
    if conn is None:
        sys.exit("Gagal terhubung ke database. Periksa [mysql] di .streamlit/secrets.toml.")
    cursor = conn.cursor()
    for ddl in TABEL:
        cursor.execute(ddl)

    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bank_rubrik' AND COLUMN_NAME = 'tersedia_untuk_siswa'"
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute("ALTER TABLE bank_rubrik ADD COLUMN tersedia_untuk_siswa TINYINT(1) NOT NULL DEFAULT 0")
        print("Kolom bank_rubrik.tersedia_untuk_siswa ditambahkan (semua rubrik lama: tertutup untuk siswa).")

    # Tabel bank_rubrik lama mungkin belum punya UNIQUE pada nama_rubrik
    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bank_rubrik' AND COLUMN_NAME = 'nama_rubrik' "
        "AND NON_UNIQUE = 0 AND SEQ_IN_INDEX = 1"
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute("SELECT nama_rubrik FROM bank_rubrik GROUP BY nama_rubrik HAVING COUNT(*) > 1")
        ganda = [r[0] for r in cursor.fetchall()]
        if ganda:
            print("PERINGATAN: nama rubrik ganda ditemukan, UNIQUE belum bisa ditambahkan. "
                  f"Ganti nama/hapus salah satunya lalu jalankan ulang skrip ini: {', '.join(ganda)}")
        else:
            cursor.execute("ALTER TABLE bank_rubrik ADD UNIQUE KEY uq_nama_rubrik (nama_rubrik)")
            print("UNIQUE pada bank_rubrik.nama_rubrik ditambahkan.")

    # Percobaan siswa yang gagal dicatat dengan nilai NULL
    cursor.execute(
        "SELECT IS_NULLABLE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'percobaan_siswa' AND COLUMN_NAME = 'nilai'"
    )
    baris = cursor.fetchone()
    if baris and baris[0] == "NO":
        cursor.execute("ALTER TABLE percobaan_siswa MODIFY COLUMN nilai DECIMAL(5,2) NULL")
        print("Kolom percobaan_siswa.nilai sekarang boleh NULL.")
    conn.commit()
    cursor.close()
    conn.close()
    print("Tabel login siap.")


def buat_akun_dosen():
    print("\nBuat akun dosen")
    username = input("Username: ").strip()
    nama = input("Nama lengkap: ").strip()
    password = getpass.getpass(f"Password (minimal {MIN_PANJANG_PASSWORD} karakter): ")
    ulang = getpass.getpass("Ulangi password: ")
    if password != ulang:
        print("Password tidak sama, akun tidak dibuat.")
        return
    berhasil, pesan = buat_pengguna(username, nama, password, role="dosen")
    print(pesan)


if __name__ == "__main__":
    siapkan_tabel()
    while input("\nBuat akun dosen sekarang? (y/n): ").strip().lower() == "y":
        buat_akun_dosen()
    print("\nSelesai. Jalankan aplikasi dengan: streamlit run app.py")
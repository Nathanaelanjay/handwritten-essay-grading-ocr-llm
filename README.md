# Sistem Penilaian dan Evaluasi Ujian Esai Tulisan Tangan Berbasis OCR dan LLM dengan Human-in-the-Loop

Aplikasi web untuk membantu dosen menilai ujian esai tulisan tangan. Lembar jawaban PDF dibaca dengan
OCR lokal (Qwen2.5-VL melalui Ollama), lalu dinilai berdasarkan rubrik dosen dengan Google Gemini.
Dosen tetap memegang kendali: menyetujui rubrik, memeriksa dan mengedit teks hasil OCR, serta merevisi nilai.

> Skripsi S1 Teknik Informatika, Universitas Kristen Maranatha
> Nathanael (2372021), pembimbing: Oscar Karnalim

## Fitur
**Dosen**
- Menyusun rubrik dan memeriksa kelayakannya dengan Gemini
- Bank rubrik (simpan, pilih, hapus, buka untuk siswa)
- Unggah banyak PDF atau ZIP, OCR tulisan tangan secara lokal
- Memeriksa dan mengedit teks hasil OCR sebelum dinilai
- Penilaian otomatis berbasis rubrik, revisi nilai, ekspor rekap ke Excel

**Siswa**
- Latihan mandiri pada rubrik yang dibuka dosen
- Unggah PDF atau ketik jawaban, jatah 3 percobaan per hari
- Perkiraan nilai, ringkasan penilaian, dan riwayat percobaan

**Keamanan**
- Password PBKDF2-SHA256 dengan salt per akun, kunci akun setelah 5 kali gagal login
- Hak akses berbasis peran (dosen/siswa)
- Perlindungan prompt injection pada jawaban mahasiswa

## Teknologi
| Komponen | Teknologi |
|---|---|
| Antarmuka dan logika | Python, Streamlit |
| Basis data | MySQL (mysql-connector-python) |
| OCR lokal | Ollama + Qwen2.5-VL 3B |
| Penilaian | Google Gemini API |
| Pemrosesan PDF dan gambar | PyMuPDF, Pillow, NumPy |
| Rekap nilai | pandas, openpyxl |

## Struktur berkas
| Berkas | Fungsi |
|---|---|
| `app.py` | Halaman login/daftar dan pengarah sesuai peran |
| `app_dosen.py` | Halaman dosen (4 langkah: rubrik, OCR, penilaian, rekap) |
| `siswa.py` | Halaman latihan mandiri siswa |
| `auth.py` | Autentikasi dan pendaftaran |
| `database.py` | Akses MySQL |
| `ai_engine.py` | OCR (Ollama) dan penilaian (Gemini) |
| `utils.py` | Ekspor Excel dan reset sesi |
| `siapkan_login.py` | Menyiapkan tabel dan membuat akun dosen |

## Cara menjalankan
1. Pasang Python 3.10+, MySQL, dan [Ollama](https://ollama.com).
2. Unduh model OCR:
   ```bash
   ollama pull qwen2.5vl:3b
   ```
3. Pasang dependensi:
   ```bash
   pip install streamlit mysql-connector-python google-generativeai pymupdf pillow numpy pandas openpyxl requests
   ```
4. Buat `.streamlit/secrets.toml`:
   ```toml
   GEMINI_API_KEY_1 = "isi_api_key_anda"

   [mysql]
   host = "localhost"
   database = "nama_database"
   user = "root"
   password = "password_mysql"

   [auth]
   kode_pendaftaran = ""   # opsional
   ```
5. Siapkan tabel dan akun dosen:
   ```bash
   python siapkan_login.py
   ```
6. Jalankan aplikasi:
   ```bash
   streamlit run app.py
   ```

## Lisensi
Dibuat untuk keperluan akademik.

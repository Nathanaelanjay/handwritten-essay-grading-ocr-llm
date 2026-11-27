import streamlit as st
import os
import html
import shutil
import tempfile
import zipfile
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

# --- IMPORT DARI MODUL LOKAL YANG SUDAH DIPECAH ---
from database import muat_bank, simpan_ke_bank, hapus_dari_bank, muat_status_akses_siswa, atur_akses_siswa
from ai_engine import proses_ocr_satu_pdf, proses_penilaian_satu_item, validasi_rubrik, nama_tanpa_ekstensi
from utils import buat_file_excel, reset_sesi_penilaian

# ==========================================
# KONFIGURASI HALAMAN STREAMLIT
# ==========================================
_pengguna = st.session_state.get("user")
if not _pengguna or _pengguna.get("role") != "dosen":
    st.error("Akses ditolak. Masuk sebagai dosen lewat app.py (streamlit run app.py).")
    st.stop()

try:
    st.set_page_config(
        page_title="Sistem Penilaian & Evaluasi Ujian",
        layout="wide",
        initial_sidebar_state="collapsed"
    )
except Exception:
    pass  # sudah diatur oleh app.py

# ==========================================
# CUSTOM CSS & THEMING
# ==========================================
st.markdown("""
<style>
    /* Styling Global & Header */
    .main-header {
        background: linear-gradient(135deg, #1A2F4C 0%, #2A4B7C 100%);
        padding: 24px;
        border-radius: 12px;
        color: #FFFFFF;
        margin-bottom: 24px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
    }
    .main-header h1 {
        color: #FFFFFF !important;
        margin: 0;
        font-size: 28px;
        font-weight: 700;
    }
    .main-header p {
        color: #94A3B8;
        margin: 4px 0 0 0;
        font-size: 14px;
    }

    /* Primary Buttons Styling */
    div.stButton > button[kind="primary"] {
        background-color: #1A2F4C !important;
        color: #FFFFFF !important;
        border-color: #2A4B7C !important;
        font-weight: bold !important;
        border-radius: 8px !important;
        padding: 8px 16px !important;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #25436C !important; 
        color: #60A5FA !important;              
        border-color: #3B82F6 !important;       
    }
    
    /* Card Container */
    [data-testid="stForm"], .css-1r6slb0, .stBorderContainer {
        border-radius: 10px !important;
        border: 1px solid #334155 !important;
    }
</style>
""", unsafe_allow_html=True)

# Header Utama
st.markdown("""
<div class="main-header">
    <h1>Sistem Penilaian & Evaluasi Ujian</h1>
    <p>Platform Asisten Dosen Berbasis Qwen 2.5vl & Evaluasi Otomatis Gemini</p>
</div>
""", unsafe_allow_html=True)

# ==========================================
# INISIALISASI SESSION STATE
# ==========================================
if "current_step" not in st.session_state:
    st.session_state.current_step = 1
if "rubrik_approved" not in st.session_state:
    st.session_state.rubrik_approved = False
if "rubrik_final" not in st.session_state:
    st.session_state.rubrik_final = ""
if "metode_rubrik" not in st.session_state:
    st.session_state.metode_rubrik = "baru"
if "status_cek" not in st.session_state:
    st.session_state.status_cek = None
if "hasil_ocr_list" not in st.session_state:
    st.session_state.hasil_ocr_list = []
if "data_rekap_nilai" not in st.session_state:
    st.session_state.data_rekap_nilai = []
if "hasil_evaluasi_list" not in st.session_state:
    st.session_state.hasil_evaluasi_list = []
if "catatan_tambahan_ai" not in st.session_state:
    st.session_state.catatan_tambahan_ai = ""
if "terakhir_dipilih_bank" not in st.session_state:
    st.session_state.terakhir_dipilih_bank = None
if "ocr_batch" not in st.session_state:
    st.session_state.ocr_batch = 0

def bersihkan_hasil_penilaian():
    """Nilai & evaluasi lama dibuat dengan rubrik lama, jadi dibuang. Hasil OCR dipertahankan (tidak bergantung rubrik)."""
    st.session_state.data_rekap_nilai = []
    st.session_state.hasil_evaluasi_list = []

def batalkan_persetujuan_rubrik():
    """Dipanggil saat dosen mengubah isi rubrik: persetujuan lama tidak berlaku lagi."""
    st.session_state.rubrik_approved = False
    st.session_state.status_cek = None
    bersihkan_hasil_penilaian()

def mulai_ulang_dari_awal():
    """Dipanggil saat dosen kembali ke Step 1 setelah penilaian selesai:
    semua rubrik, hasil OCR, nilai, dan isian sebelumnya dibuang agar pengujian baru mulai dari nol."""
    reset_sesi_penilaian()
    st.session_state.rubrik_final = ""
    st.session_state.metode_rubrik = "baru"
    st.session_state.ocr_batch += 1
    for kunci in ("tanda_rubrik", "temp_rubrik", "pesan_ai", "konfirmasi_hapus",
                  "expander_terbuka", "notif_hapus", "notif_info", "notif_revisi", "konfirmasi_mulai_ulang"):
        st.session_state.pop(kunci, None)
    st.session_state.current_step = 1

def ratakan_pdf(folder):
    """Pindahkan semua PDF dari subfolder ke folder utama dan seragamkan ekstensi menjadi .pdf."""
    kandidat = []
    for akar, nama_dirs, daftar_file in os.walk(folder):
        nama_dirs[:] = [d for d in nama_dirs if d != "__MACOSX"]
        for nama_f in daftar_file:
            if nama_f.lower().endswith(".pdf") and not nama_f.startswith(("._", "~")):
                kandidat.append((akar, nama_f))

    for akar, nama_f in kandidat:
        asal = os.path.join(akar, nama_f)
        dasar = nama_f[:-4]
        tujuan = os.path.join(folder, dasar + ".pdf")

        if os.path.normcase(asal) == os.path.normcase(tujuan):
            if asal != tujuan:
                os.replace(asal, tujuan)
            continue

        nomor = 2
        while os.path.exists(tujuan):
            tujuan = os.path.join(folder, f"{dasar}_{nomor}.pdf")
            nomor += 1
        os.replace(asal, tujuan)

# ==========================================
# STEPPER NAVIGATION BAR (UI HEADER - 4 TAHAP)
# ==========================================
col_step1, col_step2, col_step3, col_step4 = st.columns(4)

with col_step1:
    btn_style1 = "primary" if st.session_state.current_step == 1 else "secondary"
    if st.button("1. Penyusunan Rubrik", use_container_width=True, type=btn_style1):
        if st.session_state.get("data_rekap_nilai") and st.session_state.current_step != 1:
            st.session_state.konfirmasi_mulai_ulang = True   # penilaian sudah selesai: minta konfirmasi dulu
        else:
            st.session_state.current_step = 1
        st.rerun()

with col_step2:
    btn_style2 = "primary" if st.session_state.current_step == 2 else "secondary"
    if st.button("2. Upload & Test OCR", use_container_width=True, type=btn_style2):
        if st.session_state.rubrik_approved:
            st.session_state.current_step = 2
            st.rerun()
        else:
            st.toast("Selesaikan dan validasi rubrik di Step 1 terlebih dahulu!")

with col_step3:
    btn_style3 = "primary" if st.session_state.current_step == 3 else "secondary"
    has_ocr = bool(st.session_state.get("hasil_ocr_list"))
    if st.button("3. Proses Penilaian", use_container_width=True, type=btn_style3):
        if not st.session_state.rubrik_approved:
            st.toast("Rubrik berubah atau belum disetujui. Selesaikan Step 1 terlebih dahulu!")
        elif has_ocr:
            st.session_state.current_step = 3
            st.rerun()
        else:
            st.toast("Jalankan Test OCR di Step 2 terlebih dahulu!")

with col_step4:
    btn_style4 = "primary" if st.session_state.current_step == 4 else "secondary"
    has_data = bool(st.session_state.get("data_rekap_nilai"))
    if st.button("4. Hasil & Rekap Nilai", use_container_width=True, type=btn_style4):
        if has_data:
            st.session_state.current_step = 4
            st.rerun()
        else:
            st.toast("Jalankan proses penilaian di Step 3 terlebih dahulu!")

if st.session_state.get("konfirmasi_mulai_ulang"):
    with st.container(border=True):
        st.warning("Penilaian sudah selesai. Kembali ke Penyusunan Rubrik akan menghapus rubrik, hasil OCR, "
                   "dan rekap nilai saat ini, lalu memulai pengujian baru dari awal. "
                   "Pastikan file Excel rekap nilai sudah diunduh.")
        kolom_ya_ulang, kolom_batal_ulang = st.columns(2)
        with kolom_ya_ulang:
            if st.button("Ya, mulai dari awal", type="primary", use_container_width=True):
                mulai_ulang_dari_awal()
                st.rerun()
        with kolom_batal_ulang:
            if st.button("Batal", key="batal_mulai_ulang", use_container_width=True):
                st.session_state.pop("konfirmasi_mulai_ulang", None)
                st.rerun()

st.write("---")

# ==========================================
# STEP 1: PENYUSUNAN & VALIDASI RUBRIK
# ==========================================
if st.session_state.current_step == 1:
    st.subheader("Step 1: Penyusunan & Validasi Rubrik Penilaian")
    
    with st.container(border=True):
        st.markdown("**Pilih Metode Penyusunan Rubrik:**")
        col_btn_metode1, col_btn_metode2 = st.columns(2)

        with col_btn_metode1:
            is_active_baru = (st.session_state.metode_rubrik == "baru")
            btn_type_baru = "primary" if is_active_baru else "secondary"
            if st.button("Buat Rubrik Baru", use_container_width=True, type=btn_type_baru):
                st.session_state.metode_rubrik = "baru"
                reset_sesi_penilaian()
                st.rerun()

        with col_btn_metode2:
            is_active_bank = (st.session_state.metode_rubrik == "bank")
            btn_type_bank = "primary" if is_active_bank else "secondary"
            if st.button("Ambil dari Bank Rubrik", use_container_width=True, type=btn_type_bank):
                st.session_state.metode_rubrik = "bank"
                reset_sesi_penilaian()
                st.rerun()

    # Form Isi Rubrik
    with st.container(border=True):
        if st.session_state.metode_rubrik == "baru":
            jumlah_soal = st.number_input("Berapa jumlah soal dalam ujian ini?", min_value=1, max_value=20, value=4, on_change=batalkan_persetujuan_rubrik)
            st.markdown("##### Detail Rubrik Tiap Soal")
            kolom_soal = st.columns(2) 

            rubrik_kumpulan = []
            batas_kolom_1 = (jumlah_soal + 1) // 2 

            for i in range(jumlah_soal):
                indeks_kolom = 0 if i < batas_kolom_1 else 1
                with kolom_soal[indeks_kolom]:
                    teks_soal = st.text_area(f"Soal {i+1}", height=100, placeholder="Tuliskan kriteria penilaian...", on_change=batalkan_persetujuan_rubrik)
                    rubrik_kumpulan.append(f"Soal {i+1}:\n{teks_soal}")

            teks_rubrik_gabungan = "\n\n".join(rubrik_kumpulan)

        else:
            daftar_bank = muat_bank()
            if daftar_bank is None:
                st.error("Bank rubrik tidak dapat dimuat karena database bermasalah. Coba lagi nanti.")
            elif not daftar_bank:
                st.error("Bank rubrik masih kosong. Silakan buat rubrik baru terlebih dahulu lalu simpan.")
            else:
                col_pilih, col_hapus = st.columns([5, 1], vertical_alignment="bottom")
                with col_pilih:
                    judul_pilihan = st.selectbox("Pilih Rubrik yang Tersedia:", list(daftar_bank.keys()), on_change=batalkan_persetujuan_rubrik)
                with col_hapus:
                    if st.button("Hapus Rubrik", use_container_width=True, type="secondary"):
                        st.session_state.konfirmasi_hapus = judul_pilihan

                # Konfirmasi dua langkah: rubrik baru dihapus setelah dosen menekan "Ya, hapus"
                if st.session_state.get("konfirmasi_hapus") == judul_pilihan:
                    with st.container(border=True):
                        st.warning(f"Yakin ingin menghapus rubrik \"{judul_pilihan}\"? Tindakan ini tidak dapat dibatalkan.")
                        kolom_ya, kolom_batal = st.columns(2)
                        with kolom_ya:
                            if st.button("Ya, hapus", type="primary", use_container_width=True):
                                if hapus_dari_bank(judul_pilihan):
                                    st.session_state.pop("konfirmasi_hapus", None)
                                    st.session_state.notif_hapus = f"Rubrik {judul_pilihan} berhasil dihapus dari database MySQL!"
                                    st.rerun()
                        with kolom_batal:
                            if st.button("Batal", use_container_width=True):
                                st.session_state.pop("konfirmasi_hapus", None)
                                st.rerun()
                elif "konfirmasi_hapus" in st.session_state:
                    del st.session_state.konfirmasi_hapus  # rubrik yang dipilih berganti: konfirmasi lama dibatalkan

                if "notif_hapus" in st.session_state:
                    st.success(st.session_state.notif_hapus)
                    del st.session_state.notif_hapus

                akses_db = muat_status_akses_siswa().get(judul_pilihan, False)
                akses_baru = st.checkbox(
                    "Izinkan siswa mencoba rubrik ini",
                    value=akses_db,
                    key=f"akses_siswa_{judul_pilihan}"
                )
                if akses_baru != akses_db and atur_akses_siswa(judul_pilihan, akses_baru):
                    st.toast("Rubrik dibuka untuk percobaan siswa." if akses_baru else "Rubrik ditutup untuk siswa.")

                teks_rubrik_gabungan = st.text_area(
                    "Isi Rubrik (Bisa diedit jika perlu):", 
                    daftar_bank[judul_pilihan]["teks_rubrik"], 
                    height=300,
                    on_change=batalkan_persetujuan_rubrik
                )

                if st.session_state.get("terakhir_dipilih_bank") != judul_pilihan:
                    st.session_state.catatan_tambahan_ai = daftar_bank[judul_pilihan]["catatan_tambahan_ai"]
                    st.session_state.terakhir_dipilih_bank = judul_pilihan

    with st.container(border=True):
        st.markdown("##### Catatan tambahan untuk penilaian(Opsional)")
        st.session_state.catatan_tambahan_ai = st.text_area(
            "Catatan ini akan disertakan saat validasi rubrik dan saat menilai jawaban mahasiswa.",
            value=st.session_state.catatan_tambahan_ai,
            height=100,
            on_change=batalkan_persetujuan_rubrik,
            placeholder="Contoh: prioritaskan isi jawaban, abaikan typo kecil hasil OCR, boleh beda contoh/sumber asal sesuai kriteria..."
        )

    if "notif_info" in st.session_state:
        st.success(st.session_state.notif_info)
        del st.session_state.notif_info

    if st.session_state.metode_rubrik == "bank":
        if daftar_bank:
            if st.button("Pilih Rubrik", type="primary", use_container_width=True):
                if not teks_rubrik_gabungan.strip():
                    st.warning("Isi rubrik tidak boleh kosong!")
                else:
                    tanda_rubrik = (teks_rubrik_gabungan, st.session_state.catatan_tambahan_ai.strip())
                    if st.session_state.get("tanda_rubrik") != tanda_rubrik:
                        bersihkan_hasil_penilaian()  # rubrik/catatan berbeda dari yang dipakai sebelumnya
                        st.session_state.tanda_rubrik = tanda_rubrik
                    st.session_state.rubrik_final = teks_rubrik_gabungan
                    st.session_state.rubrik_approved = True
                    st.session_state.status_cek = "diterima"
                    st.session_state.current_step = 2
                    st.rerun()
    else:
        if st.button("Cek Kelayakan Rubrik", type="primary", use_container_width=True):
            if any(not item.split(":\n", 1)[1].strip() for item in rubrik_kumpulan):
                st.warning("Silakan lengkapi isi rubrik penilaian untuk seluruh soal terlebih dahulu!")
            else:
                st.session_state.data_rekap_nilai = []
                st.session_state.hasil_evaluasi_list = []
                st.session_state.hasil_ocr_list = []
                
                with st.spinner("Sistem sedang menganalisis rubrik Anda..."):
                    teks_rubrik_untuk_cek = teks_rubrik_gabungan
                    if st.session_state.catatan_tambahan_ai.strip():
                        teks_rubrik_untuk_cek += f"\n\nCATATAN TAMBAHAN UNTUK PENILAIAN:\n{st.session_state.catatan_tambahan_ai.strip()}"
                    hasil_cek = validasi_rubrik(teks_rubrik_untuk_cek)
                    
                    if not hasil_cek or hasil_cek.startswith("ERROR_KUOTA:"):
                        pesan_error = hasil_cek.replace("ERROR_KUOTA:", "").strip() if hasil_cek else "Semua API Key telah habis!"
                        st.error(f"{pesan_error}")
                        st.session_state.status_cek = None
                        st.session_state.rubrik_approved = False
                        
                    elif hasil_cek.startswith("TERIMA:"):
                        st.session_state.status_cek = "diterima"
                        st.session_state.rubrik_final = teks_rubrik_gabungan
                        st.session_state.rubrik_approved = True

                    else:
                        st.session_state.status_cek = "ditolak"
                        st.session_state.pesan_ai = hasil_cek.replace("TOLAK:", "").strip()
                        st.session_state.temp_rubrik = teks_rubrik_gabungan
                        st.session_state.rubrik_approved = False

        if st.session_state.status_cek == "diterima":
            st.success("Rubrik Disetujui & Siap Digunakan!")
        elif st.session_state.status_cek == "dipaksa":
            st.success("Menggunakan Rubrik Sesuai Pilihan Anda.")
        elif st.session_state.status_cek == "ditolak":
            st.error("Rubrik Perlu Diperbaiki!")
            raw_pesan = st.session_state.pesan_ai if st.session_state.pesan_ai else "Beberapa kriteria soal masih kurang rinci."
            raw_pesan = html.escape(raw_pesan)
            st.markdown(f"""
                <div style="background-color: #2D1517; border-left: 5px solid #EF4444; padding: 15px; border-radius: 8px; margin: 10px 0 20px 0;">
                    <h5 style="color: #F87171; margin: 0 0 8px 0; font-weight: bold;">Catatan Perbaikan dari Sistem:</h5>
                    <p style="color: #FCA5A5; margin: 0; font-size: 14px; line-height: 1.5;">{raw_pesan}</p>
                </div>
            """, unsafe_allow_html=True)
            
            col_btn1, col_btn2 = st.columns(2)
            with col_btn1:
                if st.button("Ya, Saya Ingin Perbaiki Rubrik"):
                    st.session_state.status_cek = None
                    st.session_state.rubrik_approved = False
                    st.session_state.notif_info = "Silakan perbaiki rubrik di atas dan lakukan pengecekan ulang."
                    st.rerun()
                    
            with col_btn2:
                if st.button("Tidak, Saya Ingin Pakai Rubrik Ini Saja"):
                    st.session_state.status_cek = "dipaksa"
                    st.session_state.rubrik_final = st.session_state.temp_rubrik
                    st.session_state.rubrik_approved = True
                    st.rerun()

        if st.session_state.get("rubrik_approved", False):
            st.divider()
            col_nama, col_btn = st.columns([3, 1], vertical_alignment="bottom")
            
            with col_nama:
                nama_rubrik_baru = st.text_input("Simpan Rubrik Ini ke Bank Rubrik:", placeholder="misal: UTS Biologi 2026")
            
            with col_btn:
                tombol_simpan = st.button("Simpan Rubrik", use_container_width=True)

            if tombol_simpan:
                if nama_rubrik_baru.strip() == "":
                    st.warning("Nama rubrik tidak boleh kosong!")
                else:
                    nama_bersih = nama_rubrik_baru.strip()
                    # Pesan gagal (nama dobel, koneksi, dll.) sudah ditampilkan oleh simpan_ke_bank
                    if simpan_ke_bank(nama_bersih, st.session_state.rubrik_final, st.session_state.catatan_tambahan_ai):
                        st.success(f"Rubrik {nama_bersih} berhasil disimpan ke Database!")

            st.write("")
            if st.button("Lanjut ke Upload & Test OCR", type="primary", use_container_width=True):
                st.session_state.current_step = 2
                st.rerun()

# ==========================================
# STEP 2: UPLOAD FILE JAWABAN & TEST OCR
# ==========================================
elif st.session_state.current_step == 2:
    st.subheader("Step 2: Upload File Jawaban & Test OCR")
    
    if not st.session_state.rubrik_approved:
        st.warning("Rubrik belum disetujui. Silakan selesaikan Step 1 terlebih dahulu.")
        if st.button("Kembali ke Step 1"):
            st.session_state.current_step = 1
            st.rerun()
    else:
        with st.container(border=True):
            st.markdown("##### Upload File Ujian Mahasiswa")
            files_uploaded = st.file_uploader(
                "Upload file PDF langsung atau file ZIP berisi lembar jawaban mahasiswa", 
                type=["pdf", "zip"],
                accept_multiple_files=True,
                help="Anda dapat mengunggah banyak file PDF sekaligus (drag-and-drop) atau 1 file ZIP."
            )
            
            if files_uploaded and st.button("Jalankan Test OCR", type="primary", use_container_width=True):
                with st.spinner("Sedang mengekstrak file dan memproses OCR tulisan tangan dengan Qwen 2.5vl..."):
                    folder_ekstrak = tempfile.mkdtemp(prefix="ujian_dosen_")  # unik per proses
                    try:
                        for nomor_unggahan, item_file in enumerate(files_uploaded):
                            nama_item = item_file.name
                            # Tiap unggahan punya subfolder sendiri agar file bernama sama tidak saling menimpa;
                            # ratakan_pdf() lalu memindahkannya ke folder utama dengan akhiran _2, _3, ...
                            folder_unggahan = os.path.join(folder_ekstrak, f"unggahan_{nomor_unggahan}")
                            os.makedirs(folder_unggahan, exist_ok=True)
                            path_target = os.path.join(folder_unggahan, nama_item)
                        
                            if nama_item.lower().endswith(".zip"):
                                with open(path_target, "wb") as f:
                                    f.write(item_file.getbuffer())
                                try:
                                    with zipfile.ZipFile(path_target, 'r') as zip_ref:
                                        zip_ref.extractall(folder_unggahan)
                                except zipfile.BadZipFile:
                                    st.error(f"File ZIP {nama_item} rusak atau bukan ZIP yang valid, dilewati.")
                                os.remove(path_target)
                            elif nama_item.lower().endswith(".pdf"):
                                with open(path_target, "wb") as f:
                                    f.write(item_file.getbuffer())
                        
                        ratakan_pdf(folder_ekstrak)
                        daftar_pdf = [f for f in os.listdir(folder_ekstrak) if f.endswith(".pdf") and not f.startswith("._") and not f.startswith("~")]
                        daftar_pdf.sort()
                    
                        total_file = len(daftar_pdf)
                    
                        if total_file == 0:
                            st.warning("Tidak ditemukan file PDF valid di dalam unggahan.")
                        else:
                            progress_bar = st.progress(0)
                            status_text = st.empty()
                        
                            hasil_ocr_temp = []
                            selesai_count = 0
                        
                            with ThreadPoolExecutor(max_workers=1) as executor:
                                futures = [
                                    executor.submit(proses_ocr_satu_pdf, nama_file, folder_ekstrak)
                                    for nama_file in daftar_pdf
                                ]
                            
                                for future in as_completed(futures):
                                    selesai_count += 1
                                    res = future.result()
                                    hasil_ocr_temp.append(res)
                                
                                    status_text.text(f"Memproses OCR Qwen 2.5vl... ({selesai_count}/{total_file} dokumen selesai)")
                                    progress_bar.progress(selesai_count / total_file)
                        
                            hasil_ocr_temp.sort(key=lambda x: x["nama_file"])
                        
                            progress_bar.empty()
                            status_text.empty()
                        
                            st.session_state.hasil_ocr_list = hasil_ocr_temp
                            st.session_state.ocr_batch += 1  # kotak edit OCR memakai key baru, isi lama tidak terbawa
                            st.session_state.data_rekap_nilai = []
                            st.session_state.hasil_evaluasi_list = []
                        
                            st.success("Proses Test OCR selesai! Hasil OCR ditampilkan di bawah ini.")
                    finally:
                        shutil.rmtree(folder_ekstrak, ignore_errors=True)

        # Tampilkan Hasil OCR jika sudah ada
        if st.session_state.get("hasil_ocr_list"):
            st.write("")
            st.markdown("##### Hasil OCR Jawaban Mahasiswa")
            st.info("Anda dapat memeriksa dan mengedit teks hasil OCR jika terdapat kesalahan bacaan sebelum menilainya di Step 3.")
            
            for idx, item in enumerate(st.session_state.hasil_ocr_list):
                with st.expander(f"Hasil OCR: {item['nama_file']}", expanded=True):
                    teks_edit = st.text_area(
                        f"Transkripsi OCR ({item['nama_file']})",
                        value=item["teks_ocr"],
                        height=220,
                        key=f"ocr_step2_edit_{st.session_state.ocr_batch}_{idx}"
                    )
                    if teks_edit != item["teks_ocr"]:
                        bersihkan_hasil_penilaian()  # nilai lama dibuat dari teks sebelum diedit
                    st.session_state.hasil_ocr_list[idx]["teks_ocr"] = teks_edit
            
            st.write("")
            if st.button("Lanjut ke Penilaian", type="primary", use_container_width=True):
                st.session_state.current_step = 3
                st.rerun()

# ==========================================
# STEP 3: MELAKUKAN PENILAIAN DARI HASIL OCR
# ==========================================
elif st.session_state.current_step == 3:
    st.subheader("Step 3: Proses Penilaian Jawaban Mahasiswa")
    
    if not st.session_state.rubrik_approved:
        st.warning("Rubrik berubah atau belum disetujui. Silakan selesaikan Step 1 terlebih dahulu.")
        if st.button("Kembali ke Step 1"):
            st.session_state.current_step = 1
            st.rerun()
    elif not st.session_state.get("hasil_ocr_list"):
        st.warning("Belum ada data hasil OCR. Silakan lakukan Test OCR di Step 2 terlebih dahulu.")
        if st.button("Kembali ke Step 2"):
            st.session_state.current_step = 2
            st.rerun()
    else:
        with st.container(border=True):
            st.markdown(f"##### Penilaian Berdasarkan Rubrik & Teks OCR ({len(st.session_state.hasil_ocr_list)} Dokumen Siap Di Nilai)")
            
            if st.button("Mulai Penilaian", type="primary", use_container_width=True):
                with st.spinner("Sedang melakukan penilaian dengan Gemini..."):
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    data_rekap_temp = []
                    hasil_evaluasi_temp = []
                    total_file = len(st.session_state.hasil_ocr_list)
                    selesai_count = 0
                    
                    rubrik_untuk_penilaian = st.session_state.rubrik_final
                    if st.session_state.catatan_tambahan_ai.strip():
                        rubrik_untuk_penilaian += f"\n\nCATATAN TAMBAHAN UNTUK PENILAI AI:\n{st.session_state.catatan_tambahan_ai.strip()}"

                    with ThreadPoolExecutor(max_workers=3) as executor:
                        futures = [
                            executor.submit(proses_penilaian_satu_item, item, rubrik_untuk_penilaian)
                            for item in st.session_state.hasil_ocr_list
                        ]
                        
                        for future in as_completed(futures):
                            selesai_count += 1
                            res = future.result()
                            
                            hasil_evaluasi_temp.append({
                                "nama_file": res["nama_file"],
                                "teks_ocr": res["teks_ocr"],
                                "hasil_markdown": res["hasil_markdown"],
                                "error": res["error"]
                            })
                            data_rekap_temp.append({
                                "Nama Mahasiswa (File)": res["nama_mahasiswa"],
                                "Nilai Akhir": res["nilai_final"]
                            })
                            
                            status_text.text(f"Memproses evaluasi Gemini AI... ({selesai_count}/{total_file} dokumen selesai)")
                            progress_bar.progress(selesai_count / total_file)
                    
                    hasil_evaluasi_temp.sort(key=lambda x: x["nama_file"])
                    data_rekap_temp.sort(key=lambda x: x["Nama Mahasiswa (File)"])
                    
                    progress_bar.empty()
                    status_text.empty()
                    
                    st.session_state.data_rekap_nilai = data_rekap_temp
                    st.session_state.hasil_evaluasi_list = hasil_evaluasi_temp
                    jumlah_gagal = sum(1 for r in hasil_evaluasi_temp if r["error"])
                    if jumlah_gagal:
                        st.warning(f"{jumlah_gagal} dari {total_file} dokumen gagal dinilai. Lihat detail di Step 4 dan isi nilai manual jika perlu.")
                    else:
                        st.success("Seluruh dokumen berhasil dinilai secara otomatis oleh AI!")

        if st.session_state.get("data_rekap_nilai"):
            st.write("")
            if st.button("Lihat Hasil & Rekap Nilai", type="primary", use_container_width=True):
                st.session_state.current_step = 4
                st.rerun()

# ==========================================
# STEP 4: HASIL EVALUASI & REKAP NILAI
# ==========================================
elif st.session_state.current_step == 4:
    st.subheader("Step 4: Hasil Evaluasi & Rekapitulasi Nilai Ujian")
    
    if not st.session_state.get("data_rekap_nilai"):
        st.warning("Belum ada data penilaian. Silakan lakukan proses penilaian di Step 3 terlebih dahulu.")
        if st.button("Kembali ke Step 3"):
            st.session_state.current_step = 3
            st.rerun()
    else:
        df_rekap = pd.DataFrame(st.session_state.data_rekap_nilai)
        nilai_numeric = pd.to_numeric(df_rekap["Nilai Akhir"], errors='coerce').dropna()
        
        if not nilai_numeric.empty:
            with st.container(border=True):
                col_m1, col_m2, col_m3, col_m4 = st.columns(4)
                with col_m1:
                    st.metric("Total Mahasiswa", f"{len(df_rekap)} Orang")
                with col_m2:
                    st.metric("Rata-Rata Nilai", f"{nilai_numeric.mean():.1f}")
                with col_m3:
                    st.metric("Nilai Tertinggi", f"{nilai_numeric.max():g}")
                with col_m4:
                    st.metric("Nilai Terendah", f"{nilai_numeric.min():g}")

        if "notif_revisi" in st.session_state:
            st.toast(st.session_state.notif_revisi)
            del st.session_state.notif_revisi

        st.write("")

        st.markdown("##### Evaluasi Jawaban Mahasiswa")
        for idx, item in enumerate(st.session_state.hasil_evaluasi_list):
            nama_file = item['nama_file']
            nama_mhs = nama_tanpa_ekstensi(nama_file)
            
            idx_rekap = next((i for i, d in enumerate(st.session_state.data_rekap_nilai) if d['Nama Mahasiswa (File)'] == nama_mhs), None)
            
            nilai_saat_ini = None
            if idx_rekap is not None:
                nilai_saat_ini = st.session_state.data_rekap_nilai[idx_rekap]['Nilai Akhir']

            label_nilai = f"{nilai_saat_ini:g}/100" if nilai_saat_ini is not None else "GAGAL DINILAI"

            with st.expander(f"{nama_file}  |  Nilai AI: {label_nilai}", expanded=(st.session_state.get("expander_terbuka") == nama_mhs)):

                if item.get("error"):
                    st.error(f"Gagal dinilai otomatis: {item['error']}")

                st.write("")
                st.markdown("**Hasil Evaluasi Gemini AI:**")
                st.markdown(item["hasil_markdown"])

                st.divider()

                col_ov1, _ = st.columns([1, 3])
                with col_ov1:
                    revisi_str = st.text_input(
                        "Revisi Nilai Final:",
                        value="" if nilai_saat_ini is None else f"{nilai_saat_ini:g}",
                        key=f"override_{nama_mhs}_{idx}"
                    )

                    try:
                        nilai_baru = float(revisi_str.replace(",", "."))
                    except ValueError:
                        nilai_baru = None

                    if nilai_baru is not None and not (0 <= nilai_baru <= 100):
                        st.warning("Nilai harus antara 0 dan 100.")
                    elif nilai_baru is not None and idx_rekap is not None and nilai_baru != nilai_saat_ini:
                        st.session_state.data_rekap_nilai[idx_rekap]['Nilai Akhir'] = nilai_baru
                        st.session_state.notif_revisi = f"Nilai untuk {nama_mhs} diperbarui menjadi {nilai_baru:g}"
                        st.session_state.expander_terbuka = nama_mhs
                        st.rerun()
        
        st.write("")
        with st.container(border=True):
            st.markdown("##### Tabel Rekapitulasi Nilai Akhir")

            df_tampil = df_rekap.copy()
            df_tampil.insert(0, 'No', range(1, len(df_tampil) + 1))
            
            st.dataframe(
                df_tampil,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "No": st.column_config.TextColumn("No"),
                    "Nama Mahasiswa (File)": st.column_config.TextColumn("Nama Mahasiswa (File)"),
                    "Nilai Akhir": st.column_config.NumberColumn("Nilai Akhir", format="%g")
                }
            )
            
            excel_data = buat_file_excel(df_tampil)
            st.download_button(
                label="Download Rekap Nilai (.xlsx)",
                data=excel_data,
                file_name="Rekap_Nilai_Ujian.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                use_container_width=True
            )
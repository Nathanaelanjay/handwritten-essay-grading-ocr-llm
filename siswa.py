import os
import shutil
import tempfile
import threading

import fitz  # PyMuPDF, hanya untuk menghitung halaman
import pandas as pd
import streamlit as st

from ai_engine import proses_ocr_satu_pdf, proses_penilaian_satu_item, ekstrak_kesimpulan, adalah_label_halaman
from database import (
    muat_rubrik_untuk_siswa,
    hitung_percobaan_hari_ini,
    catat_percobaan,
    riwayat_percobaan,
)

BATAS_PERCOBAAN_PER_HARI = 3
MAKS_UKURAN_PDF_MB = 10
MAKS_HALAMAN_PDF = 5
MAKS_KARAKTER_JAWABAN = 8000

# Satu percobaan berjalan per akun (mencegah jatah ditembus lewat beberapa tab sekaligus)
_kunci_global = threading.Lock()
_kunci_per_pengguna = {}


def _kunci_pengguna(pengguna_id):
    with _kunci_global:
        return _kunci_per_pengguna.setdefault(pengguna_id, threading.Lock())


def ocr_tidak_terbaca(teks):
    """True jika hasil OCR hanya berisi label halaman dan penanda gagal (tidak ada isi jawaban)."""
    penanda = ("--- HALAMAN", "[OCR GAGAL", "[Error", "[Teks jawaban tidak terdeteksi", "[Halaman kosong]")
    return not any(
        b.strip() and not adalah_label_halaman(b) and not b.strip().startswith(penanda)
        for b in (teks or "").splitlines()
    )


def baca_pdf_jawaban(data_pdf):
    """Validasi PDF unggahan siswa lalu OCR. Mengembalikan (teks, error, ocr_dijalankan)."""
    if len(data_pdf) > MAKS_UKURAN_PDF_MB * 1024 * 1024:
        return "", f"Ukuran file melebihi {MAKS_UKURAN_PDF_MB} MB.", False
    if not data_pdf.startswith(b"%PDF"):
        return "", "File bukan PDF yang valid.", False

    folder = tempfile.mkdtemp(prefix="jawaban_siswa_")  # folder unik per permintaan
    try:
        path = os.path.join(folder, "jawaban.pdf")
        with open(path, "wb") as f:
            f.write(data_pdf)
        try:
            with fitz.open(path) as doc:
                jumlah_halaman = len(doc)
        except Exception:
            return "", "File PDF rusak atau tidak dapat dibuka.", False
        if jumlah_halaman == 0:
            return "", "PDF tidak memiliki halaman.", False
        if jumlah_halaman > MAKS_HALAMAN_PDF:
            return "", f"PDF terlalu panjang ({jumlah_halaman} halaman). Maksimal {MAKS_HALAMAN_PDF} halaman.", False
        teks = proses_ocr_satu_pdf("jawaban.pdf", folder)["teks_ocr"]
        if ocr_tidak_terbaca(teks):
            return "", "Sistem gagal membaca isi PDF Anda. Coba lagi nanti, atau pilih 'Ketik jawaban'.", True
        return teks, None, True
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def hitung_perkiraan_nilai(teks_jawaban, data_rubrik, username):
    rubrik = data_rubrik["teks_rubrik"]
    catatan = (data_rubrik.get("catatan_tambahan_ai") or "").strip()
    if catatan:
        rubrik += f"\n\nCATATAN TAMBAHAN UNTUK PENILAI AI:\n{catatan}"
    item = {"nama_file": f"{username}.pdf", "nama_mahasiswa": username, "teks_ocr": teks_jawaban}
    return proses_penilaian_satu_item(item, rubrik)


def _jalankan_percobaan(user, cara, berkas, teks_ketik, nama_rubrik, rubrik_tersedia):
    # Hitung ulang di dalam kunci: jatah bisa saja terpakai oleh tab lain sejak halaman dimuat
    terpakai = hitung_percobaan_hari_ini(user["id"])
    if terpakai is None:
        st.error("Tidak dapat memeriksa jatah percobaan karena database bermasalah. Coba lagi nanti.")
        return
    if terpakai >= BATAS_PERCOBAAN_PER_HARI:
        st.warning("Jatah percobaan hari ini sudah habis. Coba lagi besok.")
        return

    st.session_state.pop("hasil_siswa", None)
    if cara == "Unggah PDF":
        if berkas is None:
            st.error("Pilih file PDF jawaban terlebih dahulu.")
            return
        with st.spinner("Membaca jawaban Anda..."):
            teks_jawaban, galat, ocr_dijalankan = baca_pdf_jawaban(berkas.getvalue())
        if galat:
            st.error(galat)
            if ocr_dijalankan:
                catat_percobaan(user["id"], nama_rubrik, None)
                st.caption("Percobaan ini tetap mengurangi jatah karena file sudah diproses sistem.")
            return
    else:
        teks_jawaban = (teks_ketik or "").strip()
        if not teks_jawaban:
            st.error("Jawaban belum diisi.")
            return
        if len(teks_jawaban) > MAKS_KARAKTER_JAWABAN:
            st.error(f"Jawaban terlalu panjang. Maksimal {MAKS_KARAKTER_JAWABAN} karakter.")
            return

    with st.spinner("Menghitung perkiraan nilai..."):
        hasil = hitung_perkiraan_nilai(teks_jawaban, rubrik_tersedia[nama_rubrik], user["username"])

    if hasil.get("error") or hasil.get("nilai_final") is None:
        st.error(f"Perkiraan nilai belum bisa dihitung: {hasil.get('error') or 'penyebab tidak diketahui'}")
        if hasil.get("hasil_markdown"):
            # Gemini sudah memproses jawaban (kuota terpakai), jadi tetap dihitung
            catat_percobaan(user["id"], nama_rubrik, None)
            st.caption("Percobaan ini tetap mengurangi jatah karena jawaban sudah diproses sistem.")
        else:
            st.caption("Percobaan ini tidak mengurangi jatah Anda.")
        return

    if not catat_percobaan(user["id"], nama_rubrik, hasil["nilai_final"]):
        st.error("Percobaan tidak dapat dicatat karena database bermasalah, sehingga hasil tidak ditampilkan. Coba lagi nanti.")
        return
    st.session_state.hasil_siswa = {
        "rubrik": nama_rubrik,
        "nilai": hasil["nilai_final"],
        "ringkasan": ekstrak_kesimpulan(hasil["hasil_markdown"]),
        "teks": teks_jawaban,
    }
    st.rerun()


def tampilkan_halaman_siswa(user):
    st.markdown("## Coba Penilaian Mandiri")
    st.info(
        "Pilih rubrik yang dibuka dosen, kirim jawaban Anda, dan lihat perkiraan nilainya. "
        "Hasil ini hanya perkiraan dari AI untuk latihan, bukan nilai resmi."
    )

    rubrik_tersedia = muat_rubrik_untuk_siswa()
    if not rubrik_tersedia:
        st.warning("Belum ada rubrik yang dibuka dosen untuk percobaan.")
        return

    terpakai = hitung_percobaan_hari_ini(user["id"])
    if terpakai is None:
        st.error("Tidak dapat memeriksa jatah percobaan karena database bermasalah. Coba lagi nanti.")
        return
    sisa = max(BATAS_PERCOBAAN_PER_HARI - terpakai, 0)

    with st.container(border=True):
        nama_rubrik = st.selectbox("Pilih rubrik", list(rubrik_tersedia.keys()))
        cara = st.radio("Cara mengirim jawaban", ["Unggah PDF", "Ketik jawaban"], horizontal=True)

        berkas, teks_ketik = None, ""
        if cara == "Unggah PDF":
            label_unggah = f"PDF jawaban (maks {MAKS_UKURAN_PDF_MB} MB, {MAKS_HALAMAN_PDF} halaman)"
            try:
                # Streamlit versi baru: batas per widget, tulisan di kotak unggah ikut menjadi 10MB
                berkas = st.file_uploader(label_unggah, type=["pdf"], max_upload_size=MAKS_UKURAN_PDF_MB)
            except TypeError:
                # Streamlit versi lama belum mengenal max_upload_size: ganti tulisan 200MB lewat CSS
                st.markdown(
                    f"""<style>
                    [data-testid="stFileUploaderDropzoneInstructions"] small {{ font-size: 0 !important; }}
                    [data-testid="stFileUploaderDropzoneInstructions"] small::after {{
                        content: "{MAKS_UKURAN_PDF_MB}MB per file • PDF"; font-size: 0.875rem;
                    }}
                    </style>""",
                    unsafe_allow_html=True,
                )
                berkas = st.file_uploader(label_unggah, type=["pdf"])
        else:
            teks_ketik = st.text_area(
                "Jawaban Anda (sertakan nomor soal)", height=250, max_chars=MAKS_KARAKTER_JAWABAN
            )

        st.caption(f"Sisa percobaan hari ini: {sisa} dari {BATAS_PERCOBAAN_PER_HARI}")
        mulai = st.button("Hitung Perkiraan Nilai", type="primary", use_container_width=True, disabled=(sisa <= 0))

    if sisa <= 0:
        st.warning("Jatah percobaan hari ini sudah habis. Coba lagi besok.")
        mulai = False  # jaga di sisi server, bukan hanya tombol nonaktif

    if mulai:
        kunci = _kunci_pengguna(user["id"])
        if not kunci.acquire(blocking=False):
            st.error("Percobaan lain dari akun Anda sedang diproses. Tunggu sampai selesai.")
            return
        try:
            _jalankan_percobaan(user, cara, berkas, teks_ketik, nama_rubrik, rubrik_tersedia)
        finally:
            kunci.release()
        return

    hasil_tersimpan = st.session_state.get("hasil_siswa")
    if hasil_tersimpan:
        with st.container(border=True):
            st.markdown(f"### Perkiraan nilai: {hasil_tersimpan['nilai']:g} / 100")
            st.caption(f"Rubrik: {hasil_tersimpan['rubrik']}. Ini perkiraan AI, nilai resmi ditentukan dosen.")
            if "[OCR GAGAL" in hasil_tersimpan["teks"]:
                st.warning("Sebagian halaman gagal dibaca sistem, sehingga perkiraan nilai bisa lebih rendah dari seharusnya.")
            with st.expander("Ringkasan penilaian"):
                st.markdown(hasil_tersimpan.get("ringkasan") or "Ringkasan tidak tersedia untuk percobaan ini.")
            with st.expander("Teks jawaban yang terbaca oleh sistem"):
                st.text(hasil_tersimpan["teks"])

    riwayat = riwayat_percobaan(user["id"])
    if riwayat:
        st.markdown("#### Riwayat percobaan")
        st.dataframe(
            pd.DataFrame(
                {
                    "Waktu": [r["created_at"].strftime("%d-%m-%Y %H:%M") for r in riwayat],
                    "Rubrik": [r["nama_rubrik"] for r in riwayat],
                    "Perkiraan Nilai": [
                        f"{float(r['nilai']):g}" if r["nilai"] is not None else "Gagal" for r in riwayat
                    ],
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
import runpy
from pathlib import Path

import streamlit as st

from auth import masuk, daftar_siswa, kode_pendaftaran_siswa
from siswa import tampilkan_halaman_siswa

st.set_page_config(
    page_title="Sistem Penilaian & Evaluasi Ujian",
    layout="wide",
    initial_sidebar_state="collapsed"
)

if "user" not in st.session_state:
    st.session_state.user = None


def halaman_login():
    _, tengah, _ = st.columns([1, 2, 1])
    with tengah:
        st.markdown("## Sistem Penilaian & Evaluasi Ujian")
        tab_masuk, tab_daftar = st.tabs(["Masuk", "Daftar Siswa"])

        with tab_masuk:
            with st.form("form_masuk"):
                username = st.text_input("Username (NRP untuk mahasiswa)")
                password = st.text_input("Password", type="password")
                kirim = st.form_submit_button("Masuk", type="primary", use_container_width=True)
            if kirim:
                pengguna, pesan = masuk(username, password)
                if pengguna:
                    st.session_state.user = pengguna
                    st.rerun()
                else:
                    st.error(pesan)

        with tab_daftar:
            with st.form("form_daftar"):
                nrp = st.text_input("NRP (dipakai sebagai username)")
                nama = st.text_input("Nama lengkap")
                password_baru = st.text_input("Password (minimal 8 karakter)", type="password")
                ulangi = st.text_input("Ulangi password", type="password")
                kode = st.text_input("Kode pendaftaran dari dosen") if kode_pendaftaran_siswa() else ""
                kirim_daftar = st.form_submit_button("Daftar", use_container_width=True)
            if kirim_daftar:
                berhasil, pesan = daftar_siswa(nrp, nama, password_baru, ulangi, kode)
                if berhasil:
                    st.success("Akun berhasil dibuat. Silakan masuk lewat tab Masuk.")
                else:
                    st.error(pesan)


user = st.session_state.user

if user is None:
    halaman_login()
    st.stop()

kolom_info, kolom_keluar = st.columns([6, 1])
with kolom_info:
    st.caption(f"Masuk sebagai {user['nama']} ({user['role']})")
with kolom_keluar:
    if st.button("Keluar", use_container_width=True):
        st.session_state.clear()
        st.rerun()

if user["role"] == "dosen":
    runpy.run_path(str(Path(__file__).resolve().parent / "app_dosen.py"), run_name="__main__")
elif user["role"] == "siswa":
    tampilkan_halaman_siswa(user)
else:
    st.error("Peran akun tidak dikenal.")

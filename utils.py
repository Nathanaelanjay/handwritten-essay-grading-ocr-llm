import pandas as pd
import io
import openpyxl
from openpyxl.styles import Border, Side, Font, PatternFill
import streamlit as st

def buat_file_excel(df_rekap):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df_rekap.to_excel(writer, index=False, sheet_name='Rekap Nilai')
        worksheet = writer.sheets['Rekap Nilai']
        
        thin_border = Border(
            left=Side(style='thin', color='000000'),
            right=Side(style='thin', color='000000'),
            top=Side(style='thin', color='000000'),
            bottom=Side(style='thin', color='000000')
        )
        
        header_fill = PatternFill(start_color='1F4E78', end_color='1F4E78', fill_type='solid')
        header_font = Font(bold=True, color='FFFFFF')
        
        for col_num in range(1, len(df_rekap.columns) + 1):
            cell = worksheet.cell(row=1, column=col_num)
            cell.fill = header_fill
            cell.font = header_font
            cell.border = thin_border
            
        for row in worksheet.iter_rows(min_row=2, max_row=len(df_rekap) + 1, min_col=1, max_col=len(df_rekap.columns)):
            for cell in row:
                cell.border = thin_border
                if cell.data_type == 'f':
                    cell.data_type = 's'  # teks diawali '=' (mis. nama file) ditulis sebagai teks, bukan rumus
                
        for col in worksheet.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            worksheet.column_dimensions[col_letter].width = max(max_len + 3, 12)

    return output.getvalue()

def reset_sesi_penilaian():
    st.session_state.status_cek = None
    st.session_state.rubrik_approved = False
    st.session_state.hasil_ocr_list = []
    st.session_state.data_rekap_nilai = []
    st.session_state.hasil_evaluasi_list = []
    st.session_state.terakhir_dinilai_rubrik = None
    st.session_state.catatan_tambahan_ai = ""
    st.session_state.terakhir_dipilih_bank = None
import io
from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from report_pdf import generate_jsta_pdf_bytes
from solver import fetch_workbook_from_pubhtml, init_db_and_load, run_analysis

DEFAULT_PUB_URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vS_k-_JwZsPWWUDoO9O2pH5R-EZurgpY6xtMKUprGZFBYrfl5_giZuexw6uQocwRDhBF-2lwnIooC92/pubhtml"
)

st.set_page_config(
    page_title="J-STA v.1 — Analisis Struktur Portal",
    page_icon="📐",
    layout="wide",
)

BASE_DIR = Path(__file__).parent
LOGO_PATH = BASE_DIR / "assets" / "logojsta.svg"


def build_portal_figure(df_nodes: pd.DataFrame, df_elems: pd.DataFrame, df_forces: pd.DataFrame, combo_mode: str):
    fig, ax = plt.subplots(figsize=(10, 6))

    for idx_el, (_, el) in enumerate(df_elems.iterrows()):
        ni = df_nodes[df_nodes.node_id == el.node_i].iloc[0]
        nj = df_nodes[df_nodes.node_id == el.node_j].iloc[0]
        ax.plot(
            [ni.x, nj.x],
            [ni.y, nj.y],
            "k-",
            lw=2.5,
            label="Struktur Portal" if idx_el == 0 else "",
        )

        f_matches = df_forces[df_forces.elem_id == el.elem_id]
        if not f_matches.empty:
            f_row = f_matches.iloc[0]
            ax.text(ni.x + 0.1, ni.y + 0.1, f"M1={f_row['M1 (kNm)']:.1f}", color="crimson", fontsize=8)
            ax.text(nj.x + 0.1, nj.y - 0.18, f"M2={f_row['M2 (kNm)']:.1f}", color="#b45309", fontsize=8)

        ax.text(
            (ni.x + nj.x) / 2.0,
            (ni.y + nj.y) / 2.0 + 0.15,
            f"El-{el.elem_id}",
            color="navy",
            fontweight="bold",
            fontsize=9,
        )

    ax.scatter(df_nodes.x, df_nodes.y, color="darkorange", zorder=5, s=60, label="Titik (Nodes)")
    for _, nd in df_nodes.iterrows():
        ax.text(nd.x - 0.15, nd.y + 0.14, f"N{int(nd.node_id)}", color="#334155", fontsize=8, fontweight="bold")

    ax.set_title(f"J-STA v.1 — Model Portal & Momen Ujung ({combo_mode})", fontsize=12, fontweight="bold")
    ax.set_xlabel("X (m)")
    ax.set_ylabel("Y (m)")
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.axis("equal")
    ax.legend(loc="best", fontsize=8)

    png_buf = io.BytesIO()
    fig.savefig(png_buf, format="png", dpi=200, bbox_inches="tight")
    png_buf.seek(0)
    return fig, png_buf.getvalue()


def build_excel_bytes(df_forces: pd.DataFrame, df_check: pd.DataFrame, df_disp: pd.DataFrame, dfs: dict) -> bytes:
    excel_buf = io.BytesIO()
    with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
        df_forces.round(3).to_excel(writer, sheet_name="Gaya_Dalam", index=False)
        df_check.round(3).to_excel(writer, sheet_name="Cek_SNI_2847", index=False)
        df_disp.round(3).to_excel(writer, sheet_name="Perpindahan_Reaksi", index=False)
        dfs["nodes"].to_excel(writer, sheet_name="Input_Nodes", index=False)
        dfs["elements"].to_excel(writer, sheet_name="Input_Elements", index=False)
    excel_buf.seek(0)
    return excel_buf.getvalue()


# Header utama aplikasi
col_logo, col_head = st.columns([1, 7], vertical_alignment="center")
with col_logo:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=88)
    else:
        st.markdown("### 📐 J-STA")
with col_head:
    st.title("J-STA v.1 — Analisis Struktur Portal")
    st.caption("Direct Stiffness Method (12-DOF 2D Frame) • SQLite • Verifikasi SNI 2847 • Ekspor Excel & PDF Ber-Kop")

# Sidebar kontrol
with st.sidebar:
    st.header("Konfigurasi Analisis")
    project_title = st.text_input("Nama Proyek / Balok / Portal", value="Portal Beton Bertulang 2D")
    pub_url = st.text_input("URL Publish to the Web (.pubhtml)", value=DEFAULT_PUB_URL)
    combo_mode = st.selectbox(
        "Kombinasi Beban (SNI 2847)",
        ["1.2D + 1.6L", "1.4D", "1.0D + 1.0L (Service)"],
        index=0,
    )
    run_clicked = st.button("Jalankan Analisis Struktur", type="primary", use_container_width=True)

if run_clicked:
    try:
        with st.spinner("Mengambil workbook Google Sheets, memuat ke SQLite, dan menjalankan solver 12-DOF..."):
            xls = fetch_workbook_from_pubhtml(pub_url)
            conn, dfs = init_db_and_load(xls)
            conn.close()
            df_forces, df_check, df_disp, R_reactions, summary = run_analysis(dfs, combo_mode)
            fig, plot_png_bytes = build_portal_figure(dfs["nodes"], dfs["elements"], df_forces, combo_mode)
            plt.close(fig)

            st.session_state["jsta_data"] = {
                "project_title": project_title,
                "combo_mode": combo_mode,
                "dfs": dfs,
                "df_forces": df_forces,
                "df_check": df_check,
                "df_disp": df_disp,
                "R_reactions": R_reactions,
                "summary": summary,
                "plot_png_bytes": plot_png_bytes,
            }
        st.success("Analisis struktur selesai dan siap dievaluasi.")
    except Exception as exc:
        st.error(f"Gagal menjalankan analisis: {exc}")

if "jsta_data" in st.session_state:
    data = st.session_state["jsta_data"]
    summary = data["summary"]
    df_forces = data["df_forces"]
    df_check = data["df_check"]
    df_disp = data["df_disp"]
    dfs = data["dfs"]
    plot_png_bytes = data["plot_png_bytes"]
    active_combo = data["combo_mode"]
    active_project = data["project_title"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Jumlah Titik (Nodes)", summary["n_nodes"])
    c2.metric("Jumlah Elemen", summary["n_elements"])
    c3.metric("Total Reaksi ΣRy", f"{summary['total_ry']:.2f} kN")
    c4.metric("Status SNI 2847", "AMAN" if summary["all_safe"] else "CEK ULANG")

    tab_plot, tab_forces, tab_sni, tab_disp, tab_export = st.tabs([
        "1. Plot Portal & Momen",
        "2. Gaya Dalam",
        "3. Cek SNI 2847",
        "4. Perpindahan & Reaksi",
        "5. Unduh Excel & PDF",
    ])

    with tab_plot:
        st.image(plot_png_bytes, use_container_width=True)

    with tab_forces:
        st.dataframe(df_forces.round(3), use_container_width=True, hide_index=True)

    with tab_sni:
        st.dataframe(df_check.round(3), use_container_width=True, hide_index=True)

    with tab_disp:
        st.dataframe(df_disp.round(3), use_container_width=True, hide_index=True)
        st.caption(
            f"Kontrol Keseimbangan Global: ΣRx = {summary['total_rx']:.4f} kN | "
            f"ΣRy = {summary['total_ry']:.4f} kN | ΣMz = {summary['total_mz']:.4f} kNm"
        )

    with tab_export:
        st.subheader("Ekspor Rekapitulasi & Laporan Resmi")
        excel_bytes = build_excel_bytes(df_forces, df_check, df_disp, dfs)
        st.download_button(
            label="📊 Unduh Hasil Excel (.xlsx)",
            data=excel_bytes,
            file_name="Hasil_JSTA_v1.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

        try:
            pdf_bytes = generate_jsta_pdf_bytes(
                project_title=active_project,
                combo_mode=active_combo,
                summary=summary,
                df_forces=df_forces,
                df_check=df_check,
                df_disp=df_disp,
                plot_png_bytes=plot_png_bytes,
                logo_path=LOGO_PATH,
            )
            st.download_button(
                label="📄 Unduh Laporan PDF Ber-Kop J-STA (.pdf)",
                data=pdf_bytes,
                file_name="Laporan_Analisis_JSTA_v1.pdf",
                mime="application/pdf",
                type="primary",
                use_container_width=True,
            )
        except Exception as pdf_err:
            st.warning(f"Generator PDF belum aktif di lingkungan ini: {pdf_err}")
else:
    st.info(
        "Atur nama proyek, URL Google Sheets (.pubhtml), dan kombinasi beban di panel kiri, "
        "lalu klik **Jalankan Analisis Struktur**."
    )


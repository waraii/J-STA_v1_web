import io
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from report_pdf import generate_jsta_pdf_bytes
from solver import (
    build_portal_model_dfs,
    fetch_workbook_from_pubhtml,
    init_db_and_load,
    run_analysis,
)

DEFAULT_PUB_URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vS_k-_JwZsPWWUDoO9O2pH5R-EZurgpY6xtMKUprGZFBYrfl5_giZuexw6uQocwRDhBF-2lwnIooC92/pubhtml"
)

st.set_page_config(
    page_title="J-STA v.1 — NFD, SFD, BMD & Lendutan",
    page_icon="📐",
    layout="wide",
)

BASE_DIR = Path(__file__).parent
LOGO_PATH = BASE_DIR / "assets" / "logojsta.svg"


def _draw_support_mpl(ax, x: float, y: float, fx: int, fy: int, frz: int, size: float = 0.16):
    if fx == 1 and fy == 1 and frz == 1:
        ax.fill_between([x - size, x + size], [y - size * 0.45, y - size * 0.45], [y, y], color="#334155", zorder=6)
    elif fx == 1 and fy == 1 and frz == 0:
        tri_x = [x, x - size * 0.7, x + size * 0.7, x]
        tri_y = [y, y - size, y - size, y]
        ax.plot(tri_x, tri_y, color="#0f172a", lw=1.5, zorder=6)
    elif fx == 0 and fy == 1 and frz == 0:
        tri_x = [x, x - size * 0.7, x + size * 0.7, x]
        tri_y = [y, y - size * 0.8, y - size * 0.8, y]
        ax.plot(tri_x, tri_y, color="#0f172a", lw=1.5, zorder=6)
        ax.plot([x - size * 0.8, x + size * 0.8], [y - size * 1.05, y - size * 1.05], color="#0f172a", lw=1.5, zorder=6)


def _draw_frame_base(ax, df_nodes: pd.DataFrame, df_elems: pd.DataFrame, show_labels: bool = True):
    for _, el in df_elems.iterrows():
        ni = df_nodes[df_nodes.node_id == el.node_i].iloc[0]
        nj = df_nodes[df_nodes.node_id == el.node_j].iloc[0]
        ax.plot([ni.x, nj.x], [ni.y, nj.y], color="#0f172a", lw=2.2, zorder=4)
        if show_labels:
            xm, ym = (ni.x + nj.x) / 2.0, (ni.y + nj.y) / 2.0
            offset_x = -0.14 if abs(nj.x - ni.x) < 1e-6 else 0.0
            offset_y = -0.18 if abs(nj.y - ni.y) < 1e-6 else 0.0
            ax.text(xm + offset_x, ym + offset_y, f"{int(el.elem_id)}", color="#1e293b", fontsize=8.5, fontweight="bold")

    for _, nd in df_nodes.iterrows():
        _draw_support_mpl(ax, float(nd.x), float(nd.y), int(nd.fix_x), int(nd.fix_y), int(nd.fix_rz))
        ax.scatter([nd.x], [nd.y], color="#0f172a", marker="s", s=18, zorder=7)
        if show_labels:
            ax.text(nd.x - 0.14, nd.y + 0.10, f"{int(nd.node_id)}", color="#0f172a", fontsize=8.5, fontweight="bold")


def build_engineering_diagrams(
    df_nodes: pd.DataFrame,
    df_elems: pd.DataFrame,
    profiles: list,
    df_disp: pd.DataFrame,
    combo_mode: str,
    layout_mode: str = "Berjajar (Grid 2x3)",
    show_load: bool = True,
    show_reaction: bool = False,
    show_nfd: bool = True,
    show_sfd: bool = True,
    show_bmd: bool = True,
    show_def: bool = True,
):
    panels = []
    if show_load:
        panels.append("LOAD")
    if show_reaction:
        panels.append("REACTION")
    if show_nfd:
        panels.append("NFD")
    if show_sfd:
        panels.append("SFD")
    if show_bmd:
        panels.append("BMD")
    if show_def:
        panels.append("DEF")

    if not panels:
        panels = ["LOAD", "NFD", "SFD", "BMD", "DEF"]

    if layout_mode.startswith("Bersusun"):
        nrows, ncols = len(panels), 1
        fig, axes = plt.subplots(nrows, ncols, figsize=(9.5, 3.6 * nrows))
    else:
        ncols = 3
        nrows = int(np.ceil(len(panels) / ncols))
        fig, axes = plt.subplots(nrows, ncols, figsize=(14.5, 4.3 * nrows))

    axes_flat = np.atleast_1d(axes).flatten()

    max_abs_N = max([float(np.max(np.abs(p["N"]))) for p in profiles] + [1.0])
    max_abs_V = max([float(np.max(np.abs(p["V"]))) for p in profiles] + [1.0])
    max_abs_M = max([float(np.max(np.abs(p["M"]))) for p in profiles] + [1.0])
    max_disp_m = max([float(np.max(np.hypot(p["dx_def"], p["dy_def"]))) for p in profiles] + [1e-6])

    span_x = max(float(df_nodes["x"].max() - df_nodes["x"].min()), 1.5)
    span_y = max(float(df_nodes["y"].max() - df_nodes["y"].min()), 1.5)
    target_offset = 0.24 * min(span_x, span_y)

    scale_N = target_offset / max_abs_N
    scale_V = target_offset / max_abs_V
    scale_M = target_offset / max_abs_M
    scale_def = (0.18 * min(span_x, span_y)) / max_disp_m

    for idx_ax, ax in enumerate(axes_flat):
        if idx_ax >= len(panels):
            ax.axis("off")
            continue

        kind = panels[idx_ax]
        _draw_frame_base(ax, df_nodes, df_elems, show_labels=(kind in ("LOAD", "DEF")))

        if kind == "LOAD":
            ax.set_title(f"Beban ({combo_mode})", loc="left", fontsize=10, fontweight="bold")
            for p in profiles:
                if abs(p["q"]) > 1e-6:
                    x_line = p["x_base"]
                    y_line = p["y_base"] + 0.22
                    ax.plot(x_line, y_line, color="#0284c7", lw=1.4)
                    for k in range(0, len(x_line), 4):
                        ax.annotate(
                            "",
                            xy=(x_line[k], p["y_base"][k]),
                            xytext=(x_line[k], y_line[k]),
                            arrowprops=dict(arrowstyle="->", color="#0284c7", lw=1.1),
                        )
                    ax.text(np.mean(x_line), np.max(y_line) + 0.08, f"q={p['q']:.2f}", color="#0284c7", fontsize=8, ha="center", fontweight="bold")

                if abs(p["P"]) > 1e-6:
                    mid_idx = len(p["x_base"]) // 2
                    px, py = p["x_base"][mid_idx], p["y_base"][mid_idx]
                    ax.annotate(
                        "",
                        xy=(px, py),
                        xytext=(px, py + 0.55),
                        arrowprops=dict(arrowstyle="->", color="#ea580c", lw=2.0),
                    )
                    ax.text(px, py + 0.60, f"{p['P']:.2f}", color="#ea580c", fontsize=9, ha="center", fontweight="bold")

        elif kind == "REACTION":
            ax.set_title("Reaksi Tumpuan [kN, kNm]", loc="left", fontsize=10, fontweight="bold")
            for _, r in df_disp.iterrows():
                rx, ry, rz = float(r["Rx (kN)"]), float(r["Ry (kN)"]), float(r["Mz (kNm)"])
                nx, ny = float(r["x (m)"]), float(r["y (m)"])
                if abs(ry) > 1e-3:
                    dy_arr = 0.45 if ry >= 0 else -0.45
                    ax.annotate(
                        "",
                        xy=(nx, ny),
                        xytext=(nx, ny - dy_arr),
                        arrowprops=dict(arrowstyle="->", color="#7c3aed", lw=1.8),
                    )
                    ax.text(nx + 0.08, ny - dy_arr * 0.6, f"{ry:.2f}", color="#7c3aed", fontsize=8, fontweight="bold")
                if abs(rx) > 1e-3:
                    dx_arr = 0.45 if rx >= 0 else -0.45
                    ax.annotate(
                        "",
                        xy=(nx, ny),
                        xytext=(nx - dx_arr, ny),
                        arrowprops=dict(arrowstyle="->", color="#7c3aed", lw=1.8),
                    )
                    ax.text(nx - dx_arr * 0.7, ny + 0.08, f"{rx:.2f}", color="#7c3aed", fontsize=8)
                if abs(rz) > 1e-3:
                    ax.text(nx + 0.08, ny - 0.25, f"M={rz:.2f}", color="#7c3aed", fontsize=8)

        elif kind == "NFD":
            ax.set_title("N [kN] — Gaya Normal (NFD)", loc="left", fontsize=10, fontweight="bold")
            for p in profiles:
                val = p["N"]
                xo = p["x_base"] + p["nx"] * (val * scale_N)
                yo = p["y_base"] + p["ny"] * (val * scale_N)
                ax.plot(xo, yo, color="#2563eb", lw=1.6)
                for k in range(len(p["x_base"])):
                    ax.plot([p["x_base"][k], xo[k]], [p["y_base"][k], yo[k]], color="#93c5fd", lw=0.8)
                if np.max(np.abs(val)) > 1e-3:
                    ax.text(xo[0], yo[0], f"{val[0]:.2f}", color="#1d4ed8", fontsize=7.5, fontweight="bold")
                    ax.text(xo[-1], yo[-1], f"{val[-1]:.2f}", color="#1d4ed8", fontsize=7.5, fontweight="bold")

        elif kind == "SFD":
            ax.set_title("Vz [kN] — Gaya Geser (SFD)", loc="left", fontsize=10, fontweight="bold")
            for p in profiles:
                val = p["V"]
                xo = p["x_base"] + p["nx"] * (val * scale_V)
                yo = p["y_base"] + p["ny"] * (val * scale_V)
                ax.plot(xo, yo, color="#16a34a", lw=1.6)
                for k in range(len(p["x_base"])):
                    ax.plot([p["x_base"][k], xo[k]], [p["y_base"][k], yo[k]], color="#86efac", lw=0.8)
                if np.max(np.abs(val)) > 1e-3:
                    ax.text(xo[0], yo[0], f"{val[0]:.2f}", color="#15803d", fontsize=7.5, fontweight="bold")
                    ax.text(xo[-1], yo[-1], f"{val[-1]:.2f}", color="#15803d", fontsize=7.5, fontweight="bold")

        elif kind == "BMD":
            ax.set_title("My [kNm] — Momen Lentur (BMD)", loc="left", fontsize=10, fontweight="bold")
            for p in profiles:
                val = p["M"]
                xo = p["x_base"] + p["nx"] * (val * scale_M)
                yo = p["y_base"] + p["ny"] * (val * scale_M)
                ax.plot(xo, yo, color="#dc2626", lw=1.6)
                for k in range(len(p["x_base"])):
                    ax.plot([p["x_base"][k], xo[k]], [p["y_base"][k], yo[k]], color="#fca5a5", lw=0.8)
                idx_max = int(np.argmax(np.abs(val)))
                if abs(val[idx_max]) > 1e-3:
                    ax.text(xo[idx_max], yo[idx_max], f"{val[idx_max]:.2f}", color="#b91c1c", fontsize=8, fontweight="bold", ha="center")

        elif kind == "DEF":
            ax.set_title("Bentuk deformasi [m / mm]", loc="left", fontsize=10, fontweight="bold")
            for p in profiles:
                xd = p["x_base"] + p["dx_def"] * scale_def
                yd = p["y_base"] + p["dy_def"] * scale_def
                ax.plot(xd, yd, color="#475569", lw=1.8, linestyle="-")
            max_mm = max([float(np.max(np.hypot(p["dx_def"], p["dy_def"]))) * 1000.0 for p in profiles] + [0.0])
            top_y = float(df_nodes["y"].max())
            mid_x = float(df_nodes["x"].mean())
            ax.text(mid_x, top_y - 0.35, f"δ_max = {max_mm:.3f} mm", color="#334155", fontsize=8, ha="center", fontweight="bold")

        ax.set_aspect("equal", adjustable="box")
        ax.grid(True, linestyle=":", alpha=0.55)
        pad_x = 0.25 * span_x + 0.45
        pad_y = 0.25 * span_y + 0.55
        ax.set_xlim(float(df_nodes["x"].min()) - pad_x, float(df_nodes["x"].max()) + pad_x)
        ax.set_ylim(float(df_nodes["y"].min()) - pad_y, float(df_nodes["y"].max()) + pad_y)
        ax.tick_params(labelsize=7.5)

    plt.tight_layout()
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


# Header utama
col_logo, col_head = st.columns([1, 7], vertical_alignment="center")
with col_logo:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=88)
    else:
        st.markdown("### 📐 J-STA")
with col_head:
    st.title("J-STA v.1 — Laporan & Diagram NFD, SFD, BMD & Lendutan")
    st.caption("Direct Stiffness Method (12-DOF) • Tumpuan Sendi / Roll / Jepit • Beban Merata & Terpusat • SNI 2847")

if "jsta_diag_state" not in st.session_state:
    init_dfs = build_portal_model_dfs(
        span_m=2.4,
        height_m=2.0,
        sup_left="pin",
        sup_right="roll",
        q_beam=0.0,
        p_beam=10.0,
        load_case="LIVE",
    )
    f0, c0, d0, r0, s0, prof0 = run_analysis(init_dfs, "1.2D + 1.6L")
    fig0, png0 = build_engineering_diagrams(init_dfs["nodes"], init_dfs["elements"], prof0, d0, "1.2D + 1.6L")
    plt.close(fig0)
    st.session_state["jsta_diag_state"] = {
        "project_title": "Portal 2D — Analisis NFD, SFD, BMD & Lendutan",
        "combo_mode": "1.2D + 1.6L",
        "dfs": init_dfs,
        "df_forces": f0,
        "df_check": c0,
        "df_disp": d0,
        "R_reactions": r0,
        "summary": s0,
        "profiles": prof0,
        "plot_png_bytes": png0,
    }

state = st.session_state["jsta_diag_state"]

with st.sidebar:
    st.header("Pengaturan Proyek & Sheets")
    project_title = st.text_input("Nama Proyek", value=state["project_title"])
    combo_mode = st.selectbox(
        "Kombinasi Beban (SNI 2847)",
        ["1.2D + 1.6L", "1.4D", "1.0D + 1.0L (Service)"],
        index=["1.2D + 1.6L", "1.4D", "1.0D + 1.0L (Service)"].index(state["combo_mode"]),
    )
    pub_url = st.text_input("URL Publish to the Web (.pubhtml)", value=DEFAULT_PUB_URL)
    if st.button("Muat Data dari Google Sheets", use_container_width=True):
        try:
            with st.spinner("Mengambil data Google Sheets ke SQLite..."):
                xls = fetch_workbook_from_pubhtml(pub_url)
                conn, loaded_dfs = init_db_and_load(xls)
                conn.close()
                fn, cn, dn, rn, sn, pn = run_analysis(loaded_dfs, combo_mode)
                fign, pngn = build_engineering_diagrams(loaded_dfs["nodes"], loaded_dfs["elements"], pn, dn, combo_mode)
                plt.close(fign)
                st.session_state["jsta_diag_state"] = {
                    "project_title": project_title,
                    "combo_mode": combo_mode,
                    "dfs": loaded_dfs,
                    "df_forces": fn,
                    "df_check": cn,
                    "df_disp": dn,
                    "R_reactions": rn,
                    "summary": sn,
                    "profiles": pn,
                    "plot_png_bytes": pngn,
                }
            st.rerun()
        except Exception as exc:
            st.error(f"Gagal memuat Google Sheets: {exc}")

# Kontrol geometri, tumpuan, beban merata/terpusat & penampang
st.subheader("Input Geometri, Tumpuan & Pembebanan")
cur_nodes = state["dfs"]["nodes"]
cur_loads = state["dfs"]["loads"]
cur_sec = state["dfs"]["sections"].iloc[0]
cur_mat = state["dfs"]["materials"].iloc[0]

def _sup_code(row):
    fx, fy, frz = int(row.fix_x), int(row.fix_y), int(row.fix_rz)
    if fx == 1 and fy == 1 and frz == 1:
        return "fixed"
    if fx == 0 and fy == 1 and frz == 0:
        return "roll"
    return "pin"

def_span = float(cur_nodes[cur_nodes.node_id == 2].iloc[0].x - cur_nodes[cur_nodes.node_id == 1].iloc[0].x) if len(cur_nodes) >= 2 else 2.4
def_height = float(cur_nodes[cur_nodes.node_id == 1].iloc[0].y - cur_nodes[cur_nodes.node_id == 3].iloc[0].y) if len(cur_nodes) >= 3 else 2.0
def_sl = _sup_code(cur_nodes[cur_nodes.node_id == 3].iloc[0]) if len(cur_nodes) >= 3 else "pin"
def_sr = _sup_code(cur_nodes[cur_nodes.node_id == 4].iloc[0]) if len(cur_nodes) >= 4 else "roll"

beam_ld = cur_loads[cur_loads.elem_id == 2]
def_q = float(beam_ld["q_dist"].sum()) if not beam_ld.empty else 0.0
def_p = float(beam_ld["P_point"].sum()) if not beam_ld.empty else 10.0
def_case = str(beam_ld.iloc[0]["load_case"]).upper() if not beam_ld.empty else "LIVE"
if def_case not in ("LIVE", "DEAD"):
    def_case = "LIVE"

c1, c2, c3, c4, c5, c6 = st.columns([1.0, 1.0, 1.1, 1.1, 1.1, 1.1], vertical_alignment="bottom")
with c1:
    span_m = st.number_input("Jarak / Bentang (m)", min_value=0.5, max_value=30.0, value=max(0.5, abs(def_span)), step=0.2)
with c2:
    height_m = st.number_input("Tinggi Kolom (m)", min_value=0.5, max_value=30.0, value=max(0.5, abs(def_height)), step=0.2)
with c3:
    sup_l_lbl = st.selectbox("Tumpuan Kiri", ["Sendi", "Roll", "Jepit"], index=["pin", "roll", "fixed"].index(def_sl))
with c4:
    sup_r_lbl = st.selectbox("Tumpuan Kanan", ["Roll", "Sendi", "Jepit"], index=["roll", "pin", "fixed"].index(def_sr))
with c5:
    q_beam = st.number_input("Beban Merata q (kN/m)", value=def_q, step=0.5)
with c6:
    p_beam = st.number_input("Beban Terpusat P (kN)", value=def_p, step=1.0)

c7, c8, c9, c10, c11 = st.columns([1.0, 1.0, 1.0, 1.0, 1.4], vertical_alignment="bottom")
with c7:
    load_case = st.selectbox("Kasus Beban", ["LIVE", "DEAD"], index=["LIVE", "DEAD"].index(def_case))
with c8:
    b_mm = st.number_input("Lebar b (mm)", min_value=100.0, value=float(cur_sec.b), step=25.0)
with c9:
    h_mm = st.number_input("Tinggi h (mm)", min_value=150.0, value=float(cur_sec.h), step=50.0)
with c10:
    fc_val = st.number_input("f'c (MPa)", min_value=10.0, value=float(cur_mat.fc), step=1.0)
with c11:
    recalc_btn = st.button("Hitung & Perbarui Diagram", type="primary", use_container_width=True)

sup_inv = {"Sendi": "pin", "Roll": "roll", "Jepit": "fixed"}

# Bar kontrol tampilan diagram (seperti toolbar atas pada gambar referensi)
st.divider()
st.subheader("Tampilan Diagram (Beban, Reaksi, NFD, SFD, BMD & Lendutan)")

t1, t2, t3, t4, t5, t6, t7 = st.columns([1.5, 1.0, 1.0, 1.0, 1.0, 1.0, 1.2])
with t1:
    layout_mode = st.selectbox("Susunan", ["Berjajar (Grid 2x3)", "Bersusun (Vertikal)"])
with t2:
    show_load = st.checkbox("Beban", value=True)
with t3:
    show_reaction = st.checkbox("Reaksi", value=False)
with t4:
    show_nfd = st.checkbox("N (NFD)", value=True)
with t5:
    show_sfd = st.checkbox("Vz (SFD)", value=True)
with t6:
    show_bmd = st.checkbox("My (BMD)", value=True)
with t7:
    show_def = st.checkbox("Lendutan", value=True)

if recalc_btn:
    new_dfs = build_portal_model_dfs(
        span_m=span_m,
        height_m=height_m,
        sup_left=sup_inv[sup_l_lbl],
        sup_right=sup_inv[sup_r_lbl],
        q_beam=q_beam,
        p_beam=p_beam,
        load_case=load_case,
        fc=fc_val,
        fy=float(cur_mat.fy),
        E_mpa=float(cur_mat.E),
        b_mm=b_mm,
        h_mm=h_mm,
        d_mm=max(50.0, h_mm - 50.0),
        As_bot=float(cur_sec.As_bot),
        As_top=float(cur_sec.As_top),
        Av_s=float(cur_sec.Av_s),
    )
    fu, cu, du, ru, su, pu = run_analysis(new_dfs, combo_mode)
    figu, pngu = build_engineering_diagrams(
        new_dfs["nodes"], new_dfs["elements"], pu, du, combo_mode,
        layout_mode=layout_mode, show_load=show_load, show_reaction=show_reaction,
        show_nfd=show_nfd, show_sfd=show_sfd, show_bmd=show_bmd, show_def=show_def,
    )
    plt.close(figu)
    st.session_state["jsta_diag_state"] = {
        "project_title": project_title,
        "combo_mode": combo_mode,
        "dfs": new_dfs,
        "df_forces": fu,
        "df_check": cu,
        "df_disp": du,
        "R_reactions": ru,
        "summary": su,
        "profiles": pu,
        "plot_png_bytes": pngu,
    }
    st.rerun()

state = st.session_state["jsta_diag_state"]
fig_live, png_live = build_engineering_diagrams(
    state["dfs"]["nodes"],
    state["dfs"]["elements"],
    state["profiles"],
    state["df_disp"],
    combo_mode,
    layout_mode=layout_mode,
    show_load=show_load,
    show_reaction=show_reaction,
    show_nfd=show_nfd,
    show_sfd=show_sfd,
    show_bmd=show_bmd,
    show_def=show_def,
)
plt.close(fig_live)
state["plot_png_bytes"] = png_live

st.image(png_live, use_container_width=True)

# Tabel & ekspor PDF/Excel
tab_forces, tab_sni, tab_disp, tab_export = st.tabs([
    "📊 Gaya Dalam (N, V, M)",
    "✅ Cek SNI 2847",
    "📍 Lendutan & Reaksi",
    "📄 Cetak PDF Ber-Kop & Excel",
])

with tab_forces:
    st.dataframe(state["df_forces"].round(3), use_container_width=True, hide_index=True)

with tab_sni:
    st.dataframe(state["df_check"].round(3), use_container_width=True, hide_index=True)

with tab_disp:
    st.dataframe(state["df_disp"].round(3), use_container_width=True, hide_index=True)

with tab_export:
    excel_bytes = build_excel_bytes(state["df_forces"], state["df_check"], state["df_disp"], state["dfs"])
    st.download_button(
        label="📊 Unduh Rekap Excel (.xlsx)",
        data=excel_bytes,
        file_name="Hasil_JSTA_v1.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

    try:
        pdf_bytes = generate_jsta_pdf_bytes(
            project_title=project_title,
            combo_mode=combo_mode,
            summary=state["summary"],
            df_forces=state["df_forces"],
            df_check=state["df_check"],
            df_disp=state["df_disp"],
            plot_png_bytes=png_live,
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


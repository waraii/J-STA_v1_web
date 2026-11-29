import io
import sqlite3
import urllib.request
import numpy as np
import pandas as pd


def fetch_workbook_from_pubhtml(pub_html_url: str) -> pd.ExcelFile:
    clean_url = pub_html_url.strip()
    if clean_url.startswith("[") and "](" in clean_url:
        clean_url = clean_url.split("](")[0][1:]
    if "/pubhtml" in clean_url:
        xlsx_url = clean_url.replace("/pubhtml", "/pub?output=xlsx")
    elif "/pub" in clean_url and "output=" not in clean_url:
        sep = "&" if "?" in clean_url else "?"
        xlsx_url = f"{clean_url}{sep}output=xlsx"
    else:
        xlsx_url = clean_url

    req = urllib.request.Request(xlsx_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return pd.ExcelFile(io.BytesIO(resp.read()))


def init_db_and_load(xls: pd.ExcelFile):
    conn = sqlite3.connect(":memory:")
    cursor = conn.cursor()
    cursor.executescript("""
    CREATE TABLE nodes (
        node_id INTEGER PRIMARY KEY,
        x REAL NOT NULL,
        y REAL NOT NULL,
        fix_x INTEGER DEFAULT 0,
        fix_y INTEGER DEFAULT 0,
        fix_rz INTEGER DEFAULT 0
    );

    CREATE TABLE materials (
        mat_id TEXT PRIMARY KEY,
        fc REAL NOT NULL,
        fy REAL NOT NULL,
        E REAL NOT NULL
    );

    CREATE TABLE sections (
        sec_id TEXT PRIMARY KEY,
        b REAL NOT NULL,
        h REAL NOT NULL,
        d REAL NOT NULL,
        As_bot REAL DEFAULT 0,
        As_top REAL DEFAULT 0,
        Av_s REAL DEFAULT 0
    );

    CREATE TABLE elements (
        elem_id INTEGER PRIMARY KEY,
        node_i INTEGER,
        node_j INTEGER,
        mat_id TEXT,
        sec_id TEXT,
        elem_type TEXT
    );

    CREATE TABLE loads (
        load_id INTEGER PRIMARY KEY AUTOINCREMENT,
        elem_id INTEGER,
        load_case TEXT,
        q_dist REAL DEFAULT 0,
        P_point REAL DEFAULT 0
    );
    """)

    dfs = {}
    sheet_map = [
        ("Nodes", "nodes", "nodes"),
        ("Materials", "materials", "materials"),
        ("Sections", "sections", "sections"),
        ("Elements", "elements", "elements"),
        ("Loads", "loads", "loads"),
    ]

    for sheet_name, key, table_name in sheet_map:
        df = pd.read_excel(xls, sheet_name=sheet_name)
        df.columns = [str(c).strip() for c in df.columns]
        df = df.dropna(how="all")
        if table_name == "loads" and "load_id" in df.columns:
            df = df.drop(columns=["load_id"])
        df.to_sql(table_name, conn, if_exists="append", index=False)
        dfs[key] = df

    conn.commit()
    return conn, dfs


def get_element_matrices(x1: float, y1: float, x2: float, y2: float, E: float, A: float, I: float):
    dx, dy = float(x2) - float(x1), float(y2) - float(y1)
    L = float(np.hypot(dx, dy))
    if L <= 0:
        raise ValueError("Panjang elemen tidak boleh nol (periksa koordinat titik i dan j).")

    c, s = dx / L, dy / L

    k_loc = np.array([
        [E * A / L, 0.0, 0.0, -E * A / L, 0.0, 0.0],
        [0.0, 12.0 * E * I / (L ** 3), 6.0 * E * I / (L ** 2), 0.0, -12.0 * E * I / (L ** 3), 6.0 * E * I / (L ** 2)],
        [0.0, 6.0 * E * I / (L ** 2), 4.0 * E * I / L, 0.0, -6.0 * E * I / (L ** 2), 2.0 * E * I / L],
        [-E * A / L, 0.0, 0.0, E * A / L, 0.0, 0.0],
        [0.0, -12.0 * E * I / (L ** 3), -6.0 * E * I / (L ** 2), 0.0, 12.0 * E * I / (L ** 3), -6.0 * E * I / (L ** 2)],
        [0.0, 6.0 * E * I / (L ** 2), 2.0 * E * I / L, 0.0, -6.0 * E * I / (L ** 2), 4.0 * E * I / L],
    ], dtype=float)

    T = np.array([
        [c, s, 0.0, 0.0, 0.0, 0.0],
        [-s, c, 0.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, c, s, 0.0],
        [0.0, 0.0, 0.0, -s, c, 0.0],
        [0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
    ], dtype=float)

    k_glob = T.T @ k_loc @ T
    return L, k_loc, T, k_glob


def run_analysis(dfs: dict, combo_mode: str):
    factors = {
        "1.4D": {"DEAD": 1.4, "LIVE": 0.0},
        "1.2D + 1.6L": {"DEAD": 1.2, "LIVE": 1.6},
        "1.0D + 1.0L (Service)": {"DEAD": 1.0, "LIVE": 1.0},
    }[combo_mode]

    df_nodes = dfs["nodes"].copy()
    df_mats = dfs["materials"].copy()
    df_secs = dfs["sections"].copy()
    df_elems = dfs["elements"].copy()
    df_loads = dfs["loads"].copy()

    df_loads["load_case"] = df_loads["load_case"].astype(str).str.strip().str.upper()
    df_loads["q_dist"] = pd.to_numeric(df_loads["q_dist"], errors="coerce").fillna(0.0)
    df_loads["P_point"] = pd.to_numeric(df_loads["P_point"], errors="coerce").fillna(0.0)

    df_loads["q_factored"] = df_loads.apply(lambda r: r["q_dist"] * factors.get(r["load_case"], 0.0), axis=1)
    df_loads["P_factored"] = df_loads.apply(lambda r: r["P_point"] * factors.get(r["load_case"], 0.0), axis=1)
    elem_loads = df_loads.groupby("elem_id")[["q_factored", "P_factored"]].sum().to_dict("index")

    n_nodes = len(df_nodes)
    ndof = 3 * n_nodes
    K_global = np.zeros((ndof, ndof), dtype=float)
    F_global = np.zeros(ndof, dtype=float)
    node_map = {int(row.node_id): idx for idx, row in df_nodes.iterrows()}
    element_cache = {}

    for _, el in df_elems.iterrows():
        ni = df_nodes[df_nodes.node_id == el.node_i].iloc[0]
        nj = df_nodes[df_nodes.node_id == el.node_j].iloc[0]
        mat = df_mats[df_mats.mat_id == el.mat_id].iloc[0]
        sec = df_secs[df_secs.sec_id == el.sec_id].iloc[0]

        E_kNm2 = float(mat.E) * 1000.0
        b_m = float(sec.b) / 1000.0
        h_m = float(sec.h) / 1000.0
        A_m2 = b_m * h_m
        I_m4 = (b_m * (h_m ** 3)) / 12.0

        L, k_loc, T, k_glob = get_element_matrices(ni.x, ni.y, nj.x, nj.y, E_kNm2, A_m2, I_m4)

        q = float(elem_loads.get(el.elem_id, {}).get("q_factored", 0.0))
        P = float(elem_loads.get(el.elem_id, {}).get("P_factored", 0.0))

        f_fef_loc = np.array([
            0.0,
            (q * L / 2.0) + (P / 2.0),
            (q * (L ** 2) / 12.0) + (P * L / 8.0),
            0.0,
            (q * L / 2.0) + (P / 2.0),
            -(q * (L ** 2) / 12.0) - (P * L / 8.0),
        ], dtype=float)

        idx_i = node_map[int(el.node_i)]
        idx_j = node_map[int(el.node_j)]
        dofs = [3 * idx_i, 3 * idx_i + 1, 3 * idx_i + 2, 3 * idx_j, 3 * idx_j + 1, 3 * idx_j + 2]

        f_fef_glob = T.T @ f_fef_loc
        for r in range(6):
            F_global[dofs[r]] -= f_fef_glob[r]
            for c in range(6):
                K_global[dofs[r], dofs[c]] += k_glob[r, c]

        element_cache[el.elem_id] = {
            "L": L,
            "k_loc": k_loc,
            "T": T,
            "dofs": dofs,
            "f_fef_loc": f_fef_loc,
            "q": q,
            "P": P,
        }

    restrained_dofs = []
    for _, row in df_nodes.iterrows():
        idx = node_map[int(row.node_id)]
        if int(row.fix_x) == 1:
            restrained_dofs.append(3 * idx)
        if int(row.fix_y) == 1:
            restrained_dofs.append(3 * idx + 1)
        if int(row.fix_rz) == 1:
            restrained_dofs.append(3 * idx + 2)

    restrained_set = set(restrained_dofs)
    free_dofs = [d for d in range(ndof) if d not in restrained_set]

    U_global = np.zeros(ndof, dtype=float)
    if free_dofs:
        U_global[free_dofs] = np.linalg.solve(
            K_global[np.ix_(free_dofs, free_dofs)],
            F_global[free_dofs],
        )
    R_reactions = K_global @ U_global - F_global

    disp_rows = []
    for _, row in df_nodes.iterrows():
        idx = node_map[int(row.node_id)]
        disp_rows.append({
            "node_id": row.node_id,
            "ux (mm)": U_global[3 * idx] * 1000.0,
            "uy (mm)": U_global[3 * idx + 1] * 1000.0,
            "rz (mrad)": U_global[3 * idx + 2] * 1000.0,
            "Rx (kN)": R_reactions[3 * idx],
            "Ry (kN)": R_reactions[3 * idx + 1],
            "Mz (kNm)": R_reactions[3 * idx + 2],
        })
    df_disp = pd.DataFrame(disp_rows)

    internal_forces = []
    for el_id, data in element_cache.items():
        u_glob_el = U_global[data["dofs"]]
        u_loc_el = data["T"] @ u_glob_el
        f_end_loc = data["k_loc"] @ u_loc_el + data["f_fef_loc"]

        N1, V1, M1, N2, V2, M2 = f_end_loc
        L, q = data["L"], data["q"]

        M_mid = M1 + V1 * (L / 2.0) - q * ((L / 2.0) ** 2) / 2.0
        M_max = max(abs(M1), abs(M2), abs(M_mid))
        V_max = max(abs(V1), abs(V2))
        N_max = max(abs(N1), abs(N2))

        internal_forces.append({
            "elem_id": el_id,
            "L (m)": L,
            "N1 (kN)": N1,
            "V1 (kN)": V1,
            "M1 (kNm)": M1,
            "N2 (kN)": N2,
            "V2 (kN)": V2,
            "M2 (kNm)": M2,
            "N_max (kN)": N_max,
            "V_max (kN)": V_max,
            "M_max (kNm)": M_max,
            "delta_max (mm)": float(np.max(np.abs(u_loc_el[[1, 4]]))) * 1000.0,
        })

    df_forces = pd.DataFrame(internal_forces)

    def check_sni_2847(row):
        el = df_elems[df_elems.elem_id == row.elem_id].iloc[0]
        mat = df_mats[df_mats.mat_id == el.mat_id].iloc[0]
        sec = df_secs[df_secs.sec_id == el.sec_id].iloc[0]

        fc = float(mat.fc)
        fy = float(mat.fy)
        b = float(sec.b)
        d = float(sec.d)
        As = max(float(sec.As_bot), float(sec.As_top))
        Av_s = float(sec.Av_s)
        L_val = float(row["L (m)"])
        M_val = float(row["M_max (kNm)"])
        V_val = float(row["V_max (kN)"])
        delta_val = float(row["delta_max (mm)"])

        a = (As * fy) / (0.85 * fc * b) if (fc * b) > 0 else 0.0
        Mn_kNm = (As * fy * max(d - a / 2.0, 0.0)) / 1e6
        phi_Mn = 0.90 * Mn_kNm
        rasio_M = M_val / phi_Mn if phi_Mn > 0 else 999.0

        Vc_kN = (0.17 * np.sqrt(max(fc, 0.0)) * b * d) / 1000.0
        Vs_kN = (Av_s * fy * d) / 1000.0
        phi_Vn = 0.75 * (Vc_kN + Vs_kN)
        rasio_V = V_val / phi_Vn if phi_Vn > 0 else 999.0

        delta_izin_mm = (L_val * 1000.0) / 240.0
        is_safe = (rasio_M <= 1.0) and (rasio_V <= 1.0) and (delta_val <= delta_izin_mm)
        status = "AMAN" if is_safe else "TIDAK AMAN"

        return pd.Series(
            [phi_Mn, rasio_M, phi_Vn, rasio_V, delta_izin_mm, status],
            index=["phi_Mn (kNm)", "DCR_Lentur", "phi_Vn (kN)", "DCR_Geser", "Delta_Izin (mm)", "Status_SNI"],
        )

    df_check = pd.concat(
        [df_forces[["elem_id", "M_max (kNm)", "V_max (kN)", "delta_max (mm)"]], df_forces.apply(check_sni_2847, axis=1)],
        axis=1,
    )

    summary = {
        "n_nodes": n_nodes,
        "n_elements": len(df_elems),
        "total_rx": float(np.sum(R_reactions[0::3])),
        "total_ry": float(np.sum(R_reactions[1::3])),
        "total_mz": float(np.sum(R_reactions[2::3])),
        "max_dcr_m": float(df_check["DCR_Lentur"].max()) if not df_check.empty else 0.0,
        "max_dcr_v": float(df_check["DCR_Geser"].max()) if not df_check.empty else 0.0,
        "all_safe": bool((df_check["Status_SNI"] == "AMAN").all()) if not df_check.empty else False,
    }

    return df_forces, df_check, df_disp, R_reactions, summary

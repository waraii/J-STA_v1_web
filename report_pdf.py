import base64
from datetime import datetime
from pathlib import Path
from weasyprint import HTML


def _encode_svg_base64(logo_path: Path) -> str:
    if logo_path and logo_path.exists():
        svg_bytes = logo_path.read_bytes()
        return base64.b64encode(svg_bytes).decode("utf-8")
    return ""


def _encode_png_base64(png_bytes: bytes) -> str:
    if not png_bytes:
        return ""
    return base64.b64encode(png_bytes).decode("utf-8")


def generate_jsta_pdf_bytes(
    project_title: str,
    combo_mode: str,
    summary: dict,
    df_forces,
    df_check,
    df_disp,
    plot_png_bytes: bytes = None,
    logo_path: Path = None,
) -> bytes:
    svg_b64 = _encode_svg_base64(logo_path)
    if svg_b64:
        logo_html = (
            f'<img src="data:image/svg+xml;base64,{svg_b64}" '
            f'style="height: 54px; width: auto; display: block;" alt="Logo J-STA">'
        )
    else:
        logo_html = (
            '<div style="padding: 8px 12px; background: #0f172a; color: #f97316; '
            'font-weight: bold; border-radius: 4px; font-size: 13pt;">J-STA</div>'
        )

    png_b64 = _encode_png_base64(plot_png_bytes)
    plot_section = ""
    if png_b64:
        plot_section = f"""
        <h2>1. Visualisasi Model Portal &amp; Momen Ujung</h2>
        <div class="plot-box">
            <img src="data:image/png;base64,{png_b64}" alt="Plot Portal J-STA">
        </div>
        """

    tbl_forces_html = df_forces.round(3).to_html(index=False, classes="data-table")
    tbl_check_html = df_check.round(3).to_html(index=False, classes="data-table")
    tbl_disp_html = df_disp.round(3).to_html(index=False, classes="data-table")
    printed_at = datetime.now().strftime("%d %B %Y, %H:%M")

    status_badge = (
        '<span class="badge-safe">MEMENUHI SYARAT (AMAN)</span>'
        if summary.get("all_safe", False)
        else '<span class="badge-unsafe">PERLU EVALUASI ULANG</span>'
    )

    html_str = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<style>
  @page {{
    size: A4 portrait;
    margin: 15mm 15mm 18mm 15mm;
    @bottom-left {{
      content: "J-STA v.1 — Jana Statica Structural Analysis";
      font-family: Arial, Helvetica, sans-serif;
      font-size: 8pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Halaman " counter(page) " dari " counter(pages);
      font-family: Arial, Helvetica, sans-serif;
      font-size: 8pt;
      color: #64748b;
    }}
  }}
  body {{
    font-family: Arial, Helvetica, sans-serif;
    font-size: 9pt;
    color: #1e293b;
    line-height: 1.45;
    margin: 0;
  }}
  .kop-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 3px solid #0f172a;
    padding-bottom: 10px;
    margin-bottom: 14px;
  }}
  .kop-left {{
    display: flex;
    align-items: center;
    gap: 14px;
  }}
  .kop-title h1 {{
    margin: 0;
    font-size: 15pt;
    color: #0f172a;
    letter-spacing: 0.3px;
  }}
  .kop-title .sub {{
    margin: 2px 0 0 0;
    font-size: 8.5pt;
    color: #475569;
  }}
  .kop-title .proj {{
    margin: 3px 0 0 0;
    font-size: 9pt;
    font-weight: bold;
    color: #ea580c;
  }}
  .kop-meta {{
    text-align: right;
    font-size: 8pt;
    color: #334155;
    line-height: 1.4;
  }}
  .summary-strip {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-left: 4px solid #f97316;
    padding: 8px 12px;
    margin-bottom: 14px;
    font-size: 8.5pt;
  }}
  .badge-safe {{
    background: #dcfce7;
    color: #166534;
    padding: 2px 6px;
    border-radius: 3px;
    font-weight: bold;
    font-size: 7.5pt;
  }}
  .badge-unsafe {{
    background: #fee2e2;
    color: #991b1b;
    padding: 2px 6px;
    border-radius: 3px;
    font-weight: bold;
    font-size: 7.5pt;
  }}
  h2 {{
    font-size: 10.5pt;
    color: #0f172a;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 3px;
    margin-top: 16px;
    margin-bottom: 8px;
  }}
  .plot-box {{
    text-align: center;
    margin: 8px 0 14px 0;
  }}
  .plot-box img {{
    max-width: 94%;
    max-height: 270px;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
  }}
  .data-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 7.8pt;
    margin-bottom: 12px;
  }}
  .data-table th {{
    background-color: #0f172a;
    color: #ffffff;
    font-weight: bold;
    padding: 5px 6px;
    border: 1px solid #0f172a;
    text-align: center;
  }}
  .data-table td {{
    padding: 4px 6px;
    border: 1px solid #cbd5e1;
    text-align: right;
  }}
  .data-table td:first-child {{
    text-align: center;
    font-weight: bold;
  }}
  .data-table tr:nth-child(even) {{
    background-color: #f8fafc;
  }}
</style>
</head>
<body>
  <div class="kop-header">
    <div class="kop-left">
      {logo_html}
      <div class="kop-title">
        <h1>J-STA v.1 — LAPORAN ANALISIS STRUKTUR</h1>
        <p class="sub">Jana Statica • Direct Stiffness Method (12-DOF 2D Frame) &amp; SNI 2847</p>
        <p class="proj">Proyek: {project_title}</p>
      </div>
    </div>
    <div class="kop-meta">
      <div><strong>Kombinasi:</strong> {combo_mode}</div>
      <div><strong>Dicetak:</strong> {printed_at}</div>
      <div><strong>Status:</strong> {status_badge}</div>
    </div>
  </div>

  <div class="summary-strip">
    <strong>Ringkasan Keseimbangan &amp; Rasio:</strong>
    Titik = {summary.get('n_nodes', 0)} &nbsp;|&nbsp;
    Elemen = {summary.get('n_elements', 0)} &nbsp;|&nbsp;
    &Sigma;Rx = {summary.get('total_rx', 0.0):.3f} kN &nbsp;|&nbsp;
    &Sigma;Ry = {summary.get('total_ry', 0.0):.3f} kN &nbsp;|&nbsp;
    Max DCR Lentur = {summary.get('max_dcr_m', 0.0):.3f} &nbsp;|&nbsp;
    Max DCR Geser = {summary.get('max_dcr_v', 0.0):.3f}
  </div>

  {plot_section}

  <h2>2. Rekapitulasi Gaya Ujung &amp; Gaya Dalam Maksimum</h2>
  {tbl_forces_html}

  <h2>3. Pemeriksaan Kapasitas Beton Bertulang (SNI 2847)</h2>
  {tbl_check_html}

  <h2>4. Perpindahan Titik (Nodal Displacement) &amp; Reaksi Tumpuan</h2>
  {tbl_disp_html}
</body>
</html>"""

    return HTML(string=html_str).write_pdf()

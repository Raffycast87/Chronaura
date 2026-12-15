#!/usr/bin/env python3
"""AURORA Lab 1.1.2: trace published DAC impulse-response figures from source pixels.

Run on a machine with internet access:
  python -m pip install -r requirements.txt
  python scripts/digitize_published_curves.py

Outputs are curve traces digitized from published figures and resampled at 705.6 kHz.
They are NOT manufacturer FIR taps. Chord/dCS/MSB figures are measured analog-output responses;
CS43198 figures are combined digital-filter responses. Keep their domains distinct.
"""
from __future__ import annotations
import csv, json, urllib.request
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'data_sources' / 'pixel_digitizer_downloads'
OUT = ROOT / 'runs' / 'pixel_digitized_run'
COEFF = OUT / 'coefficients'
PLOTS = ROOT / 'plots' / 'reference_vs_reconstruction_pixel_digitized'
for p in (SRC, OUT, COEFF, PLOTS): p.mkdir(parents=True, exist_ok=True)
FS_IN = 44_100
L = 16
FS_OUT = FS_IN * L
UA = 'Mozilla/5.0 (compatible; AURORA-Virtual-DAC-Lab/0.3; research digitizer)'
_DOWNLOAD_FAILURES: dict[str, str] = {}

# Plot boxes are calibrated in source pixels for Stereophile JPEGs, normalized for PDF pages. Axis bounds were read from the
# published raster/page frame, not inferred from the detected coloured line.
# x_min/max and y_min/max are the values printed on the figure axes.
FIGS = {
 'chord_dave_output': {
   'url': 'https://www.stereophile.com/images/617Davefig01.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box_px': [73, 10, 584, 365],
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -4.0, 'y_max': 12.0,
   'x_unit': 'ms', 'y_unit': 'V', 'colour': 'red',
   'source': 'Stereophile, Chord DAVE Measurements, Fig. 1: analog output impulse response, 44.1 kHz, 4 ms window',
   'peak_search': [2000.0, 3000.0],
 },
 'dcs_vivaldi_f1_output': {
   'url': 'https://stereophile.com/images/323-dcsvapexfig01.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box': [79/600, 11/428, 583/600, 391/428],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -3.0, 'y_max': 9.0,
   'x_unit': 'ms', 'y_unit': 'V', 'colour': 'red',
   'source': 'Stereophile, dCS Vivaldi Apex Measurements, Fig. 1: F1 analog output impulse response, 44.1 kHz, 4 ms window',
   'axis_calibration_note': 'F1 original raster 600x428; x=0 and x=4 ms calibrated to visible frame/tick centers at px 79 and 583; y-frame px 11..391. Manual calibration; raster uncertainty remains.',
   'peak_search': [2000.0, 2800.0],
 },
 'dcs_vivaldi_f5_output': {
   'url': 'https://stereophile.com/images/323-dcsvapexfig02.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box_px': [73, 10, 584, 365],
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -4.0, 'y_max': 7.0,
   'x_unit': 'ms', 'y_unit': 'V', 'colour': 'red',
   'source': 'Stereophile, dCS Vivaldi Apex Measurements, Fig. 2: F5 analog output impulse response, 44.1 kHz, 4 ms window',
   'peak_search': [1000.0, 1800.0],
 },
 'cs43198_fast_linear': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 124,
   # Corrected fractions: x is divided by page width (1088), y by page height (1536).
   # These are the plot frames for Fig. 9-21 and Fig. 9-22 on printed page 125.
   'plot_box': [151/1088, 503/1536, 523/1088, 764/1536],
   'x_min': 0.0, 'x_max': 2500.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.125, Fig. 9-21: single-speed fast-roll-off impulse response, linear phase',
   'peak_search': [600.0, 1000.0],
 },
 'cs43198_fast_minphase': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 124,
   'plot_box': [624/1088, 503/1536, 997/1088, 764/1536],
   'x_min': 0.0, 'x_max': 2500.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.125, Fig. 9-22: single-speed fast-roll-off impulse response, minimum phase',
   'peak_search': [0.0, 250.0],
 },
 'cs43198_slow_linear': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 123,
   # Printed p.124, Fig. 9-15; single-speed slow-roll-off, linear phase.
   'plot_box': [151/1088, 503/1536, 523/1088, 764/1536],
   'x_min': 0.0, 'x_max': 2500.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.124, Fig. 9-15: single-speed slow-roll-off impulse response, linear phase',
   'peak_search': [600.0, 1000.0],
 },
 'cs43198_slow_minphase': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 123,
   'plot_box': [624/1088, 503/1536, 997/1088, 764/1536],
   'x_min': 0.0, 'x_max': 2500.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.124, Fig. 9-16: single-speed slow-roll-off impulse response, minimum phase',
   'peak_search': [0.0, 250.0],
 },
 'cs43198_double_slow_linear': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 125,
   # Printed p.126: double-speed slow-roll-off impulse plots, 0..600 us window.
   'plot_box': [151/1088, 503/1536, 523/1088, 764/1536],
   'x_min': 0.0, 'x_max': 600.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.126: double-speed slow-roll-off impulse response, linear phase; verify figure number against source-page audit',
   'axis_calibration_note': 'Plot frame inherited from datasheet page geometry; verify ticks and frame against page audit before accepting.',
   'peak_search': [100.0, 300.0],
 },
 'cs43198_double_slow_minphase': {
   'url': 'https://statics.cirrus.com/pubs/proDatasheet/CS43198_DS1156F2.pdf', 'kind': 'cs_pdf_blue',
   'pdf_page_index': 125,
   'plot_box': [624/1088, 503/1536, 997/1088, 764/1536],
   'x_min': 0.0, 'x_max': 600.0, 'y_min': -0.6, 'y_max': 1.2,
   'x_unit': 'us', 'y_unit': 'normalized amplitude (V)', 'colour': 'blue',
   'source': 'Cirrus Logic CS43198 datasheet DS1156F2, printed p.126: double-speed slow-roll-off impulse response, minimum phase; verify figure number against source-page audit',
   'axis_calibration_note': 'Plot frame inherited from datasheet page geometry; verify ticks and frame against page audit before accepting.',
   'peak_search': [0.0, 100.0],
 },
 # MSB figures are measured analog outputs of the complete DAC, not internal FIR taps.
 # Their Y amplitudes are normalized baseline-to-peak; volts are not inferred.
 'msb_diamond_f1': {
   'url': 'https://www.stereophile.com/images/1012MSBfig01.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box_px': [73, 10, 584, 365],
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -1.0, 'y_max': 1.0,
   'x_unit': 'ms', 'y_unit': 'peak-normalized amplitude', 'colour': 'auto_red_black',
   'output_scale': 'peak_normalized',
   'source': 'Stereophile, MSB Diamond DAC IV Measurements, Fig. 1: Filter 1 analog output impulse response, 44.1 kHz, 4 ms window',
   'axis_calibration_note': 'X-frame provisional Stereophile raster template; verify pixel-audit before accepting. Y is normalized baseline-to-peak; physical volts are intentionally not inferred.',
   'peak_search': [1000.0, 3000.0],
 },
 'msb_diamond_f3': {
   'url': 'https://www.stereophile.com/images/1012MSBfig02.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box_px': [73, 10, 584, 365],
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -1.0, 'y_max': 1.0,
   'x_unit': 'ms', 'y_unit': 'peak-normalized amplitude', 'colour': 'auto_red_black',
   'output_scale': 'peak_normalized',
   'source': 'Stereophile, MSB Diamond DAC IV Measurements, Fig. 2: Filter 3/Lanczos 3 analog output impulse response, 44.1 kHz, 4 ms window',
   'axis_calibration_note': 'X-frame provisional Stereophile raster template; verify pixel-audit before accepting. Y is normalized baseline-to-peak; physical volts are intentionally not inferred.',
   'peak_search': [1000.0, 3000.0],
 },
 'msb_diamond_f4': {
   'url': 'https://www.stereophile.com/images/1012MSBfig03.jpg', 'kind': 'red_jpg', 'expected_width': 600,
   'plot_box_px': [73, 10, 584, 365],
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -1.0, 'y_max': 1.0,
   'x_unit': 'ms', 'y_unit': 'peak-normalized amplitude', 'colour': 'auto_red_black',
   'output_scale': 'peak_normalized',
   'source': 'Stereophile, MSB Diamond DAC IV Measurements, Fig. 3: Filter 4/Minimum Phase analog output impulse response, 44.1 kHz, 4 ms window',
   'axis_calibration_note': 'X-frame provisional Stereophile raster template; verify pixel-audit before accepting. Y is normalized baseline-to-peak; physical volts are intentionally not inferred.',
   'peak_search': [1000.0, 3000.0],
 },
}

def download(url: str, path: Path) -> None:
    if url in _DOWNLOAD_FAILURES:
        raise RuntimeError(f'Fonte non raggiungibile in un tentativo precedente di questa sessione: {_DOWNLOAD_FAILURES[url]}')
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            data = response.read()
        if len(data) < 1000:
            raise RuntimeError(f'Download troppo piccolo, probabilmente pagina di errore: {url} ({len(data)} byte)')
        path.write_bytes(data)
    except Exception as exc:
        _DOWNLOAD_FAILURES[url] = f'{type(exc).__name__}: {exc}'
        raise RuntimeError(f'Impossibile acquisire la fonte {url}: {type(exc).__name__}: {exc}') from exc

def get_plot_bounds(cfg: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """Return calibrated pixel bounds; fixed raster coordinates take precedence.

    Rasterized Stereophile JPEGs can include different amounts of blank/footer canvas.
    Their calibrated chart frame must therefore not be stretched with the image height.
    PDF pages use normalized coordinates because they are rendered at a known page scale.
    """
    if 'plot_box_px' in cfg:
        x0, y0, x1, y1 = (int(v) for v in cfg['plot_box_px'])
    else:
        bx0, by0, bx1, by1 = cfg['plot_box']
        x0, y0 = int(round(bx0 * width)), int(round(by0 * height))
        x1, y1 = int(round(bx1 * width)), int(round(by1 * height))
    if not (0 <= x0 < x1 < width and 0 <= y0 < y1 < height):
        raise RuntimeError(f'Plot frame fuori raster: frame={(x0, y0, x1, y1)}, raster={(width, height)}')
    return x0, y0, x1, y1


def load_source(profile: str, cfg: dict) -> tuple[Image.Image, str]:
    if cfg['kind'] == 'red_jpg':
        path = SRC / f'{profile}.jpg'
        if not path.exists(): download(cfg['url'], path)
        with Image.open(path) as check:
            check.verify()
        with Image.open(path) as source:
            im = source.convert('RGB')
        # Exact height is not a reliable source identifier: some publisher rasters append
        # different amounts of white/footer canvas beneath the same plot. Calibrated pixel
        # frames are used for Stereophile figures; reject changed widths or frames out of bounds.
        expected_width = cfg.get('expected_width')
        if expected_width and im.width != int(expected_width):
            raise RuntimeError(f'Larghezza raster {profile} inattesa: {im.width}px; calibrazione prevista per {expected_width}px.')
        get_plot_bounds(cfg, im.width, im.height)
        return im, str(path)
    path = SRC / 'CS43198_DS1156F2.pdf'
    if not path.exists(): download(cfg['url'], path)
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # compatibility fallback for older portable environments
        except ImportError as e:
            raise RuntimeError('Manca PyMuPDF. Installare con: python -m pip install PyMuPDF') from e
    doc = fitz.open(path)
    page = doc[cfg['pdf_page_index']]
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    im = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
    doc.close()
    return im, str(path)

def connected_groups(indices: np.ndarray) -> list[np.ndarray]:
    if len(indices) == 0: return []
    splits = np.where(np.diff(indices) > 2)[0] + 1
    return [g for g in np.split(indices, splits) if len(g)]

def trace_curve(im: Image.Image, cfg: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """Return one centerline point per source-image column within the plot frame.

    The colour segmentation excludes neutral grey/black grid lines. Small gaps (<=4 px)
    are interpolated; longer missing stretches are flagged and filled by a baseline estimate.
    Peak columns are handled separately to preserve a narrow full-scale impulse.
    """
    a = np.asarray(im.convert('RGB'))
    H, W = a.shape[:2]
    x0, y0, x1, y1 = get_plot_bounds(cfg, W, H)
    crop = a[y0:y1+1, x0:x1+1, :].astype(np.int16)
    r, g, b = crop[:,:,0], crop[:,:,1], crop[:,:,2]
    trace_mask_used = cfg['colour']
    red_mask = (r > 100) & (r > g*1.35 + 18) & (r > b*1.35 + 18)
    dark_lum = (r + g + b) / 3.0
    dark_mask = (dark_lum < 95) & (np.maximum.reduce([r, g, b]) < 145)
    if cfg['colour'] == 'red':
        # Source curves are red; neutral gray/black grid lines are rejected.
        mask = red_mask
    elif cfg['colour'] == 'black':
        mask = dark_mask
    elif cfg['colour'] == 'auto_red_black':
        # Stereophile figure styling varies between articles/revisions. Prefer a clear red trace
        # when present; otherwise use near-black pixels. Neutral gray grid lines are excluded.
        if int(red_mask.sum()) >= 0.2 * max(1, int(dark_mask.sum())) and int(red_mask.sum()) >= 80:
            mask = red_mask
            trace_mask_used = 'red (auto)'
        else:
            mask = dark_mask
            trace_mask_used = 'dark (auto)'
    else:
        # Source datasheet curves are blue; reject neutral gray/black grid lines.
        mask = (b > 80) & (b > r*1.25 + 12) & (b > g*1.10 + 8)
        trace_mask_used = 'blue'
    hh, ww = mask.shape
    # Map pixel coordinates directly against the visible plot rectangle; avoids auto-grid
    # detection accidentally assigning a curve/label as an axis tick.
    x_pix = np.arange(x0, x1+1, dtype=float)
    xs = cfg['x_min'] + (x_pix-x0)/(x1-x0)*(cfg['x_max']-cfg['x_min'])
    y_pix = np.full(ww, np.nan, dtype=float)
    counts = mask.sum(axis=0).astype(int)
    local_peak_range = cfg['peak_search']
    # First extract robust per-column center points.
    for j in range(ww):
        ys = np.where(mask[:, j])[0]
        if len(ys) == 0: continue
        groups = connected_groups(ys)
        # Largest vertical connected group is most likely the actual thin curve, not noise.
        group = max(groups, key=len)
        # For regular columns the median is a robust centerline; vertical peak columns are fixed below.
        y_pix[j] = y0 + float(np.median(group))
    # Identify actual main positive peak within the expected time window. Use the best colored pixel
    # near top of plot, then preserve that extremum even if raster line thickness makes a median biased.
    time_unit = 1e-3 if cfg['x_unit'] == 'ms' else 1e-6
    t_us = xs * (1000.0 if cfg['x_unit'] == 'ms' else 1.0)
    search = (t_us >= local_peak_range[0]) & (t_us <= local_peak_range[1])
    candidate_idx = np.where(search & np.isfinite(y_pix))[0]
    if len(candidate_idx):
        peak_j = int(candidate_idx[np.argmin(y_pix[candidate_idx])])
        ycols = np.where(mask[:, peak_j])[0]
        if len(ycols): y_pix[peak_j] = y0 + float(np.min(ycols))
        # For immediately adjacent columns in the steep main lobe, keep a centroid unless there is a clear line.
    else:
        peak_j = int(np.nanargmin(y_pix)) if np.any(np.isfinite(y_pix)) else ww//2
    valid = np.isfinite(y_pix)
    if int(valid.sum()) < 50:
        raise RuntimeError(f'Tracciamento insufficiente per {cfg["source"]}: solo {int(valid.sum())} colonne. Verificare colore e riquadro.')
    # Map raster points to the declared Y scale, except shape-only profiles where
    # pixel distances are normalized baseline-to-main-peak (no unsupported volts inferred).
    normalization_baseline_pixel = None
    normalization_peak_pixel = None
    if cfg.get('output_scale') == 'peak_normalized':
        t_peak = t_us[peak_j]
        quiet = (t_us < (t_peak - 250.0)) & valid
        if quiet.sum() < 20:
            quiet = valid & (np.abs(t_us - t_peak) > 350.0)
        baseline_pixel = float(np.nanmedian(y_pix[quiet])) if quiet.sum() else float(np.nanmedian(y_pix[valid]))
        peak_pixel = float(np.nanmin(y_pix[candidate_idx])) if len(candidate_idx) else float(y_pix[peak_j])
        peak_height_px = baseline_pixel - peak_pixel
        if not np.isfinite(peak_height_px) or peak_height_px < 2.0:
            raise RuntimeError(f'Picco/baseline non separabili nel raster per {cfg["source"]}: altezza={peak_height_px!r} px.')
        normalization_baseline_pixel = baseline_pixel
        normalization_peak_pixel = peak_pixel
        y_vals = (baseline_pixel - y_pix) / peak_height_px
        baseline = 0.0
    else:
        # Y-axis conversion: top maps to y_max; bottom maps to y_min.
        y_vals = cfg['y_max'] - (y_pix-y0)/(y1-y0)*(cfg['y_max']-cfg['y_min'])
        # Estimate quiet baseline from an interval before the main event. For CS, graph baseline is 0.
        if cfg['y_unit'].startswith('normalized'):
            baseline = 0.0
        else:
            t_peak = t_us[peak_j]
            quiet = (t_us < (t_peak - 250.0)) & valid
            if quiet.sum() < 20:
                quiet = valid & (np.abs(y_vals) < 0.15 * (cfg['y_max']-cfg['y_min']))
            baseline = float(np.nanmedian(y_vals[quiet])) if quiet.sum() else 0.0
    # Fill short holes by linear interpolation. Long missing areas become baseline rather than inventing lobes.
    idx = np.arange(ww)
    valid_idx = np.where(valid)[0]
    for left, right in zip(valid_idx[:-1], valid_idx[1:]):
        gap = right-left-1
        if 0 < gap <= 4:
            y_vals[left+1:right] = np.interp(idx[left+1:right], [left,right], [y_vals[left],y_vals[right]])
            valid[left+1:right] = True
        elif gap > 4:
            y_vals[left+1:right] = baseline
    y_vals[~np.isfinite(y_vals)] = baseline
    # For a graph response curve, keep absolute plotted value for reference; residual samples in DAC plots
    # are not re-normalized to sum 16 because that would destroy the graph's voltage scaling.
    return xs, y_vals, counts, {
        'image_size_px': [W,H], 'plot_box_px': [x0,y0,x1,y1],
        'trace_columns': int(ww), 'detected_columns': int(valid.sum()),
        'normalization_baseline_pixel': normalization_baseline_pixel,
        'normalization_peak_pixel': normalization_peak_pixel,
        'main_peak_time_graph_units': float(xs[peak_j]), 'baseline_estimate_plot_units': baseline,
        'horizontal_resolution_plot_units_per_px': float((cfg['x_max']-cfg['x_min'])/(x1-x0)),
        'vertical_resolution_plot_units_per_px': float((cfg['y_max']-cfg['y_min'])/(y1-y0)),
        'axis_calibration': cfg.get('axis_calibration_note', 'linear mapping from manually specified plot-frame borders; no auto tick selection'),
        'trace_mask_used': trace_mask_used,
        'trace_method': 'colour segmentation + connected run median per column + small-gap interpolation',
        'limitations': 'raster antialiasing, curve thickness, axis-frame placement, and overprinted peak columns set digitization uncertainty'
    }

def write_csv(path: Path, rows, fields):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)

def process_profile(profile: str, cfg: dict, out_dir: Path, plots_dir: Path) -> dict:
    import matplotlib.pyplot as plt
    out_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)
    print(f'Loading and tracing: {profile}')
    im, source_file = load_source(profile, cfg)
    x, y, counts, meta = trace_curve(im, cfg)
    x_for_graph = x.copy()
    x_us = x_for_graph * (1000.0 if cfg['x_unit'] == 'ms' else 1.0)
    sort = np.argsort(x_us)
    x_us = x_us[sort]
    y = y[sort]
    counts = counts[sort]
    keep = np.r_[True, np.diff(x_us) > 0]
    x_us = x_us[keep]
    y = y[keep]
    counts = counts[keep]
    if len(x_us) < 50:
        raise RuntimeError(f'Solo {len(x_us)} punti validi dopo ordinamento/deduplicazione.')

    step_us = 1e6 / FS_OUT
    x_hi_us = np.arange(x_us[0], x_us[-1] + step_us * 0.25, step_us)
    y_hi = PchipInterpolator(x_us, y, extrapolate=False)(x_hi_us)
    y_hi = np.nan_to_num(y_hi, nan=0.0)
    # Compare only the common time domain: x_hi_us may stop one fractional step before
    # the final raster sample, and extrapolation is deliberately disabled.
    y_back = PchipInterpolator(x_hi_us, y_hi, extrapolate=False)(x_us)
    common = (x_us >= x_hi_us[0]) & (x_us <= x_hi_us[-1]) & np.isfinite(y_back) & np.isfinite(y)
    if not np.any(common):
        raise RuntimeError('Nessun punto nel dominio comune fra traccia e interpolante.')
    # This round-trip metric only quantifies interpolation of extracted pixels, not hardware fit.
    err = y_back[common] - y[common]
    rmse = float(np.sqrt(np.mean(err**2)))
    mae = float(np.mean(np.abs(err)))
    peak_err = float(np.max(np.abs(err)))
    compared_samples = int(np.count_nonzero(common))

    graph_x = x_for_graph[sort][keep]
    source_px_path = out_dir / f'{profile}_digitized_source_pixels.csv'
    write_csv(source_px_path, [
        {'x_graph_unit': f'{xx:.12g}', 'time_us': f'{tt:.9f}', 'value_plot_units': f'{yy:.12g}',
         'source_pixel_count': int(cc), 'source_figure': cfg['source']}
        for xx, tt, yy, cc in zip(graph_x, x_us, y, counts)
    ], ['x_graph_unit', 'time_us', 'value_plot_units', 'source_pixel_count', 'source_figure'])

    hi_path = out_dir / f'{profile}_resampled_{FS_OUT}Hz.csv'
    write_csv(hi_path, [
        {'sample_index': i, 'time_us': f'{tt:.9f}', 'value_plot_units': f'{vv:.15g}',
         'sample_rate_hz': FS_OUT, 'source_figure': cfg['source'],
         'note': 'Resampled curve extracted from published figure; not original manufacturer FIR coefficients.'}
        for i, (tt, vv) in enumerate(zip(x_hi_us, y_hi))
    ], ['sample_index', 'time_us', 'value_plot_units', 'sample_rate_hz', 'source_figure', 'note'])

    # Visual audit: overlay extracted points on the original raster.
    arr = np.asarray(im.convert('RGB'))
    fig, ax = plt.subplots(figsize=(11, 6.5))
    ax.imshow(arr)
    H, W = arr.shape[:2]
    x0, y0, x1, y1 = get_plot_bounds(cfg, W, H)
    x_plot_pix = np.linspace(x0, x1, len(x))
    if cfg.get('output_scale') == 'peak_normalized' and 'normalization_baseline_pixel' in meta:
        base_px = meta['normalization_baseline_pixel']
        peak_px = meta['normalization_peak_pixel']
        y_plot_pix = base_px - y * (base_px - peak_px)
    else:
        y_plot_pix = y0 + (cfg['y_max'] - y) / (cfg['y_max'] - cfg['y_min']) * (y1 - y0)
    ax.scatter(x_plot_pix, y_plot_pix, s=5, c='lime', edgecolors='none', alpha=.9, label='traccia estratta')
    ax.set_xlim(max(0, x0-3), min(W-1, x1+3))
    ax.set_ylim(min(H-1, y1+3), max(0, y0-3))
    ax.set_axis_off()
    ax.set_title(f'{profile}: audit pixel (richiede revisione visiva)')
    ax.legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(plots_dir / f'{profile}_pixel_audit.png', dpi=180)
    plt.close(fig)

    fig, axs = plt.subplots(2, 1, figsize=(11, 7), constrained_layout=True)
    axs[0].plot(x_us, y, '.', ms=2.5, label='punti digitalizzati (raster)')
    axs[0].plot(x_hi_us, y_hi, '-', lw=1.0, label=f'interpolante PCHIP a {FS_OUT/1000:.1f} kHz')
    axs[0].set_title(cfg['source'])
    axs[0].set_xlabel('Tempo (µs)'); axs[0].set_ylabel(cfg['y_unit'])
    axs[0].grid(alpha=.25); axs[0].legend(fontsize=8)
    peak_us = float(meta['main_peak_time_graph_units'] * (1000 if cfg['x_unit'] == 'ms' else 1))
    span = 350 if cfg['x_unit'] == 'ms' else 300
    axs[1].plot(x_us, y, '.', ms=3, label='punti digitalizzati')
    axs[1].plot(x_hi_us, y_hi, '-', lw=1.0, label='interpolante PCHIP')
    axs[1].set_xlim(max(x_us[0], peak_us-span), min(x_us[-1], peak_us+span))
    axs[1].set_xlabel('Tempo (µs)'); axs[1].set_ylabel(cfg['y_unit'])
    axs[1].grid(alpha=.25); axs[1].legend(fontsize=8)
    fig.savefig(plots_dir / f'{profile}_reference_vs_reconstruction.png', dpi=180)
    plt.close(fig)

    pix_resolution_y = None if cfg.get('output_scale') == 'peak_normalized' else float((cfg['y_max']-cfg['y_min'])/(y1-y0))
    source_domain = 'digital-filter response figure' if profile.startswith('cs43198') else 'measured analog output of complete DAC'
    needs_audit = True
    status = 'PENDING_VISUAL_AUDIT_NOT_HARDWARE_VALIDATION'
    row = {
        'profile_id': profile,
        'source_url': cfg['url'],
        'source_figure': cfg['source'],
        'source_image_file': source_file,
        'trace_point_count': int(len(x_us)),
        'interpolation_comparison_sample_count': compared_samples,
        'resampled_sample_count_705600Hz': int(len(x_hi_us)),
        'sample_rate_hz': FS_OUT,
        'reference_to_reconstruction_interpolation_rmse': rmse,
        'reference_to_reconstruction_interpolation_mae': mae,
        'reference_to_reconstruction_interpolation_peak_error': peak_err,
        'vertical_plot_resolution_per_source_pixel': pix_resolution_y,
        'source_curve_domain': source_domain,
        'status': status,
        'amplitude_representation': 'peak-normalized shape-only; Y pixels not interpreted as physical volts' if cfg.get('output_scale') == 'peak_normalized' else 'source graph Y-axis calibration used',
        'visual_audit_required': needs_audit,
        **meta,
    }
    print(f'  points={len(x_us)}; interpolation round-trip RMSE={rmse:.3g} (not hardware-fit error)')
    return row


def main():
    import matplotlib
    matplotlib.use('Agg')
    global OUT, COEFF, PLOTS
    from datetime import datetime
    run_id = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    OUT = ROOT / 'runs' / run_id
    COEFF = OUT / 'coefficients'
    PLOTS = OUT / 'plots'
    for folder in (SRC, OUT, COEFF, PLOTS):
        folder.mkdir(parents=True, exist_ok=True)

    summary = []
    failures = []
    for profile, cfg in FIGS.items():
        try:
            summary.append(process_profile(profile, cfg, OUT, PLOTS))
        except Exception as exc:
            message = f'{type(exc).__name__}: {exc}'
            failures.append({'profile_id': profile, 'source_url': cfg.get('url', ''), 'status': 'NOT_PROCESSED', 'error': message})
            print(f'  BLOCKED {profile}: {message}')

    summary_json = OUT / 'pixel_digitization_summary.json'
    summary_csv = OUT / 'pixel_digitization_summary.csv'
    with summary_json.open('w', encoding='utf-8') as f:
        json.dump({'run_id': run_id, 'profiles_configured': len(FIGS), 'profiles_processed': len(summary), 'profiles_blocked': len(failures), 'results': summary, 'failures': failures, 'interpretation_limit': 'round-trip metrics quantify interpolation of extracted raster points only; visual inspection is mandatory; analog-output curves are not internal DAC FIR taps'}, f, indent=2, ensure_ascii=False, allow_nan=False)
    fields = list(summary[0].keys()) if summary else ['profile_id', 'source_url', 'status', 'error']
    write_csv(summary_csv, summary if summary else failures, fields)
    with (OUT / 'pixel_digitization_failures.json').open('w', encoding='utf-8') as f:
        json.dump(failures, f, indent=2, ensure_ascii=False)
    print(f'\nRun {run_id}: {len(summary)}/{len(FIGS)} profiles traced; {len(failures)} blocked.')
    print('Audit overlays:', PLOTS)
    print('Important: inspect all *_pixel_audit.png files. Interpolation metrics are not curve-fit-to-hardware metrics.')
    if failures:
        print('Profiles not processed are listed in pixel_digitization_failures.json; previous and successful files were preserved.')
    # A fully blocked run must not be reported by Windows batch wrappers as a success.
    return 2 if not summary else 0


if __name__ == '__main__':
    raise SystemExit(main())

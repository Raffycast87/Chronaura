#!/usr/bin/env python3
"""AURORA dCS F1 isolated pilot, v2: local raster trace and 705.6 kHz resampling.

Uses the local image in data_sources/pilot_dcs_f1_source/; performs no network download.
The dCS figure is a measured analog-output response, NOT the manufacturer's internal FIR taps.
This script is restricted to dCS Vivaldi Apex F1 and keeps the original AURORA kernels untouched.
"""
from __future__ import annotations
import csv, json, math, os, sys
from datetime import datetime
from pathlib import Path

if sys.version_info < (3, 10):
    raise SystemExit('Serve Python 3.10 o successivo.')

try:
    import numpy as np
    import scipy
    import PIL
    from PIL import Image
    import matplotlib
    from scipy.interpolate import PchipInterpolator
except ImportError as exc:
    raise SystemExit(f'Dipendenza Python mancante: {exc}. Nessun pacchetto è stato installato.')

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'data_sources' / 'pilot_dcs_f1_source'
SOURCE_IMAGE = SRC / 'dcs_vivaldi_f1_output.jpg'
RUNS_ROOT = ROOT / 'runs' / 'dcs_f1_pilot'
FS_IN = 44_100
L = 16
FS_OUT = FS_IN * L

# Plot boxes are normalized to each source image/page. Axis bounds were read from the
# published raster/page frame, not inferred from the detected coloured line.
# x_min/max and y_min/max are the values printed on the figure axes.
FIGS = {
 'chord_dave_output': {
   'url': 'https://www.stereophile.com/images/617Davefig01.jpg', 'kind': 'red_jpg',
   'plot_box': [73/600, 10/400, 584/600, 365/400],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -4.0, 'y_max': 12.0,
   'x_unit': 'ms', 'y_unit': 'V', 'colour': 'red',
   'source': 'Stereophile, Chord DAVE Measurements, Fig. 1: analog output impulse response, 44.1 kHz, 4 ms window',
   'peak_search': [2000.0, 3000.0],
 },
 'dcs_vivaldi_f1_output': {
   'url': 'https://stereophile.com/images/323-dcsvapexfig01.jpg', 'kind': 'red_jpg',
   'plot_box': [79/600, 11/428, 583/600, 391/428],
   'x_min': 0.0, 'x_max': 4.0, 'y_min': -3.0, 'y_max': 9.0,
   'x_unit': 'ms', 'y_unit': 'V', 'colour': 'red',
   'source': 'Stereophile, dCS Vivaldi Apex Measurements, Fig. 1: F1 analog output impulse response, 44.1 kHz, 4 ms window',
   'peak_search': [2000.0, 2800.0],
 },
 'dcs_vivaldi_f5_output': {
   'url': 'https://stereophile.com/images/323-dcsvapexfig02.jpg', 'kind': 'red_jpg',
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
}

# Pilota isolato: processa esclusivamente dCS Vivaldi F1.
FIGS = {'dcs_vivaldi_f1_output': FIGS['dcs_vivaldi_f1_output']}

def load_source(profile: str, cfg: dict) -> tuple[Image.Image, str]:
    if profile != 'dcs_vivaldi_f1_output':
        raise RuntimeError(f'Profilo non consentito nel pilota: {profile}')
    if not SOURCE_IMAGE.is_file():
        raise FileNotFoundError(f'Figura F1 locale mancante: {SOURCE_IMAGE}. Non verrà scaricata.')
    if SOURCE_IMAGE.stat().st_size == 0:
        raise RuntimeError(f'Figura F1 vuota: {SOURCE_IMAGE}')
    with Image.open(SOURCE_IMAGE) as check:
        check.verify()
    with Image.open(SOURCE_IMAGE) as source:
        im = source.convert('RGB')
    if im.size != (600, 428):
        raise RuntimeError(f'Calibrazione F1 v2 valida solo per l’immagine originale 600x428; trovata {im.size}.')
    return im, str(SOURCE_IMAGE)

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
    bx0, by0, bx1, by1 = cfg['plot_box']
    x0 = int(round(bx0 * W)); x1 = int(round(bx1 * W))
    y0 = int(round(by0 * H)); y1 = int(round(by1 * H))
    x0 = max(0, min(W-2, x0)); x1 = max(x0+1, min(W-1, x1))
    y0 = max(0, min(H-2, y0)); y1 = max(y0+1, min(H-1, y1))
    crop = a[y0:y1+1, x0:x1+1, :].astype(np.int16)
    r, g, b = crop[:,:,0], crop[:,:,1], crop[:,:,2]
    if cfg['colour'] == 'red':
        # Source curves are red; neutral gray grid lines have R≈G≈B and are rejected.
        mask = (r > 100) & (r > g*1.35 + 18) & (r > b*1.35 + 18)
    else:
        # Source datasheet curves are blue; reject neutral gray grid/axis strokes.
        mask = (b > 80) & (b > r*1.25 + 12) & (b > g*1.10 + 8)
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
    # Map image pixel y to graph values: top maps to y_max; bottom maps to y_min.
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
        'main_peak_time_graph_units': float(xs[peak_j]), 'baseline_estimate_plot_units': baseline,
        'horizontal_resolution_plot_units_per_px': float((cfg['x_max']-cfg['x_min'])/(x1-x0)),
        'vertical_resolution_plot_units_per_px': float((cfg['y_max']-cfg['y_min'])/(y1-y0)),
        'axis_calibration': 'F1 image 600x428 verified; x=0 and x=4 ms calibrated to visible plot-frame/tick centers at px 79 and 583; y frame manually set to px 11..391',
        'trace_method': 'colour segmentation + connected run median per column + small-gap interpolation',
        'limitations': 'raster antialiasing, curve thickness, axis-frame placement, and overprinted peak columns set digitization uncertainty'
    }

def write_csv(path: Path, rows, fields):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)

def main():
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    print(f'Python {sys.version.split()[0]} | NumPy {np.__version__} | SciPy {scipy.__version__} | Pillow {PIL.__version__} | Matplotlib {matplotlib.__version__}')
    if tuple(FIGS) != ('dcs_vivaldi_f1_output',):
        raise RuntimeError('La configurazione deve contenere esclusivamente dCS Vivaldi F1.')
    # Fail before creating an output run if the required local source is absent or invalid.
    im, source_file = load_source('dcs_vivaldi_f1_output', FIGS['dcs_vivaldi_f1_output'])
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    run_stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    run_dir = RUNS_ROOT / run_stamp
    suffix = 1
    while True:
        try:
            run_dir.mkdir(exist_ok=False)
            break
        except FileExistsError:
            run_dir = RUNS_ROOT / f'{run_stamp}_{suffix:02d}'
            suffix += 1
    out = run_dir
    plots = run_dir / 'plots'
    plots.mkdir()
    summary=[]
    for profile, cfg in FIGS.items():
        print(f'Loading and tracing: {profile}')
        x, y, counts, meta = trace_curve(im, cfg)
        # V2 uses the actual F1 plot span x=79..583 px (left/right time-axis limits), not x=73..584.
        x_for_time = x.copy()
        if cfg['x_unit'] == 'ms': t_us = x_for_time*1000.0
        else: t_us = x_for_time.copy()
        sort = np.argsort(t_us)
        t_us = t_us[sort]; y = y[sort]; counts = counts[sort]
        # Force strictly increasing time; the trace is one value per source column.
        keep = np.r_[True, np.diff(t_us) > 0]
        t_us = t_us[keep]; y = y[keep]; counts = counts[keep]
        step_us = 1e6 / FS_OUT
        t_hi = np.arange(t_us[0], t_us[-1] + step_us*0.25, step_us)
        y_hi = PchipInterpolator(t_us, y, extrapolate=False)(t_hi)
        if not np.all(np.isfinite(y_hi)):
            raise RuntimeError('Il ricampionamento contiene NaN o valori non finiti.')
        # Reconstruction quality is intentionally measured only against extracted source pixels,
        # not against the unknown continuous or physical response.
        y_back = PchipInterpolator(t_hi, y_hi, extrapolate=False)(t_us)
        common = (t_us >= max(t_us[0], t_hi[0])) & (t_us <= min(t_us[-1], t_hi[-1]))
        valid = common & np.isfinite(y_back) & np.isfinite(y)
        if not np.any(valid):
            raise RuntimeError('Nessun campione valido nell’intervallo temporale comune per il confronto.')
        err = y_back[valid] - y[valid]
        rmse = float(np.sqrt(np.mean(err**2)))
        mae = float(np.mean(np.abs(err)))
        peak_err = float(np.max(np.abs(err)))
        compared_samples = int(np.count_nonzero(valid))
        if not all(math.isfinite(v) for v in (rmse, mae, peak_err)):
            raise RuntimeError('Una o più metriche d’errore non sono finite.')
        if not all(np.all(np.isfinite(v)) for v in (t_us, y, t_hi, y_hi)):
            raise RuntimeError('La curva contiene valori numerici non finiti.')
        source_px_path = out / f'{profile}_digitized_source_pixels.csv'
        write_csv(source_px_path, [
            {'time_graph_unit': f'{xx:.12g}', 'time_us': f'{tt:.9f}', 'value_plot_units': f'{yy:.12g}',
             'source_pixel_count': int(cc), 'source_figure': cfg['source']}
            for xx,tt,yy,cc in zip(x_for_time[sort][keep], t_us, y, counts)
        ], ['time_graph_unit','time_us','value_plot_units','source_pixel_count','source_figure'])
        hi_path = out / f'{profile}_resampled_{FS_OUT}Hz.csv'
        write_csv(hi_path, [
            {'sample_index': i, 'time_us': f'{tt:.9f}', 'value_plot_units': f'{vv:.15g}',
             'sample_rate_hz': FS_OUT, 'source_figure': cfg['source'],
             'note': 'resampled published plotted response; not original internal DAC FIR coefficients'}
            for i,(tt,vv) in enumerate(zip(t_hi,y_hi))
        ], ['sample_index','time_us','value_plot_units','sample_rate_hz','source_figure','note'])
        # Source-image audit: mark each detected centerline point in the rendered original.
        arr=np.asarray(im.convert('RGB'))
        fig,ax=plt.subplots(figsize=(11,6.5))
        ax.imshow(arr)
        bx0,by0,bx1,by1=cfg['plot_box']; H,W=arr.shape[:2]
        x0=int(round(bx0*W)); x1=int(round(bx1*W)); y0=int(round(by0*H)); y1=int(round(by1*H))
        x_plot_pix=np.linspace(x0,x1,len(x))
        # Convert values back to source image y pixel locations.
        y_plot_pix=y0+(cfg['y_max']-y)/(cfg['y_max']-cfg['y_min'])*(y1-y0)
        ax.scatter(x_plot_pix,y_plot_pix,s=5,c='lime',edgecolors='none',alpha=.9,label='trace estratta')
        ax.set_xlim(max(0,x0-3),min(W-1,x1+3)); ax.set_ylim(min(H-1,y1+3),max(0,y0-3)); ax.set_axis_off()
        ax.set_title(f'{profile}: audit del tracciamento pixel')
        ax.legend(loc='lower right')
        fig.tight_layout(); fig.savefig(plots/f'{profile}_pixel_audit.png',dpi=180); plt.close(fig)
        # Reference-vs-reconstruction, full curve + central-lobe zoom.
        fig,axs=plt.subplots(2,1,figsize=(11,7),constrained_layout=True)
        axs[0].plot(t_us, y, '.', ms=2.5, label='riferimento digitalizzato (1 punto/colonna pixel)')
        axs[0].plot(t_hi, y_hi, '-', lw=1.0, label=f'interpolante ricostruito a {FS_OUT/1000:.1f} kHz')
        axs[0].set_title(cfg['source']); axs[0].set_xlabel('Tempo (µs)'); axs[0].set_ylabel(cfg['y_unit']); axs[0].grid(alpha=.25); axs[0].legend(fontsize=8)
        peak_us=float(meta['main_peak_time_graph_units']*(1000 if cfg['x_unit']=='ms' else 1))
        zoom=(min(peak_us-250,t_us[0]),max(peak_us+300,t_us[-1]))
        if cfg['x_unit']=='ms': span=350
        else: span=300
        axs[1].plot(t_us,y,'.',ms=3,label='riferimento digitalizzato')
        axs[1].plot(t_hi,y_hi,'-',lw=1.0,label='ricostruzione interpolata')
        axs[1].set_xlim(max(t_us[0],peak_us-span),min(t_us[-1],peak_us+span))
        axs[1].set_xlabel('Tempo (µs)'); axs[1].set_ylabel(cfg['y_unit']); axs[1].grid(alpha=.25); axs[1].legend(fontsize=8)
        fig.savefig(plots/f'{profile}_reference_vs_reconstruction.png',dpi=180); plt.close(fig)
        pix_resolution_y=float((cfg['y_max']-cfg['y_min'])/(y1-y0))
        summary.append({
          'profile_id': profile, 'source_url': cfg['url'], 'source_figure': cfg['source'],
          'source_image_file': source_file, 'trace_point_count': int(len(t_us)),
          'resampled_sample_count_705600Hz': int(len(t_hi)), 'sample_rate_hz': FS_OUT,
          'reference_to_reconstruction_interpolation_rmse': rmse,
          'reference_to_reconstruction_interpolation_mae': mae,
          'reference_to_reconstruction_interpolation_peak_error': peak_err,
          'interpolation_comparison_sample_count': compared_samples,
          'vertical_plot_resolution_per_source_pixel': pix_resolution_y,
          'source_curve_domain': 'digital/filter response plot' if profile.startswith('cs43198') else 'measured analog output of complete DAC',
          'status': 'pixel-traced plot and resampled curve; not original manufacturer coefficients; not validated against physical hardware',
          **meta
        })
        print(f'  points={len(t_us)}; RMS interpolation error={rmse:.3g} {cfg["y_unit"]}/axis unit; Y resolution≈{pix_resolution_y:.4g} {cfg["y_unit"]}/pixel')
    summary_json = out/'pixel_digitization_summary.json'
    summary_csv = out/'pixel_digitization_summary.csv'
    with open(summary_json,'w',encoding='utf-8') as f: json.dump(summary,f,indent=2,ensure_ascii=False,allow_nan=False)
    write_csv(summary_csv, summary, list(summary[0].keys()))
    pngs = [plots/f'{profile}_pixel_audit.png', plots/f'{profile}_reference_vs_reconstruction.png']
    for png in pngs:
        if not png.is_file() or png.stat().st_size == 0:
            raise RuntimeError(f'PNG mancante o vuoto: {png}')
        with Image.open(png) as check:
            check.verify()
            if check.format != 'PNG' or check.width < 2 or check.height < 2:
                raise RuntimeError(f'PNG non valido: {png}')
    for csv_path, fields in (
        (source_px_path, ('time_graph_unit', 'time_us', 'value_plot_units', 'source_pixel_count')),
        (hi_path, ('sample_index', 'time_us', 'value_plot_units', 'sample_rate_hz')),
        (summary_csv, ('trace_point_count', 'resampled_sample_count_705600Hz', 'sample_rate_hz',
                       'reference_to_reconstruction_interpolation_rmse',
                       'reference_to_reconstruction_interpolation_mae',
                       'reference_to_reconstruction_interpolation_peak_error',
                       'interpolation_comparison_sample_count',
                       'vertical_plot_resolution_per_source_pixel')),
    ):
        if not csv_path.is_file() or csv_path.stat().st_size == 0:
            raise RuntimeError(f'CSV mancante o vuoto: {csv_path}')
        with csv_path.open(newline='', encoding='utf-8') as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            raise RuntimeError(f'CSV senza righe dati: {csv_path}')
        for row_number, row in enumerate(rows, start=2):
            for field in fields:
                try:
                    value = float(row[field])
                except (KeyError, TypeError, ValueError) as exc:
                    raise RuntimeError(f'Valore numerico non valido in {csv_path}, riga {row_number}, campo {field}.') from exc
                if not math.isfinite(value):
                    raise RuntimeError(f'Valore non finito in {csv_path}, riga {row_number}, campo {field}.')
    if not summary_json.is_file() or summary_json.stat().st_size == 0:
        raise RuntimeError(f'JSON riepilogo mancante o vuoto: {summary_json}')
    with summary_json.open(encoding='utf-8') as handle:
        summary_data = json.load(handle)
    recorded_errors = summary_data[0]
    for field in ('reference_to_reconstruction_interpolation_rmse',
                  'reference_to_reconstruction_interpolation_mae',
                  'reference_to_reconstruction_interpolation_peak_error'):
        if not math.isfinite(float(recorded_errors[field])):
            raise RuntimeError(f'Metrica non finita nel riepilogo: {field}')
    print(f'\nFinito. Campioni confrontati: {compared_samples}. Output: {run_dir}')
    print('Important: error shown is interpolation error vs extracted pixels, not hardware emulation error.')
    for png in pngs:
        os.startfile(str(png))

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'ERRORE: {exc}', file=sys.stderr)
        raise SystemExit(1)

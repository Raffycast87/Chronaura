#!/usr/bin/env python3
"""Offline, no-hardware measurements for DSP-02 (FIR CAF 2x) and DSD modulator
mathematical equivalence (feedback.05 / multistage final stage).

CAF measures use the same methodology as the existing catalog entries
(FFT 2^20 stopband, energy-centroid delay, exact-model step response, L1 bound).
Modulator simulation is a scalar reference using the exact coefficients from
dsp-evolution/src/dsd_modulators_stereo_sse2.hpp (EFB5 b/a) and the cascaded
first-order sections of dsd_multistage32.hpp ((1-z^-1)/(1-0.92 z^-1))^k.
This measures mathematical equivalence in the audio band and an analytic
ops/clock model; it is NOT a realtime benchmark (that stays VM42 evidence).
"""
import struct, hashlib, json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FILT = ROOT / 'dsp-evolution' / 'filters'


def read_caf(path):
    b = Path(path).read_bytes()
    assert b[:4] == b'CAF1'
    v, L, T, fs, ph, _ = struct.unpack('<6I', b[4:28])
    P = np.frombuffer(b[28:], dtype='<f8').reshape(L, T)
    return P, L, T, fs, ph, b


def measure_caf(path):
    P, L, T, fs, ph, raw = read_caf(path)
    h = P.T.reshape(-1)
    fs_out = fs * L
    N = 1 << 20
    H = np.fft.rfft(h, N); f = np.fft.rfftfreq(N, 1.0 / fs_out)
    db = 20 * np.log10(np.abs(H) / L + 1e-30)
    pb = f <= 20000.0; sb = f >= fs - 20000.0
    e = h ** 2; idx = np.arange(len(h))
    delay_ms = float((e * idx).sum() / e.sum() / fs_out * 1e3)
    # Exact-model step at fs_in, upsampled by zero-stuffing. h already sums to L
    # (interpolator gain), so no extra division. Split around the group delay so
    # pre/post ringing are measured against the settled level on each side.
    x = np.zeros(16384); x[8192:] = 1.0
    xi = np.zeros(len(x) * L); xi[::L] = x
    y = np.convolve(xi, h)[:len(xi)]
    gd = (len(h) - 1) // 2 if ph == 0 else int(np.argmax(np.abs(h)))
    edge = 8192 * L + gd
    pre, post = y[:edge], y[edge:]

    def dbmin(a):
        m = float(np.max(np.abs(a))) if len(a) else 0.0
        return round(float(20 * np.log10(m)), 1) if m > 0 else -600.0

    return {
        'sha256': hashlib.sha256(raw).hexdigest(), 'size': len(raw),
        'oversampling': L, 'taps_per_phase': T, 'total_taps': int(L * T),
        'phase_code': ph, 'fs_in': fs, 'fs_out': fs_out,
        'delay_ms': round(delay_ms, 3),
        'stopband_peak_db': round(float(db[sb].max()), 1),
        'stopband_from_hz': float(fs - 20000.0),
        'ripple_db_0_20k': round(float(db[pb].max() - db[pb].min()), 5),
        'gain_at_20k_db': round(float(db[np.argmin(abs(f - 20000.0))]), 4),
        'l1_bound_db': round(float(20 * np.log10(np.sum(np.abs(h)) / L)), 2),
        'step_overshoot_pct': round(float(100 * (post.max() - 1.0)), 1),
        'step_pre_ringing_db': dbmin(pre) if ph == 0 else -600.0,
        'step_post_ringing_db': dbmin(post - 1.0),
        'per_phase_dc_min': float(P.sum(axis=1).min()),
        'per_phase_dc_max': float(P.sum(axis=1).max()),
    }


# ---------- Modulators: scalar reference, exact C++ coefficients ----------
B5 = [1.0, -4.9998597465683652, 9.9995792435617084, -9.9995792435617084, 4.9998597465683652, -1.0]
A5 = [1.0, -4.7395446185462111, 8.9738015082481013, -8.4828078447222151, 4.0024169285998035, -0.75386468061206235]
DYN_FAST = ([1.0, -4.99985693346704, 9.9995708044108351, -9.9995708044108351, 4.99985693346704, -1.0],
            [1.0, -3.8580767492018326, 5.973345706534575, -4.6946828562321334, 1.9072633307855562, -0.32778950091113751])
TEMP_FAST = ([1.0, -6.9996297443894528, 20.998148767572857, -34.996297580769429, 34.996297580769436, -20.998148767572854, 6.9996297443894528, -0.99999999999999989],
             [1.0, -5.8265523700572039, 14.593096682494281, -20.387421065433966, 17.181269152844891, -8.7482919863503632, 2.4965523589216616, -0.30863643639375604])


class IirEFB:
    """Exact mirror of IirErrorFeedback<N> DF2T in-place update."""

    def __init__(self, b, a):
        self.n = len(b) - 1
        self.p = [b[i] - a[i] for i in range(len(b))]
        self.a = list(a); self.z = [0.0] * (self.n + 1)

    def output(self):
        return self.z[0]

    def update(self, e, w):
        for i in range(self.n):
            self.z[i] = self.z[i + 1] + self.p[i + 1] * e - self.a[i + 1] * w
        self.z[self.n] = 0.0


def run_efb(x, b, a):
    core = IirEFB(b, a)
    out = np.empty(len(x)); maxs = 0.0
    for i, xi in enumerate(x):
        w = core.output(); v = xi + w
        q = 1.0 if v >= 0 else -1.0
        core.update(q - v, w)
        out[i] = q; maxs = max(maxs, max(abs(s) for s in core.z))
    return out, maxs


def run_sections(x, k, pole=0.92):
    """((1-z^-1)/(1-pole z^-1))^k cascade, exact final-stage form of dsd_multistage32.hpp."""
    xs = [0.0] * k; ys = [0.0] * k
    out = np.empty(len(x))
    for i, xi in enumerate(x):
        m = [-xs[j] + pole * ys[j] for j in range(k)]
        v = xi + sum(m)
        q = 1.0 if v >= 0 else -1.0
        e = q - v
        out[i] = q
        stage = e
        for j in range(k):
            o = stage + m[j]; xs[j] = stage; ys[j] = o; stage = o
    return out


def sdm_ntf_mag(b, a, f, fs):
    w = 2 * np.pi * float(f) / fs
    zinv = np.exp(-1j * w)
    B = sum(b[k] * zinv ** k for k in range(len(b)))
    A = sum(a[k] * zinv ** k for k in range(len(a)))
    return float(np.abs((B - A) / A))


def inband_snr_db(q, x, fs_mod, fmax=20000.0, skip=4096):
    q = q[skip:]; x = x[skip:]
    N = len(x)
    X = np.fft.rfft(x); Q = np.fft.rfft(q)
    f = np.fft.rfftfreq(N, 1.0 / fs_mod)
    m = f <= fmax
    sig = np.sum(np.abs(X[m]) ** 2); err = np.sum(np.abs(Q[m] - X[m]) ** 2)
    return float(10 * np.log10(sig / max(err, 1e-300)))
def modulator_report():
    fs_mod = 11289600.0
    N = 1 << 18
    res = {}
    # NOTE: for EFB the transfer function is Q/X = 1 + (B-A)/A * (stuff); the
    # in-band error metric that discriminates profiles is the simulated in-band
    # SNR below, plus |NTF| of the *equivalent* noise-shaping polynomial
    # NTF(z)=(B(z)-A(z))/A(z) evaluated far from DC (it tends to ~0 dB near DC
    # for all three EFB profiles, which is itself the equivalence statement).
    for f in (1000.0, 10000.0, 20000.0, 200000.0):
        res[f'ntf_fb5_{f:g}Hz_db'] = round(float(20 * np.log10(sdm_ntf_mag(B5, A5, f, fs_mod))), 1)
        res[f'ntf_dynfast_{f:g}Hz_db'] = round(float(20 * np.log10(sdm_ntf_mag(DYN_FAST[0], DYN_FAST[1], f, fs_mod))), 1)
        res[f'ntf_tempfast_{f:g}Hz_db'] = round(float(20 * np.log10(sdm_ntf_mag(TEMP_FAST[0], TEMP_FAST[1], f, fs_mod))), 1)
    for k in (3, 5, 6):
        for f in (1000.0, 20000.0):
            w = 2 * np.pi * f / fs_mod; zinv = np.exp(-1j * w)
            mag = abs(((1 - zinv) / (1 - 0.92 * zinv)) ** k)
            res[f'ntf_sec{k}_{f:g}Hz_db'] = round(float(20 * np.log10(mag)), 1)
    for fin, amp in ((1000.0, 0.5), (10000.0, 0.5), (1000.0, 0.05)):
        t = np.arange(N) / fs_mod
        x = amp * np.sin(2 * np.pi * fin * t)
        q5, ms5 = run_efb(x, B5, A5)
        qd, msd = run_efb(x, DYN_FAST[0], DYN_FAST[1])
        qt, mst = run_efb(x, TEMP_FAST[0], TEMP_FAST[1])
        q6 = run_sections(x, 6); q3 = run_sections(x, 3)
        key = f'{fin:g}Hz@{amp}'
        res[f'{key}_EFB5_snr_db'] = round(inband_snr_db(q5, x, fs_mod), 1)
        res[f'{key}_EFB5_maxstate'] = round(ms5, 2)
        res[f'{key}_DYNFAST_snr_db'] = round(inband_snr_db(qd, x, fs_mod), 1)
        res[f'{key}_DYNFAST_maxstate'] = round(msd, 2)
        res[f'{key}_TEMPFAST_snr_db'] = round(inband_snr_db(qt, x, fs_mod), 1)
        res[f'{key}_TEMPFAST_maxstate'] = round(mst, 2)
        res[f'{key}_SEC6_snr_db'] = round(inband_snr_db(q6, x, fs_mod), 1)
        res[f'{key}_SEC3_snr_db'] = round(inband_snr_db(q3, x, fs_mod), 1)
        res[f'{key}_bitdiff_EFB5_SEC6_pct'] = round(float(100 * np.mean(q5 != q6)), 2)
    res['notes'] = ('TEMPFAST standalone diverges to inf at 0.5 FS (expected: the fast branch is only stable '
                    'inside AdaptiveBlend1Bit with the safe branch, envelope lambda and reset logic; '
                    'at 0.05 FS it is stable with maxstate 21.3). EFB NTF=(B-A)/A is ~0 dB in-band for all '
                    'EFB profiles; discrimination is by simulated in-band SNR and max state, not by NTF dB.')
    res['ops_model'] = {
        'EFB5': '5 stages x (2 mul + 2 add) + quantizer ~ 21 flop/clk/ch',
        'adaptive_dyn_temp': 'fast+safe EFB branches + envelope/peak cascades + blend ~ 2x EFB5 + ~30 flop/clk/ch',
        'SECk_final': 'k*(1 mul + 2 add) + sum; k=6 ~ 24 flop/clk/ch',
        'Multistage32_full': 'MASH A+B + cancel + 3 biquads + SEC6 ~ 55-65 flop/clk/ch',
        'vm42_rt_factor_705600': {'feedback': 0.784, 'ref': 0.896, 'multistage': 1.689, 'dynamic': 2.504, 'temporal': 2.734},
    }
    return res


if __name__ == '__main__':
    for name in ('x2_lin_1024.caf', 'x2_min_1024.caf'):
        print(name, json.dumps(measure_caf(FILT / name)))
    print('MODULATORS', json.dumps(modulator_report(), indent=1))

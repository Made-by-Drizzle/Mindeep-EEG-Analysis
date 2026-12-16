"""实测设备读取、Mindeep 论文预处理与频谱计算。"""
import numpy as np
import pywt
from scipy.signal import butter, filtfilt, iirnotch, sosfiltfilt, welch

# Mindeep (Sensors 2022, 22, 1898) 3.7 节的五个频带
BANDS = [('δ 波', .5, 4), ('θ 波', 4, 8), ('α 波', 8, 13), ('β 波', 13, 30), ('γ 波', 30, 45)]


class MissingData(ValueError):
    """采样点不足。"""


def read_recording(path,cfg):
    scale=adc_uv_scale(cfg)
    metadata={}
    with path.open(encoding='utf-8-sig') as file:
        for row in file:
            if row.startswith('#'):
                key, sep, value=row[1:].strip().partition('=')
                if sep:
                    metadata[key]=value
            elif row.strip():
                headers=row.strip().split(',')
                break
        else:
            raise ValueError(f'{path.name} 无表头')
        a=np.loadtxt(file,delimiter=',',dtype=np.int64,ndmin=2)
    labels=[name.removesuffix('_raw').upper() for name in headers[1:]]
    if headers[0]!='timestamp_ms' or any(not x.endswith('_raw') for x in headers[1:]) or len(labels)!=a.shape[1]-1:
        raise ValueError(f'{path.name} 不是支持的 timestamp_ms/chN_raw 格式')
    fs=float(metadata['SampleRate'])
    if not np.allclose(np.diff(a[:,0]),1000/fs,atol=.01,rtol=0):
        raise ValueError(f'{path.name} 时间戳间隔与采样率不符，请先按连续段分开')
    counts=a[:,1:]
    if np.any((counts<-32768)|(counts>32767)|(counts%4!=0)):
        raise ValueError(f'{path.name} 样本不符合已去偏并左移两位的 int16 约定')
    centred=counts>>2
    uv=centred*scale
    sample_raw=centred+cfg['adc_offset_raw']
    rails=int(np.count_nonzero((sample_raw<=.05*16383)|(sample_raw>=.95*16383)))
    return a[:,0]/1000,uv,labels,metadata,rails


def adc_uv_scale(cfg):
    """返回每个去偏 14 位计数对应的输入端微伏数。"""
    if cfg.get('encoding')!='signed_scaled_i16':
        raise ValueError('这个入口仅接受已去偏并左移两位的有符号计数。')
    ref,offset,gain=(float(cfg[key]) for key in ('adc_ref_uv','adc_offset_raw','ks1092_gain'))
    if not np.isfinite([ref,offset,gain]).all() or min(ref,offset,gain)<=0 or not offset.is_integer() or offset>=16384:
        raise ValueError('ADC 参考、电路增益或偏置码无效。')
    return ref/(offset*gain)


def _sure_threshold(c):
    """SURE 准则软阈值（Krishnaveni 等 2006）。"""
    c = np.asarray(c, dtype=np.float64)
    a = np.abs(c)
    n = a.size
    if n == 0:
        return 0.0
    order = np.argsort(a)
    sa = a[order]
    c2 = c[order] ** 2
    cum = np.cumsum(c2)
    idx = np.linspace(0, n - 1, 400).astype(int) if n > 400 else np.arange(n)
    best_t, best_r = 0.0, float('inf')
    for k in idx:
        t = sa[k]
        m = k + 1
        risk = n - 2.0 * m + cum[k] + (n - m) * (t * t)
        if risk < best_r:
            best_r, best_t = risk, float(t)
    return max(best_t, 0.0)


def _dilate_mask(mask, fs, half_width_s=0.20):
    h = int(round(half_width_s * fs))
    if h <= 0:
        return mask
    kernel = np.ones(2 * h + 1, dtype=np.int16)
    return np.convolve(mask.astype(np.int16), kernel, mode='same') > 0


def _dwt_eye_removal(x, fs, level=6):
    """Haar-6 检测慢变眼动区，再对 OA 区做 SWT(coif3) SURE 软阈值。"""
    n = len(x)
    coeffs = pywt.wavedec(x, 'haar', level=level)
    a6 = pywt.waverec([coeffs[0]] + [np.zeros_like(c) for c in coeffs[1:]], 'haar')[:n]
    center = float(np.median(a6))
    mad = float(np.median(np.abs(a6 - center))) * 1.4826
    threshold = max(50.0, 4.0 * mad)
    oa = _dilate_mask(np.abs(a6 - center) > threshold, fs, 0.20)
    info = {'detector': 'Haar-6 a6 |a6-med|>max(50uV,4*MAD), dilate 0.2s',
            'threshold_uv': threshold, 'mad_uv': mad,
            'oa_samples': int(oa.sum()), 'oa_seconds': int(oa.sum()) / fs,
            'dwt_level': level, 'swt_wavelet': 'coif3'}
    if not oa.any():
        return x.copy(), info

    pad = (-n) % (2 ** level)
    if pad:
        xpad = np.pad(x, (0, pad), mode='reflect')
        oa_pad = np.pad(oa, (0, pad), mode='edge')
    else:
        xpad, oa_pad = x, oa
    swt = pywt.swt(xpad, 'coif3', level=level, trim_approx=True, norm=True)
    for coef in swt:
        vals = coef[oa_pad]
        if vals.size < 8:
            continue
        t = _sure_threshold(vals)
        coef[oa_pad] = np.sign(vals) * np.maximum(np.abs(vals) - t, 0.0)
    y = pywt.iswt(swt, 'coif3', norm=True)[:n]
    return y, info


def preprocess_paper(x, fs, do_dwt=True):
    """论文 3.1 节：50 Hz notch → 0.3 Hz HP → 45 Hz LP → DWT 去眼动。"""
    b, a = iirnotch(50.0, 30.0, fs)
    y = filtfilt(b, a, np.asarray(x, dtype=np.float64))
    y = sosfiltfilt(butter(4, 0.3, btype='highpass', fs=fs, output='sos'), y)
    y = sosfiltfilt(butter(4, 45.0, btype='lowpass', fs=fs, output='sos'), y)
    if do_dwt:
        y, info = _dwt_eye_removal(y, fs)
    else:
        info = {'dwt': 'disabled'}
    return y, info


def welch_relative(seg, fs):
    """论文 3.4 节 Welch PSD + 式 (4) 0.3–45 Hz 逐频点归一。"""
    seg = np.asarray(seg, dtype=np.float64)
    if len(seg) < 8:
        raise MissingData('计算频谱至少需要 8 个采样点。')
    nperseg = min(int(round(2.0 * fs)), len(seg))
    if nperseg < 4:
        raise ValueError('2 秒窗的采样点太少。')
    f, p = welch(seg, fs=fs, window='hann', nperseg=nperseg,
                 noverlap=nperseg // 2, nfft=max(nperseg, int(round(4.0 * fs))),
                 detrend='linear', scaling='density', return_onesided=True)
    use = (f >= 0.3) & (f <= 45.0 + 1e-8)
    rel = np.zeros_like(p)
    if p[use].sum() <= 0:
        raise ValueError('相对功率谱总功率为零。')
    rel[use] = p[use] / p[use].sum()
    db = np.full_like(rel, np.nan)
    db[rel > 0] = 10.0 * np.log10(rel[rel > 0])
    return f, rel, db


def relative_bands(f, rel):
    """论文 3.7 节五频带相对功率。"""
    return np.array([rel[(f >= lo) & ((f < hi) if hi < 45 else (f <= hi + 1e-8))].sum()
                     for _, lo, hi in BANDS])

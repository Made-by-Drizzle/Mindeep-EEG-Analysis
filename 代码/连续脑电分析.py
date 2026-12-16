"""从交替闭眼、睁眼的实测脑电生成上下对照的连续时频图。"""
from html import escape

import numpy as np
import pywt


STATES = ("闭眼", "睁眼")
SPECTROGRAM_STEM = "04_睁闭眼连续时频图"
STEP_SECONDS = 0.1
MAX_FREQUENCY = 45.0
FREQUENCY_STEP = 0.5
CWT_WAVELET = "cmor1.5-6"  # 复 Morlet，中心频率 6 Hz（论文 3.6 节）
CWT_FREQUENCIES = np.arange(0.5, MAX_FREQUENCY + 1e-9, FREQUENCY_STEP)

# 彩虹色标按功率从低到高排列。上下两幅复用同一组色标上下限。
PALETTE = np.array([
    [0, 0, 128], [0, 0, 255], [0, 43, 255], [0, 128, 255],
    [0, 213, 255], [42, 255, 215], [108, 255, 148],
    [176, 255, 81], [242, 247, 15], [255, 170, 0],
    [255, 83, 0], [220, 0, 0], [128, 0, 0],
])


def segment_spectrum(times, signal):
    """Morlet 连续小波变换，返回绘图用的时间中心、频率和功率。"""
    if len(signal) < 8:
        raise ValueError("区段太短，无法计算 Morlet 连续小波变换。")
    fs = 1.0 / float(np.median(np.diff(times)))
    scales = pywt.central_frequency(CWT_WAVELET) / (CWT_FREQUENCIES / fs)
    coeffs, frequency = pywt.cwt(signal, scales, CWT_WAVELET, sampling_period=1.0 / fs, method="fft")
    frequency = np.round(frequency, 8)
    shown = (frequency >= 0.5) & (frequency <= MAX_FREQUENCY)
    if not shown.any():
        raise ValueError("区段长度不足以绘制 0.5–45 Hz 的时频图。")
    step = max(1, int(round(STEP_SECONDS * fs)))
    return times[::step], frequency[shown], (np.abs(coeffs[shown]) ** 2)[:, ::step]


def draw_channel(canvas, title, groups, duration):
    fig = canvas(1000, 550)
    fig.text(83, 40, "睁闭眼连续时频图", 26, bold=True)
    fig.text(85, 66, title, 15)

    total = duration * max(len(group) for group in groups)
    maximum_hz = max(float(freq[-1]) for group in groups for _, _, freq, _ in group)
    # 若采样率较低，频率轴仍从 0 起算，图像从实际计算的首个频点开始。
    values = np.concatenate([p[p > 0] for group in groups for _, _, _, p in group])
    if not len(values):
        raise ValueError("时频图的功率谱密度全部为零。")
    lo, hi = np.log10(np.percentile(values, [4, 98.5]))
    if hi <= lo:
        lo, hi = lo - 0.5, hi + 0.5
    decades = np.arange(np.ceil(lo), np.floor(hi) + 1)
    if len(decades) >= 2:
        ticks = [(value, f"{10**value:.3g}") for value in decades]
    else:
        ticks = [(value, f"{10**value:.2g}") for value in np.linspace(lo, hi, 4)]

    left, width, height = 84, 786, 149
    bar_x, bar_width = 895, 14
    x_scale = width / total
    for state, group, top in zip(STATES, groups, (106, 293)):
        bottom = top + height
        fig.text(left + width / 2, top - 9, state, 16, "middle", True)
        for index, (start, centers, frequency, power) in enumerate(group):
            # 只绘制完整窗的覆盖区，给原始记录的分段连接留出细缝。
            half_step = (centers[1] - centers[0]) / 2
            start_time = index * duration + max(0, centers[0] - start - half_step)
            end_time = index * duration + min(duration, centers[-1] - start + half_step)
            top_power = bottom - height * frequency[-1] / maximum_hz
            bottom_power = bottom - height * frequency[0] / maximum_hz
            if len(frequency) == 1:
                bottom_power = bottom
            log_power = np.log10(np.maximum(power[::-1], 10**lo))
            fig.mesh(left + start_time * x_scale, top_power,
                     (end_time - start_time) * x_scale, bottom_power - top_power,
                     log_power, PALETTE, lo, hi, smooth=True)
        for index in range(1, len(group)):
            x = left + index * duration * x_scale
            fig.line([(x, top), (x, bottom)], "#7694a0", 0.7, dash=True)
        fig.line([(left, top), (left, bottom), (left + width, bottom),
                  (left + width, top), (left, top)], "#7993a0", 0.8)

        frequency_ticks = np.arange(10, maximum_hz + 1e-8, 10)
        if not len(frequency_ticks):
            frequency_ticks = np.linspace(0, maximum_hz, 5)[1:]
        for value in frequency_ticks:
            y = bottom - value / maximum_hz * height
            fig.line([(left - 4, y), (left, y)], "#7993a0", 0.8)
            fig.text(left - 8, y + 4, f"{value:g}", 11, "end")
        fig.text(37, top + height / 2, "频率（Hz）", 13, "middle", vertical=True)

        fig.mesh(bar_x, top, bar_width, height, np.linspace(hi, lo, 256)[:, None],
                 PALETTE, lo, hi, smooth=True)
        for value, label in ticks:
            y = top + (hi - value) / (hi - lo) * height
            fig.line([(bar_x + bar_width, y), (bar_x + bar_width + 4, y)], "#7993a0", 0.8)
            fig.text(bar_x + bar_width + 7, y + 4, label, 10)

    for value in np.linspace(0, total, 7):
        x = left + value * x_scale
        fig.line([(x, bottom), (x, bottom + 5)], "#7993a0", 0.8)
        fig.text(x, bottom + 19, f"{value:g}", 11, "middle")
    fig.text(left + width / 2, bottom + 40, "同一状态下的累计时间（秒）", 13, "middle")
    fig.text(995, 269, "Morlet CWT 功率（µV²，对数色标）", 11, "middle", vertical=True)
    for row, (state, group) in enumerate(zip(STATES, groups)):
        periods = "、".join(f"{start:g}–{start + duration:g}" for start, _, _, _ in group)
        fig.text(left, 513 + row * 18, f"{state}原始录制时段（秒） {periods}", 11)
    return fig.image


def write_spectrograms(canvas, folder, record, labels, blocks, duration, paper_paths):
    """生成每通道的上下对照图，以及作为最终图像第 04 项的查看页。"""
    images = folder / SPECTROGRAM_STEM
    images.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, label in enumerate(labels):
        groups = (
            [(start, *segment_spectrum(times, voltage[:, index]))
             for kind, start, times, voltage in blocks if kind == state]
            for state in STATES
        )
        image = draw_channel(canvas, f"{record} · {label}", tuple(groups), duration)
        path = images / f"通道_{index + 1:02d}.png"
        image.save(path)
        paths.append(path.relative_to(folder).as_posix())
    return write_page(folder, record, labels, paths, paper_paths)


def write_page(folder, record, labels, paths, paper_paths):
    name = SPECTROGRAM_STEM + ".html"
    record = escape(record)
    options = "".join(f'<option value="{escape(path, quote=True)}">{escape(label)}</option>'
                      for label, path in zip(labels, paths))
    first = escape(paths[0], quote=True)
    preview, paper = (escape(path, quote=True) for path in paper_paths)
    fallback = " · ".join(f'<a href="{escape(path, quote=True)}">{escape(label)}</a>'
                          for label, path in zip(labels, paths))
    page = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>04 睁闭眼连续时频图 · {record}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#edf4f6;color:#173649;font:16px/1.6 "Microsoft YaHei",sans-serif}}
main{{width:min(1440px,calc(100% - 32px));margin:34px auto 45px}}
h1{{margin:10px 0 2px;line-height:1.2}}p{{margin:8px 0 12px;color:#486672}}
a{{color:#0b665d}}label{{font-weight:700}}
select{{font:inherit;color:#173649;padding:6px 10px;background:white;border:1px solid #b6ccd4;border-radius:6px}}
.controls{{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:15px 0}}
figure{{margin:0;border:1px solid #d4e2e7;border-radius:9px;overflow:hidden;background:white}}
img{{display:block;width:100%;height:auto}}
.comparison{{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);align-items:start;gap:14px}}
figcaption{{padding:10px 13px;border-bottom:1px solid #d4e2e7;font-weight:700}}
figcaption small{{display:block;font-weight:400;color:#486672}}
.paper-link{{display:block;padding:10px 13px;border-top:1px solid #d4e2e7}}
.notes{{font-size:14px}}
@media(max-width:900px){{.comparison{{grid-template-columns:1fr}}}}
</style>
<main>
<a href="最终图像.html">返回本份最终图像</a>
<h1>04 睁闭眼连续时频图</h1>
<p>{record}</p>
<div class="controls">
<label for="channel">通道</label><select id="channel">{options}</select>
<a id="full" href="{first}" target="_blank" rel="noopener">打开原图</a>
</div>
<div class="comparison">
<figure>
<figcaption>论文原图 · Mindeep 图 9a<small>AX-CPT 注意任务的事件时频，横轴为毫秒。</small></figcaption>
<a href="{paper}" target="_blank" rel="noopener"><img src="{preview}" alt="Mindeep 论文图 9a"></a>
<a class="paper-link" href="{paper}" target="_blank" rel="noopener">查看完整论文图 9a–c</a>
</figure>
<figure>
<figcaption>本份实测 · 睁闭眼连续时频<small>上图闭眼，下图睁眼，横轴为各状态累计秒数。</small></figcaption>
<img id="chart" src="{first}" alt="{record} 的闭眼和睁眼连续时频图">
</figure>
</div>
<p class="notes">论文图 9a 以刺激时刻对齐，经 Morlet 连续小波变换得到。实测图按论文 3.6 节复 Morlet 小波计算（中心频率 6 Hz，0.5–45 Hz，频率步长 0.5 Hz），计算在原始采样率上进行，绘图按 0.1 秒抽样。论文与实测分别按各自色标解读；实测上下两幅共用对数色标。</p>
<noscript>{fallback}</noscript>
</main>
<script>
const channel = document.getElementById("channel");
const chart = document.getElementById("chart");
const full = document.getElementById("full");
channel.addEventListener("change", () => {{
  chart.src = channel.value;
  full.href = channel.value;
}});
</script>
</html>"""
    (folder / name).write_text(page, encoding="utf-8")
    return name


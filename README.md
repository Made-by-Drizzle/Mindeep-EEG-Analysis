# Mindeep-EEG-Analysis

论文 **Signal Quality Investigation of a New Wearable Frontal Lobe EEG Device**（Gao et al., *Sensors* 2022, 22(5), 1898）的 EEG 信号质量分析复现与扩展。

当前版本面向 **MinNeuro R1** 的 CSV 数据，提供从原始记录到论文风格图像的一键处理。核心分析代码（`代码/`）与开发工作副本保持逐字节一致；本仓库只重新组织了发布目录、启动脚本和说明文档。

> 本仓库不包含真实受试者的 EEG 原始数据、论文 PDF 或运行结果。

## 快速开始

环境要求：Python 3.10+，Windows 下推荐使用 Python 的 `py -3`。

```text
1. 将 EEG CSV 文件放入「数据导入/」
2. 双击「一键生成.cmd」，或执行：
   py -3 -B 代码\生成结果.py
3. 打开项目根目录生成的「最终图像.html」
```

首次运行如果没有安装依赖，启动脚本会自动执行：

```text
py -3 -m pip install -r requirements.txt
```

只检查论文示例、不放任何实测数据也可以运行。此时「最终结果」中只会生成论文参考图，实测记录为空。

## 目录结构

```text
Mindeep-EEG-Analysis/
├─ 代码/
│  ├─ 生成结果.py            批量读 CSV、预处理、生成 01–04 图和 HTML
│  ├─ 实测分析.py            读 CSV、去 ×4 数字增益、论文 3.1 预处理、Welch、频带
│  ├─ 连续脑电分析.py        Morlet CWT 连续时频图（论文 3.6 节）
│  ├─ 项目首页.py            生成索引页
│  ├─ 使用说明.md            使用与论文对应关系说明
│  ├─ ble_data_format.md     设备 BLE/CSV 数据格式说明
│  └─ 论文绘图/              论文 Fig. 5a–b、6a、6b–d 的数字化数据和参考绘图脚本
├─ 数据导入/
│  ├─ adc配置.json           ADC 参考电压、偏置、增益参数
│  ├─ 睁闭眼协议.json        6×60 s 睁闭眼交替协议
│  └─ README.md              数据放置与格式说明
├─ 论文参考/
│  ├─ 论文数据/              从论文图像数字化的 Fig. 5/6/9 参考数据
│  ├─ 原图裁切/              论文原图裁切，用于 01–04 左侧对照
│  └─ NOTICE.md              论文来源与 CC BY 4.0 署名
├─ requirements.txt
├─ 一键生成.cmd
├─ .gitignore
├─ LICENSE
└─ README.md
```

## 数据格式

`数据导入/EEG_*.csv` 为 MinNeuro R1 导出的 CSV。典型表头：

```text
# DeviceName=MinNeuro R1
# SampleRate=500
# ChannelCount=4
timestamp_ms,ch1_raw,ch2_raw,ch3_raw,ch4_raw
```

处理约定：

- CSV 中的 `chN_raw` 是 MCU 端 `centred << 2` 后的有符号 16 位值，含 **×4 数字增益**。
- 分析前执行 `centred = counts >> 2`，再用 `µV = centred × 0.3052` 换算（`0.3052 µV/count` 来自 ADC 参考 900000 µV、偏置 8192、KS1092 增益 360）。
- 本项目只使用 **CH1、CH2**；CH3、CH4 的异常值仍保留在原始数据中，不参与 01–04 图。
- 实测按 `睁闭眼协议.json` 的 **6×60 s 交替协议** 取段：闭眼 0–60、120–180、240–300 s；睁眼 60–120、180–240、300–360 s。论文 2.3.1 节写的是 3 min 闭眼 + 3 min 睁眼，两者结果不可直接等同。

## 处理流程

1. **去数字增益**：`counts >> 2`，再换算 `µV`。
2. **论文 3.1 预处理**：50 Hz 陷波 → 0.3 Hz 高通 → 45 Hz 低通 → DWT 去眼动。
3. **相对功率谱**：2 s Hann 窗、50% 重叠、4 s FFT；按论文式 (4) 在 0.3–45 Hz 逐频点归一，再画 `10×log10(相对 PSD)`（dB）。
4. **频带相对功率**：delta 0.5–4、theta 4–8、alpha 8–13、beta 13–30、gamma 30–45 Hz。
5. **连续时频图**：复 Morlet 小波，中心频率 6 Hz，0.5–45 Hz、0.5 Hz 步长（论文 3.6 节）。
6. **输出**：01 相对功率谱密度、02 静息脑电波形、03 频带相对功率、04 睁闭眼连续时频图，以及每个记录的合成对照图。

## 与论文的差异与限制

- 论文原始 EEG 数据未公开。`论文参考/论文数据/` 与 `原图裁切/` 是从论文图像数字化的参考数据/裁切图，仅用于版式、趋势与目标值对照，不是原始 EEG 复算。
- DWT 去眼动在论文中只引用了文献 [41]，未给出小波基、层数和阈值。本实现采用 Haar 6 层近似重构定位 OA 区（`|a6 − median| > max(50 µV, 4×MAD)`，±0.2 s 膨胀），对 OA 区做 SWT `coif3` 6 层 SURE 软阈值。
- 论文未给出 Welch 窗长和重叠率。本实现固定使用 2 s Hann 窗、50% 重叠、4 s FFT。
- 本项目只复现静息态论文图（Fig. 5a–b、6a、6b–d）。论文的听觉 Oddball/ERP/MMN、AX-CPT 分类和 XGBoost 未包含在本仓库中。
- 本工具用于科研复现与信号质量检查，不用于临床诊断。

## 论文与许可

- 论文：Gao Z, Cui X, Wan W, Qin Z, Gu Z. *Signal Quality Investigation of a New Wearable Frontal Lobe EEG Device.* Sensors. 2022;22(5):1898. DOI: [10.3390/s22051898](https://doi.org/10.3390/s22051898)。PMCID: PMC8914983。
- 论文为 MDPI 的 CC BY 4.0 文章。`论文参考/` 中的数字化数据与原图裁切请遵守该许可并引用原文，详见 `论文参考/NOTICE.md`。
- 本仓库代码的许可见 `LICENSE`。

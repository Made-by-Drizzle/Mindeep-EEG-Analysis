# 数据导入

把 MinNeuro R1 导出的 `EEG_*.csv` 放在本目录，然后回到项目根目录运行 `一键生成.cmd`。

本仓库只保留两个配置文件，不包含真实 EEG 数据：

- `adc配置.json`：ADC 参考电压、偏置、KS1092 增益等参数。
- `睁闭眼协议.json`：6×60 s 闭眼/睁眼交替协议。

CSV 数据格式：

- 表头以 `# DeviceName=...`、`# SampleRate=...`、`# ChannelCount=...` 开头。
- 数据列至少包含 `ch1_raw`、`ch2_raw`、`ch3_raw`、`ch4_raw`。
- `chN_raw` 为有符号 16 位值；分析前会执行 `>> 2` 去除 ×4 数字增益。
- 本项目分析只使用 `ch1_raw`、`ch2_raw`。

`数据导入/*.csv` 已被 `.gitignore` 排除。请不要把真实受试者数据提交到公开仓库。

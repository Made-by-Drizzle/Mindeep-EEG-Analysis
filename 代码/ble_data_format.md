# MinNeuro BLE 数据格式说明 (供 APP 端解析)

> **固件版本**: 2025-06-10  RAW 数据流重构版 (v2)
> **变更摘要** (相对于上一版):
> - **MCU 不再做电压换算**，只转发经过预处理的 ADC raw 数据
> - **Big-Endian → Little-Endian** (样本值从大端序改为小端序)
> - **Offset binary 编码 → 原始 int16 编码** (无偏移，直接发送 scaling 后的 signed raw)
> - **AAF0 配置通道移除 scale_factor(float)**，改为 **adc_overrange_flag(uint8)** + 增加 adc_offset_raw
> - **数据流**: RAW ADC → DC 偏置去除(0.9V) → 14→16bit 扩展(×4) → 饱和限制 → 小端序 int16 发送
> - 电压换算全部移至 APP 端，APP 使用 AAF0 提供的参数自行计算

---

## BLE 服务信息

| 项目 | 值 |
|------|-----|
| Service UUID | `0000AAAA-0000-1000-8000-00805F9B34FB` |
| EEG Control Characteristic | `0000AAF0-0000-1000-8000-00805F9B34FB` (Write/Read/Notify) |
| EEG Stream Characteristic | `0000AAFF-0000-1000-8000-00805F9B34FB` (Notify) |
| IMU Control Characteristic | `0000AAE0-0000-1000-8000-00805F9B34FB` (Write/Read/Notify) |
| IMU Stream Characteristic | `0000AAEF-0000-1000-8000-00805F9B34FB` (Notify) |
| MTU | **500** (Android 调用 `requestMtu(512)`，协商后取 `min(512, CONFIG_BT_L2CAP_TX_MTU=500)` = 500) |

---

## 1. EEG 数据流 (AAFF Notify)

### 1.1 MCU 端预处理流程

```
ADC采样 (14-bit raw, 0~16383)
      │
      ▼ 去除 0.9V DC 偏置（MCU 已处理好）
centred = raw - ADC_OFFSET_RAW
  其中 ADC_OFFSET_RAW 根据 ADC 配置自动计算:
  offset = V_DC / V_REF × 2^resolution × gain
         = 0.9V / 0.9V × 16384 × 0.5 = 8192
  centred 范围 ≈ [-8192, +8191]（以 0 为中心对称）
      │
      ▼ 14-bit → 16-bit 扩展 (×4)
scaled = centred << 2
  scaled 范围 ≈ [-32768, +32764]（占满 int16 范围）
      │
      ▼ 饱和限制
clamp(scaled, -32768, 32767)
      │
      ▼ 过载检测
if (raw <= 5% 满量程 || raw >= 95% 满量程)
  → g_adc_overrange_flag = 1
      │
      ▼ 小端序打包 → BLE Notify
```

### 1.2 采样参数

| 参数 | 值 |
|------|-----|
| 采样率 | 500 Hz |
| 每帧样本数 | 14（固定，约每28ms一帧） |
| 通道数 | 2（CH1 + CH2，均为 KS1092 真实数据） |
| 数据分辨率 | **16-bit signed** (int16_t，经过14→16bit scaling) |
| 字节序 | **Little-Endian（小端序）** |
| 数值编码 | **直接二进制补码（two's complement）**： `signed_raw` 直接为 16-bit 有符号整数 |
| 物理范围 | `signed_raw` 范围 ≈ -32768 ~ +32767 |

### 1.3 AAFF Frame 二进制格式

```
字节偏移 | 长度 | 名称          | 说明
---------|------|--------------|--------------------------------------------------
   0     |  1   | spec_code    | 固定值 0x73（EEG 帧标识）
   1     |  4   | seq          | 帧序列号 (uint32, Big-Endian)，从0递增，用于丢包检测
   5     |  1   | frame_len    | 样本点数（固定14）
   6     |  2   | channel_count| 通道数 (uint16, Big-Endian)，固定 0x0002
   8     |  N   | samples[]    | 样本数据
```

**每个样本的排列**（先 CH1 再 CH2，均 Little-Endian int16）：

```
[CH1_LSB][CH1_MSB] [CH2_LSB][CH2_MSB]
   int16 LE          int16 LE
```

```
一个样本 = 4 bytes (CH1: 2 bytes + CH2: 2 bytes)
全帧    = 8 (header) + 14 × 4 (samples) = 64 bytes
```

### 1.4 从 signed_raw 换算为 μV (APP 端)

**关键前提：MCU 已去除 0.9V DC 偏置**
- APP 收到的 `signed_raw` 已经是**以 0V 为中心的交流分量**
- APP **不需要**自己减去 DC 偏置
- APP **不需要**加回 `adc_offset_raw`

**关键参数 (从 AAF0 读取)**:

| 参数 | 来源 | 说明 |
|------|------|------|
| `adc_offset_raw` | **AAF0 字节[7-8] (uint16 LE)** | 0.9V DC 对应的 ADC 码值 (当前=8192) |
| `adc_overrange_flag` | AAF0 字节[6] (uint8) | 1=可能存在削波 |
| `ks1092_gain` | 固定 360 | KS1092 前置放大器总增益 |
| `adc_ref_uv` | 固定 900000 μV (0.9V) | SAADC 内部参考电压 |

**APP 端 μV 换算公式（直接得到 centred 电压）**:

```python
# 从 BLE 解析 signed_raw (小端序 int16)
import struct
signed_raw = struct.unpack('<h', bytes([lsb, msb]))[0]

# 恢复 centred_raw (逆 16-bit scaling: ÷4)
# 注意: MCU 已经去掉了 DC 偏置，centred_raw 是以0为中心的有符号值
centred_raw = signed_raw >> 2  # 含符号右移，保留符号

# 从 AAF0 读取 adc_offset_raw
adc_offset_raw = struct.unpack_from('<H', aaf0_data, 7)[0]  # =8192

# 换算为 KS1092 输入电压 (μV) — centred 电压（去 DC）
# 公式: μV = centred × V_REF / (adc_offset_raw × KS1092_gain)
#       = centred × 900000 / (8192 × 360)
# adc_offset_raw 已自动编码 SAADC 增益，公式兼容不同增益配置
uV_centred = centred_raw * 900000.0 / (adc_offset_raw * 360.0)

# 若需要绝对电压（包含 DC 偏置），再加回 0.9V:
# uV_absolute = uV_centred + 900000.0
```

**简化版**:

```python
# 直接从 signed_raw 得到 centred μV
uV_centred = signed_raw * 900000.0 / (adc_offset_raw * 360.0 * 4.0)
```

### 1.5 完整解析示例（Python）

```python
import struct

def parse_aaff_frame(data: bytes, adc_offset_raw: int):
    """解析 AAFF EEG Notify 数据帧"""
    if len(data) < 8 or data[0] != 0x73:
        return None

    seq = struct.unpack('>I', data[1:5])[0]
    frame_len = data[5]
    channel_count = struct.unpack('>H', data[6:8])[0]

    samples = []
    offset = 8
    for i in range(frame_len):
        ch1_raw = struct.unpack('<h', data[offset : offset + 2])[0]
        ch2_raw = struct.unpack('<h', data[offset + 2 : offset + 4])[0]
        centred_ch1 = ch1_raw >> 2
        centred_ch2 = ch2_raw >> 2
        uv1 = centred_ch1 * 900000.0 / (adc_offset_raw * 360.0)
        uv2 = centred_ch2 * 900000.0 / (adc_offset_raw * 360.0)
        samples.append({
            'ch1_signed_raw': ch1_raw,
            'ch2_signed_raw': ch2_raw,
            'ch1_uv': uv1,   # centred μV (已去 DC)
            'ch2_uv': uv2,   # centred μV (已去 DC)
        })
        offset += channel_count * 2

    return {'seq': seq, 'frame_len': frame_len, 'samples': samples}
```

### 1.6 过载检测

当 ADC 原始值接近 0 或 16383 满量程时，信号超出 SAADC 输入范围（削波）。

- APP 应定期通过 AAF0 读取 `adc_overrange_flag`
- `flag == 1` 时，最新帧可能存在削波，数据不可靠
- 正常工作时，信号应在 ADC 满量程的 **5%~95%** 范围内

---

## 2. IMU 数据流 (AAEF Notify)

### 2.1 帧格式

```
字节偏移 | 长度 | 名称          | 说明
---------|------|--------------|--------------------------------------------------
   0     |  1   | spec_code    | 固定值 0x72
   1     |  4   | seq          | 帧序列号 (uint32, Big-Endian)
   5     |  1   | frame_len    | 样本点数
   6     |  N   | samples[]    | IMU 数据
```

### 2.2 每个 IMU 样本格式

固定 **20 字节**（10个 uint16 字段，均 Big-Endian）：

| 偏移 | 长度 | 字段 |
|------|------|------|
| 0 | 2 | temperature |
| 2 | 2 | ax |
| 4 | 2 | ay |
| 6 | 2 | az |
| 8 | 2 | gx |
| 10 | 2 | gy |
| 12 | 2 | gz |
| 14 | 2 | mx |
| 16 | 2 | my |
| 18 | 2 | mz |

当 IMU 通道数 >= 13 时附加 6 字节 (yaw/pitch/roll)。当前固件 `ch < 13`，无扩展。

---

## 3. EEG 控制通道 (AAF0)

### 3.1 读取 (Read)
返回 **10 字节** (Little-Endian + raw bytes)：

| 偏移 | 类型 | 字段 | 说明 |
|------|------|------|------|
| 0 | uint8 | status | 0=停止, 1=运行 |
| 1-2 | uint16 LE | sample_rate_hz | 采样率 (当前 500) |
| 3-4 | uint16 LE | channel_size | 通道数 (固定 16) |
| 5 | uint8 | resolution_bits | ADC 分辨率 (固定 14) |
| 6 | uint8 | **adc_overrange_flag** | **0=正常, 1=削波** |
| 7-8 | uint16 LE | **adc_offset_raw** | **0.9V DC 对应码值=8192** |
| 9 | uint8 | reserved | 填充 0 |

### 3.2 写入 — 启动 EEG 采集

| 偏移 | 类型 | 说明 |
|------|------|------|
| 0-1 | uint16 BE | request_id (随意) |
| 2 | uint8 | method = 0x00 |
| 3-4 | uint16 BE | sample_rate_hz (可选, 250/500/1000) |

### 3.3 写入 — 停止 EEG 采集

| 偏移 | 类型 | 说明 |
|------|------|------|
| 0-1 | uint16 BE | request_id |
| 2 | uint8 | method = 0x01 |

---

## 4. APP 端开发要点速查

```
EEG:
  1. 启动: 写 AAF0 method=0x00
  2. 读一次 AAF0 获取 adc_offset_raw (当前=8192) 和 adc_overrange_flag
  3. 订阅 AAFF Notify
  4. 每帧解析:
     - 验证 spec_code == 0x73
     - 解析 header: seq(Big-Endian), frame_len=14, channel_count=2
     - 解析样本: int16 LE → signed_raw → >>2 → centred_raw
     - μV 换算: centred_raw × 900000 / (adc_offset_raw × 360)
     - 注意: MCU 已经去掉了 DC 偏置，直接得到 centred μV
  5. 定期读 AAF0[6] 检查 adc_overrange_flag 是否削波
  6. seq 用于丢包检测

IMU:
  - 无需启动，自动发送
  - 每个样本 20 bytes (10 × uint16 BE)
  - IMU 不涉及 DC 偏置处理
```

---

## 5. 信号链数值验证

```
ADC 输入 0V            → raw=0     → centred=-8192 → ×4=-32768 → BLE=-32768
ADC 输入 0.9V (DC)     → raw=8192  → centred=0     → ×4=0      → BLE=0
ADC 输入 1.8V (满量程) → raw=16383 → centred=8191  → ×4=32764  → BLE=32764
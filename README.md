# ScaleReplay · 纯 CPU 的 AI Infra 负载回放

ScaleReplay 将受支持的 GPU PyTorch 脚本或 Chrome Trace 转成 CPU 多进程回放计划。采集阶段将设备调用映射到 CPU，保留数值依赖与控制流。回放阶段按时间轴模拟计算与集合通信，并对本地文件或 S3 兼容服务执行实际读写。全程使用 CPU 版 PyTorch，无需 CUDA 运行时或 GPU。

[复现指南](V2.md) · [逐轮统计](docs/measurements/) · [最终 PPT](ppt/ScaleReplay_V2.pptx) · [逐页讲稿](ppt/V2_逐页讲稿.md)

## 代表性实验

在一台配备 RTX 3050 的 Windows 笔记本上运行，使用 i7-11800H、16 GB 内存和 PyTorch 2.6.0+cpu。表中每行采用该实验自己的对照条件。

| 实验 | 对照 | 优化结果 |
|---|---:|---:|
| 8 个入口保持源码不变，完成采集、编译和回放 | 1/8 | **8/8** |
| nanoGPT 写回检查点和原始字节匹配 | 0/2 | **2/2**，保留两次覆盖写 |
| 40 路本地文件回放，工作进程数 | 40 | **2** |
| 同一组本地文件实验，工作进程阶段末私有内存 | 500.12 MiB | **25.10 MiB** |
| 四路对象回放，首请求偏差 | 537.39 ms | **2.00 ms** |
| 40 路对象回放，每线程独立客户端与进程内共享客户端，含启动中位耗时 | 6.56 s | **4.00 s** |

对象服务直连与回放的 **1,040 条请求**在统一输出前缀后逐条匹配，读取 P95 从直连的 1.83 ms 增至回放的 2.03 ms。40 路对象实验共 6 轮，核对 **31,200 次成功请求**，另读回并校验 **240 个最终检查点**。初始化提前只改善首请求的时刻对齐，该组含初始化总耗时约 1.14 s。原版时长校准以 Simulon 公开记录为基准，4 个配置留出集的平均绝对百分比误差从 **8.38% 降至 4.64%**。

### 技术架构

![优化版架构，CPU 适配层采集算子与存储请求，工作进程在独立时钟中回放](docs/figures/architecture.png)

[原版架构](docs/figures/baseline-architecture.png) · [本地文件与对象存储架构](docs/figures/storage-architecture.png)

### 回放场景和结果

下图展示本机对象服务上的四路并发回放。绿色为读取区间，橙色为实际检查点写入。

![四路并发对象存储场景与首请求偏差对照](docs/figures/request-timeline.png)

两进程承载 40 条逻辑时间线。每轮包含 5,120 次范围读取和 80 次检查点写入。

![40 路对象存储请求时序和共享客户端对照](docs/figures/concurrent-replay.png)

## 快速运行

在仓库根目录打开 PowerShell，使用 Python 3.12。基本回放与单元测试只依赖标准库。运行源码采集示例时安装 CPU 版 PyTorch、NumPy，并获取指定版本的 Phantora 计时表。

~~~powershell
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install numpy==1.26.4
pwsh -NoProfile -File .\fetch_upstream.ps1
python -m unittest discover -s tests -v

$job = 'scratch/demo-' + (Get-Date -Format yyyyMMdd-HHmmss-fff)
python -m scalereplay.convert --work "$job/work" --copies 40 --out "$job/output" examples/v2/vision.py
~~~

对象存储示例需要 Node.js、npm 和 botocore。

~~~powershell
npm ci --prefix tools/v2 --ignore-scripts
python -m pip install botocore==1.34.69
python -m scalereplay.convert --local-s3 --work "$job/s3-work" --copies 40 --out "$job/s3-output" examples/v2/vision.py
~~~

## 目录

| 路径 | 用途 |
|---|---|
| `scalereplay/` | PyTorch 适配、轨迹编译、增量校准、调度、存储回放和轨迹导出 |
| `examples/`、`tests/` | 示例负载与自动化测试 |
| `bench_*.py`、`reproduce*.ps1`、`verify*.py` | 对照实验、批量复跑和数据核验 |
| `docs/figures/`、`docs/measurements/` | PPT 配图与正式实验摘要 |
| `ppt/`、`tools/` | 最终汇报、讲稿、汇报生成脚本和本机对象服务 |
| `upstream/`、`scratch/`、`results/`、`reruns/` | 按复现步骤获取或生成的本地数据目录 |

## 实验边界

8 个入口包含 PyTorch 官方单进程及双进程训练、缩小版 nanoGPT 训练及采样和 4 个本地功能样例。16,209 个事件中 32 个命中公开算子计时表，其他事件使用估算。20∶1 表示单机逻辑时间线与工作进程之比。存储结果来自本地文件系统和回环 S3 兼容服务。自定义 CUDA 扩展、真实跨机通信和生产存储延迟需要单独验证。

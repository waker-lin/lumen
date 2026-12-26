# 实验室科研监控

独立 Linux 命令行工具，面向 Python 3.7+，只用标准库和现有的 nvidia-smi。
整个目录可复制到个人开发文件夹。无需启动 Lumen Hub，不监听端口，不发网络请求。
当前只输出 JSON，未接入钉钉或 Lumen 面板。

## 使用

在此目录执行 `python3 -B monitor.py` 采样一次。后续若安排调度，建议间隔 60 秒。
每次读取 1 分钟系统负载、整机内存、家目录所在文件系统的磁盘用量和 GPU 0、1、3。
不查询 2 号卡，不读取用户进程列表。每张卡单独超时 5 秒，失败标为 null。
文件锁避免同一用户重复采集。负载不是 CPU 百分比，空闲提示不代表预约成功。

- idle：可用显存 > 9216 MiB 且利用率 < 5%，持续 300 秒。
- hot：温度 > 85°C 持续 180 秒。unavailable：查询失败立即提示。
- disk.90 和 disk.95：用量达到对应百分比，各独立触发。
- events 中 started 表示触发，cleared 表示条件解除。连续相同状态不重复提示。
  采样间隔超过 90 秒会重置未触发的计时。缺测不会当成降温或空闲。

## 可选的训练记录

在原来的训练目录和虚拟环境里，把监控脚本的绝对路径放在原命令前，例如

```bash
python3 -B /path/to/monitor.py --run python train.py
```

可在 tmux 中运行，也可用 nohup 包住整个命令。参数按原样传给子进程，
不经过额外 shell。只包装自己新启动的前台任务，多卡训练请包装顶层启动器。
退出码 0 记为 success，其他记为 failed，启动失败为 127。下一次采样输出任务 ID、
结果和退出码，随后删除已处理记录。未包装的任务无法追溯。不会判断 OOM 原因、
解析训练进度或跟踪脱离启动器的子进程。

状态目录为 ~/.local/state/lumen-lab/，首次创建权限 0700。state.json 仅保留
最新快照、事件及规则状态。需要历史记录时请另行保存标准输出并轮转。
任务记录不保存命令、环境变量或日志。若包装进程被强制终止，可能残留 running
记录，不能据此判断任务仍然存活。未定期采样时任务记录会积累。

## 本地测试

`python -B -m unittest -v` 使用模拟显卡数据和本地短命令，不连接服务器。

## 项目配置

可在仓库外保存私有 JSON，指定训练输出所在分区和独立状态目录，例如

```json
{"disk_path":"/path/to/project/outputs","state_dir":"/path/to/monitor/state"}
```

采样和训练包装都使用同一个配置，参数放在 --run 之前。
采样使用系统 Python 即可，训练命令仍指定原来的解释器和参数。

```bash
/usr/bin/python3 -B monitor.py --config /path/to/private.json
/usr/bin/python3 -B monitor.py --config /path/to/private.json --run /path/to/env/bin/python train.py
```

仅查询目录所在文件系统的容量，不遍历训练结果。未传配置时使用家目录默认值。

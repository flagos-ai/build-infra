# actions-runner

PAI-DSW pod 上的自托管 runner 守护。pod 的 1 号进程是 supervisord，没有
systemd、没有 cron，`svc.sh` 装不了，所以 runner 需要一个自己的重启循环。

## 组成

| 文件 | 作用 |
|---|---|
| `run-forever.sh` | 放在 runner 目录（与 `run.sh` 同级）。`flock` 单实例，`run.sh` 退出后退避重启（5s→60s 翻倍；跑满 5 分钟视为健康并重置），TERM/INT 转发给子进程 |
| `actions-runner.supervisor.conf` | supervisord program，随 pod 启动、挂了自动拉起 |

日志：事件在 `_diag/run-forever.log`，runner 自身输出在 `_diag/run.sh.out`
（超过 100MB 在下次启动时清空），supervisord 侧在 `_diag/supervisord.log`。

## 安装

```bash
# 1. 脚本放进 runner 目录（属主 = runner 用户）
install -o tengqm -g tengqm -m 755 run-forever.sh /home/tengqm/actions-runner/

# 2. program 配置放进 supervisord 的 include 目录，改掉 user / directory / command
install -m 644 actions-runner.supervisor.conf \
  /etc/dsw/sys_configs/supervisor/conf.d/actions-runner.conf

# 3. 让 supervisord 认领（见下方注意）
/etc/dsw/runtime/python/bin/python3.9 /etc/dsw/runtime/bin/supervisorctl \
  -c /etc/dsw/sys_configs/supervisor.conf reread
/etc/dsw/runtime/python/bin/python3.9 /etc/dsw/runtime/bin/supervisorctl \
  -c /etc/dsw/sys_configs/supervisor.conf update
```

成功标志：`status actions-runner` 是 `RUNNING`，且 `_diag/Runner_*.log` 里出现
`Listening for Jobs`。

## 注意

- **`supervisorctl` 必须用 `/etc/dsw/runtime/` 下那一份。** `/usr/local/bin/supervisorctl`
  走节点默认的 python3，没装 `supervisor` 模块，直接报
  `ModuleNotFoundError: No module named 'supervisor'`。
- **不要重启 supervisord。** 它是 pod 的 1 号进程，重启等于重启整个 pod。
- `/etc/dsw/sys_configs/` 是 DSW 平台目录，pod 换镜像重建时可能丢；重建后重跑上面的安装步骤。
- 没有 supervisord 时的退路（不随 pod 恢复）：
  `sudo -u tengqm nohup setsid /home/tengqm/actions-runner/run-forever.sh >/dev/null 2>&1 &`

# ZEMS 后端

工程入口已移到[根目录](../README.md)。使用根目录的 pyproject.toml 和 uv.lock。阅读[开发索引](../docs/development.md)、[表和时间语义](../docs/database.md)、[配置](../configs/README.md)与[部署手册](../docs/deployment.md)。[早期设计](../docs/zems-phase-0-design.md)只作历史记录。

## 原工作站恢复备忘

开发环境原有 PostgreSQL 18 的程序位于 backend/.local/postgresql/usr，签名包在 .local/packages，数据在 .local/pgdata，套接字目录 .local/pgsocket，日志 .local/postgresql.log。以下命令从 backend 执行，只用于这台机器的既有开发集群。先检查状态，已运行时跳过启动命令。

```bash
.local/postgresql/usr/bin/pg_ctl -D .local/pgdata status
install -d -m 700 .local/pgsocket
.local/postgresql/usr/bin/pg_ctl -D .local/pgdata -l "$PWD/.local/postgresql.log" \
  -o "-c listen_addresses='' -k $PWD/.local/pgsocket -p 55432" -w start
cd ..
uv run zems check
```

旧 .env 已拆入根目录 configs，原文件留在受限的 backend/.local/legacy.env，仅用作迁移备份。原始管理员口令文件为 backend/.local/web-admin-password，妥善转存后可回收明文备份。原 .venv 供旧定时器使用，根目录的 uv 虚拟环境独立。以上资源不进入发布包。

切换到发布版前先检查 `systemctl --user status zems-ingest-dev.service zems-web-dev.service zems-retention.timer`。停止存在的开发临时单元，使用 `systemctl --user disable --now zems-retention.timer` 停用旧清理。旧用户单元文件位于 ~/.config/systemd/user/zems-retention.{timer,service}。恢复旧清理可执行 `systemctl --user enable --now zems-retention.timer`。发布版使用独立的 zems-clean.timer。

停用开发集群前先做 pg_dump 备份。以 backend 为当前目录，执行 `.local/postgresql/usr/bin/pg_ctl -D .local/pgdata -m fast -w stop`。仅在不再有服务依赖后回收旧虚拟环境和程序目录。pgdata 是真实数据，禁止当作缓存删除。开发构建产物包括根目录 .venv、build、dist、.pytest_cache、backend/*.egg-info、frontend/node_modules、frontend/dist 和 tsconfig.tsbuildinfo，均可按锁文件重新构建。

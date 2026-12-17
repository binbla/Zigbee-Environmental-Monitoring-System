# 部署与恢复

## 安装前

PostgreSQL 新手可打开 [secrets.env.example](../configs/secrets.env.example)，按其中的 Ubuntu、Debian 或 Arch Linux 步骤准备数据库并验证连接。

目标机为 Linux x86_64，使用 glibc 和可运行用户服务的 systemd。请准备 Bash、tar、gzip、coreutils、uv 和访问 Python 包源的网络。Python 3.14 可由 uv 自动获取。首次安装需要网络。另需外接 PostgreSQL 14+ 和已有的 MQTT 5 Broker。仅需给采集账号订阅对应前缀的权限。数据库连接必须支持事务、DDL、分区与持久 LISTEN，避免对通知连接使用事务池。

由数据库管理员提供独占的空库，或确认是原 ZEMS 专库。可在 psql 内按环境创建，已有数据库跳过此步。使用交互式密码输入避免泄露到命令行。

```sql
CREATE ROLE zems LOGIN;
\password zems
CREATE DATABASE zems OWNER zems;
```

为已有库做可恢复备份，停止旧采集器。检查 Client ID、Web 端口、用户单元名称冲突。按[首页](../README.md)填写[配置](../configs/README.md)后用普通用户安装。不要使用 sudo。安装器先检查配置、下载带哈希的运行依赖和安装本地 wheel，然后连接外接库升级到 head，维护月分区并清除超期数据。成功后复制原生可执行文件，注册并启用服务。输出的入口为回环地址时可用 SSH 转发。主机名绑定为通配符时使用实际主机地址访问。

服务端反代请转发根路径与 /api，保留 Host，支持 /api/v1/live 的 WebSocket Upgrade，将空闲超时设为大于 ZEMS_WS_IDLE_REFRESH_SECONDS（默认 20 秒）。配置 HTTPS 对应的 ZEMS_WEB_ORIGIN 和 ZEMS_SECURE_COOKIE。跨主机 Broker 建议使用 TLS。

## 文件清单

| 路径 | 用途和移除方式 |
| --- | --- |
| ~/.local/bin/zems | 静态 ELF 启动器，调用安装目录内的 Python。卸载器按安装时记录的校验值确认归属。 |
| ~/.local/share/zems/ | 应用专属目录。含 .venv、可能由 uv 下载的 python 和 python-bin、backend/migrations、frontend/dist、文档、update.sh、update.py、卸载器和安装标记。卸载器回收程序文件，请勿在这些子目录放个人资料。 |
| ~/.local/share/zems/configs/ | 生效配置、0600 机密、可选 PEM、布局模板、迁移配置和 unit 文件。可选择保留，重装优先使用保留的连接、模板和机密。 |
| ~/.config/systemd/user/ | zems.target、zems-web.service、zems-ingest.service、zems-clean.service 和 zems-clean.timer 的链接，另有 default.target.wants/zems.target。由安装器启用，卸载器停用并解除链接。 |
| 外接 PostgreSQL | 持久数据和会话。默认保留。卸载可选清除 ZEMS 表，数据库和登录角色由 DBA 管理。 |
| 用户 journal | systemd 管理的进程日志，按主机策略轮转。卸载器不影响其他日志。 |
| 解压目录 | 由操作者管理。安装后可移走或清除，注意其中的 secrets.env 副本。 |

安装时 uv 使用临时缓存，已有 uv、系统 Python 与数据库服务保持原样。未使用 systemd 的环境可执行 `./install.sh --no-systemd`，此时需分别托管 web、ingest，并且每分钟运行一次 maintain --retention-only。用户单元默认随该用户的服务管理器启动。无人登录也要运行时，检查 `loginctl show-user "$USER" -p Linger`，由管理员按主机策略决定是否启用 linger。安装器不更改登录策略。

## 调整历史保留期

管理员可从系统设置调整保留天数。网页保存的覆盖项优先，使用文件配置时先移除对应覆盖项，再编辑生效目录的 configs/zems.env，例如填写 `ZEMS_RETENTION_DAYS=30`。缩短周期前先确认备份，定时器每分钟启动的清理进程会立即读取新配置，删除窗口外的记录。延长周期只能保留仍在库中的数据和后续上报。发布版运行 `systemctl --user restart zems.target`，开发版重启 web 和 ingest 进程。使用 `zems check` 和页面底部的历史留存天数核对设置。

## 日常操作

```bash
bin=$HOME/.local/bin/zems
"$bin" --version
"$bin" check
systemctl --user status zems.target zems-web.service zems-ingest.service
systemctl --user list-timers --all zems-clean.timer
journalctl --user -u zems-ingest -u zems-web -u zems-clean -n 80 --no-pager
systemctl --user restart zems.target
"$bin" maintain --retention-only
"$bin" user observer --role viewer
```

用户名 2–64 位，可用小写字母、数字、点、下划线和连字符。密码 6–256 个字符，已有账号不会被覆盖。可用 `user admin --generate-file /受保护目录/初始口令` 生成一次性保存的随机密码文件，路径须尚不存在。妥善转存后移除明文副本。

| 症状 | 排查 |
| --- | --- |
| 服务运行但没有数据 | 看采集日志是否出现 Subscribed，检查主题、TLS、ACL、重复 Client ID 和 Bridge 清单，再按数据库指南查最近 received_at。空库首次启动需要等待设备发布。 |
| 设备状态未知 | 检查 bridge/state 是否到达。availability 和通信时间影响在线判断。 |
| 登录失败、WS 断开 | 检查浏览器实际 Origin、HTTPS、Cookie、反代 Upgrade 与会话是否过期。 |
| 历史为空或被截断 | 检查是否只有 retained 发布、时区、配置的保留期、32 指标限制及分区维护。 |
| 安装中途失败 | 先阅读 stderr。若已经生成安装标记，使用已解压包中的 ./uninstall.sh 清理程序并按需保留配置，然后重试。已提交的迁移不会因程序安装失败自动撤销。 |

## 在线更新

使用安装时的普通用户运行。无需 sudo、Git、Node、GitHub Token 或系统 Python。需要 uv、可访问 GitHub Releases 及附件下载站点、可访问配置的 Python 软件源。

```bash
~/.local/bin/zems update --check
~/.local/bin/zems update
```

第一条只检查版本。第二条显示当前版本、目标版本和发布说明链接，输入 y 才下载更新。也可运行 `~/.local/share/zems/update.sh`。没有后台自动更新任务。使用 `--no-systemd` 安装的用户应事先停止手工托管的 Web、采集及定期清理，更新完自行启动。

**从 v1.0.x 首次升级**时，先从 [最新正式版](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases/latest) 下载完整包和同名 .sha256，按首页校验并解压。在解压目录运行 `./update.sh --check` 和 `./update.sh`。脚本使用已有安装的 Python，在线抓取最新正式版。之后便可直接使用 zems update。

维护者可在源码仓库运行 [自动发布脚本](development.md#自动发布-github-release)。手动发布时需要将标签设为 vX.Y.Z，将构建生成的 `zems-X.Y.Z-linux-x86_64.tar.gz` 和同名 `.sha256` 一起上传，并在 GitHub 上设为 Latest。更新器跟随 releases/latest，按数字比较版本，不安装旧版或预发布标签。只下载对应完整包与校验文件。SHA256 用于校验附件一致性，发布来源依赖 GitHub 仓库和 HTTPS。

更新器先在安装目录下创建临时 .update-* 目录，校验下载包，在独立虚拟环境中安装依赖并检查配置、数据库连接和 Alembic 版本。配置文件 zems.env、web.json、secrets.env、room.jsonc（旧版 room.json 也保留）、证书以及数据库中的布局均沿用原值。程序自带的 systemd 模板、alembic.ini、配置说明及机密示例随版本更新。需要迁移时先按下文备份，再单独确认。迁移调用 zems migrate，包含按当前保留策略清理历史数据。

systemd 模式要求服务处于运行状态。预检查完成后才停服切换，重新加载用户 unit 并检查 Web、采集器和清理定时器状态。更新后运行 `zems --version`、`zems check` 并刷新页面，核对最新读数。

切换前出错不会替换现有程序。未尝试数据库迁移时，切换或启动失败会尝试恢复旧程序。开始迁移后若失败，服务保持停止，旧程序保存在 `~/.local/share/zems/.update-backup`，不会自动降级数据库。遇到断电或残留备份，先停服并备份整个安装目录，确认数据库版本后按下文恢复匹配的发布包和数据库，核实恢复成功后再清理残留目录。备份目录中的 zems 对应 ~/.local/bin/zems，其他路径相对安装目录。正常完成时自动删除临时文件与程序备份。

## 备份、换机与升级

1. 用 `systemctl --user stop zems.target` 停止发布服务。独立运行时停止 Web、采集及清理。保存配置和适配当前版本的发布包。机房布局可额外导出 JSON。
2. 在有 PostgreSQL 客户端的运维机上指定连接环境 PGHOST、PGPORT、PGUSER、PGDATABASE，使用受保护的密码文件或交互认证。用 `pg_dump -Fc -f zems.backup` 备份并用 `pg_restore -l zems.backup` 检查清单。备份包含用户和有效会话，须加密保管，按现场数据政策处理备份生命周期。
3. 同一外接库可直接复用。换库时先向目标空库执行 `pg_restore --exit-on-error --no-owner --no-acl -d "$PGDATABASE" zems.backup`，用目标对象所有者运行，再安装 ZEMS。不同主版本先在测试库演练恢复。不要把本机的 Socket 路径带到另一台服务器。
4. 同机手工重装时先卸载，保留数据库与配置。比较新版本模板，补齐保留目录中的新参数，然后安装新包。重装会更新迁移配置、systemd 模板和说明文件。确认登录、最新读数、空间绑定和清理定时器。回退时停服，恢复升级前的库到单独空库，切回旧版配置和发布包。
5. 从开发实例切换时，先停其独立进程与旧定时器。新版本支持继续连接原外部库，不迁移物理数据目录。不要同时运行两套采集器。

## 卸载

```bash
~/.local/share/zems/uninstall.sh
```

如为手工托管，请先自行停掉进程。两个问题都默认否，直接回车保留库和配置。选择清库时还须核对目标主机、数据库和 schema，按屏幕要求输入 `DELETE 库名.schema名`。确认后同一连接内执行 Alembic downgrade base，删除 ZEMS 表、分区、触发器、函数和迁移记录。该操作不可逆，包括账号和布局。脚本没有 DROP DATABASE 或删除角色的权限需求。第二个问题仅控制安装目录的 configs。保留配置时再次安装会自动复用，若要更换数据库请先编辑保留的 secrets.env。

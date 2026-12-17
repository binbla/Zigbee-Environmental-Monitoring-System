# 配置参考

源码使用根目录下的 configs，部署后使用 `~/.local/share/zems/configs`。所有路径由程序定位，切换工作目录不会改变配置。修改安装目录下的配置后，先运行 `~/.local/bin/zems check`，再执行 `systemctl --user restart zems.target`。检查命令会校验布局和数据库连接，Broker 的订阅结果请查采集日志。

## 连接与凭据

首次配置 PostgreSQL 时，按 [secrets.env.example](secrets.env.example) 中的步骤安装服务、创建账号和数据库、填写并验证连接。

把 secrets.env.example 复制成权限为 0600 的 secrets.env。文件采用 UTF-8 dotenv 格式，一行一个键值。字符串可用单引号，注释以 # 开头。禁止提交 secrets.env 或将其放进发布包。按从高到低的优先级依次读取显式构造参数、进程环境、secrets.env、zems.env、代码默认值。未知文件字段会触发校验错误。安装和卸载脚本会清除继承的 ZEMS_ 变量，避免把开发库当成部署目标。服务启动时请避免在 systemd 用户环境里另外定义这些变量。

| secrets.env 字段 | 用途和填写规则 |
| --- | --- |
| ZEMS_DATABASE_URL | 必填。SQLAlchemy 的 postgresql+psycopg URL，包含用户名、认证、主机、端口、专用库名和可选 TLS 参数。用户要能在专用 schema 创建表、分区、索引、函数和触发器，并拥有迁移创建的对象。 |
| ZEMS_MQTT_USERNAME | 可选的 Broker 登录名。未填时匿名连接。 |
| ZEMS_MQTT_PASSWORD | 与用户名配套的密码。环境文件支持变量插值，包含字面量 `${...}` 的值建议用进程环境直接注入。 |

TCP 与本地 Unix Socket 二选一。示例中的主机、占位密码、证书路径和库名均需替换。URL 中用户名和密码要分别做百分号编码，例如 @ 写成 %40。

```dotenv
ZEMS_DATABASE_URL='postgresql+psycopg://zems:REPLACE_ME@db.example.org:5432/zems?sslmode=verify-full&sslrootcert=/absolute/path/db-ca.pem'
# ZEMS_DATABASE_URL='postgresql+psycopg:///zems?host=/run/postgresql&port=5432'
```

## 常规参数

| zems.env 字段 | 默认值 | 影响 |
| --- | --- | --- |
| ZEMS_RETENTION_DAYS | 7 | 历史滚动保留天数，填写正整数，每天按 24 小时计算。例 30 表示保留最近 720 小时。覆盖采集、历史查询、最新值、来源事件及状态清理。 |
| ZEMS_MQTT_HOST | 127.0.0.1 | Broker DNS 名或 IP，省略协议和端口。 |
| ZEMS_MQTT_PORT | 1883 | 1–65535。按实际监听设置，TLS 时常用 8883。 |
| ZEMS_MQTT_BASE_TOPIC | zigbee2mqtt | 对应 Zigbee2MQTT 的 mqtt.base_topic。不可含空段、+ 或 #，程序追加 /#。 |
| ZEMS_MQTT_CLIENT_ID | zems-ingest | 持久会话标识。重启保持一致，同一 Broker 上的其他客户端须使用不同值。 |
| ZEMS_MQTT_SESSION_SECONDS | 86400 | 断线后请求 Broker 保存会话的秒数，60–604800。实际队列和时限受 Broker 限制。 |
| ZEMS_MQTT_TLS | false | true 启用服务端证书校验，需配合 TLS 端口。 |
| ZEMS_MQTT_CA_FILE | 未设置 | 默认使用系统 CA。可用绝对路径或相对 configs 的 PEM 文件。安装脚本复制 configs 顶层 *.pem，请只放需要的 CA。 |
| ZEMS_TELEMETRY_MODE | snapshot | 缓存发布用 snapshot。reported 还需当前 MQTT 连接的 Bridge 信息证明 cache_state=false。 |
| ZEMS_WEB_TITLE | ZEMS · 机房环境监测 | 浏览器标签页与登录页公开显示的标题，1–64 个字符。 |
| ZEMS_WEB_HOST | 127.0.0.1 | HTTP 绑定地址。0.0.0.0 会监听所有 IPv4 接口，浏览器要用真实主机名。 |
| ZEMS_WEB_PORT | 8765 | HTTP 和 WebSocket 共用的端口，1–65535。 |
| ZEMS_WEB_ORIGIN | 未设置 | 默认从请求协议和 Host 计算。使用反代时填写浏览器 Origin，含协议、域名及非默认端口，无路径。 |
| ZEMS_SECURE_COOKIE | false | HTTPS 下打开。纯 HTTP 下开启可能导致登录后无法保持会话。 |
| ZEMS_PREFER_AVAILABILITY | true | Bridge 在线时优先采用不早于最近通信的 availability。设为 false 忽略该状态，按通信时间判断。 |
| ZEMS_DEVICE_OFFLINE_SECONDS | 90 | 正整数。按通信时间判断时，距最近有效通信超过此秒数为离线，无记录为未知。 |
| ZEMS_METRIC_STALE_SECONDS | 90 | 正整数。按接收时间计算的读数有效秒数，总览均值和热力图共用。 |
| ZEMS_WS_IDLE_REFRESH_SECONDS | 20 | 1–86400 秒。无事件时重新计算并推送快照，同时检查登录会话。 |

Bridge 未在线时节点始终为未知。默认优先的 availability 没有独立超时，因此节点可能在线而读数已过期。上述四项由 Web 进程读取，修改后重启 Web 并刷新页面即可。

## 系统设置

管理员通过「系统设置」编辑网站标题、是否优先使用 availability、节点离线超时、读数有效期、WebSocket 空闲刷新间隔。保存后当前 Web 服务会推送新快照。已打开的登录页刷新后显示新标题。观察员使用相同的监控参数，无法访问设置接口。

Web 进程需要对 configs 目录有写权限。保存时以 0600 权限原子替换本机 `configs/web.json`，仅记录与启动默认值不同的字段。例如：

```json
{
  "web_title": "北区机房",
  "device_offline_seconds": 180
}
```

这些字段优先于启动时的环境变量和 dotenv 文件。未覆盖项沿用启动配置。点击「恢复默认值」后再保存会移除覆盖文件。必须手工恢复时，先停止 Web，备份并移走 web.json，再启动 Web。运行 `zems check` 可核对最终生效值。请勿在服务运行时同时手工编辑覆盖文件。

在线更新及保留配置重装都会保留 web.json，换机时随 configs 一起备份。数据库连接、MQTT、监听地址、认证及数据保留期仍通过部署配置管理。

## 其他文件与开发变量

- [room.json](room.json) 是主机房未保存时读取的模板。所有 JSON 字段和单位见[布局指南](../docs/room-layout.md)。持久布局存入数据库。
- [alembic.ini](alembic.ini) 的 script_location 指向迁移目录，prepend_sys_path 使源码包可导入，path_separator 使用系统路径分隔符。连接由 Python 配置提供。
- systemd/ 中 target 的 Wants 定义启动集合，PartOf 传播停止与重启。ExecStart 通过 %h 定位用户启动器，Restart 和 RestartSec 让失败进程等待 5 秒重启，UMask 限制新文件权限，NoNewPrivileges 禁止提权。清理任务为 oneshot，OnCalendar 每分钟触发，AccuracySec 为 1 秒。改 unit 后运行 `systemctl --user daemon-reload`。
- 源码专有的 frontend/vite.config.ts 配置 React 插件、开发时 /api 的 HTTP 与 WS 代理、图表与 Three.js 分块。修改 Web 端口后同步修改代理。frontend/tsconfig.json 指定 ES2022、DOM、ESNext、Bundler 模块解析、React JSX、严格检查、Node 类型和输入文件，跳过第三方声明检查，由 Vite 负责输出。frontend 根目录同名软链接供工具自动发现。
- ZEMS_TEST_DATABASE_URL 仅传给 pytest，用专用测试库。ZEMS_ROOT 由原生启动器指定应用根目录，源码默认从代码位置推导。两者不写入 dotenv 文件。构建依赖和版本由 pyproject.toml、uv.lock、frontend/package.json 和 package-lock.json 管理。

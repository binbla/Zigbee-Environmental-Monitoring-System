# 用户指南

## 从传感器到浏览器

下面以 **Arch Linux x86_64 单机部署**为例。第一次搭建建议先接一颗 SHT40，看到持续上报后再增加测点。已有 Zigbee 网络的用户可以从第 4 步检查 MQTT 消息，已经能收到带端点后缀的 JSON 时直接进入第 5 步。

平台与固件分别维护。本仓库包含 Web 控制台、采集器和数据库迁移。ESP-IDF 工程及 Zigbee2MQTT 转换器由 [binbla 的 ZEMS 固件仓库](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware) 管理。根目录的 `firmware/` 由 Git 忽略，可按下文单独克隆。以下步骤使用同一份固件和转换器。

### 1. 采购清单

| 物品                               | 起步数量 | 选型要点                                                                                     |
| ---------------------------------- | -------: | -------------------------------------------------------------------------------------------- |
| Waveshare ESP32-H2-Zero            |        1 | 已验证 4 MB Flash 版本，板载 USB Type-C 可烧录、供电和查看日志                               |
| SHT40 温湿度模块                   |        1 | 选择引出 SDA、SCL、VDD 和 GND 的 3.3 V I²C 模块。需要两个独立位置时可再接一颗                |
| ZBM-MG24 USB 协调器                |        1 | 选已刷 Zigbee Coordinator 固件的版本。现场验证组合为 EmberZNet 7.4.5.0 和 Zigbee2MQTT 2.14.4 |
| USB 数据线、短跳线、排针和稳定电源 |   各按需 | USB 线须支持数据传输。节点部署后持续供电                                                     |
| Linux 主机                         |        1 | 提供协调器 USB 接口，运行 Mosquitto、Zigbee2MQTT、ZEMS，PostgreSQL 也可部署到其他服务器      |

### 2. 连接硬件

断电后按表接线。两颗传感器使用相同地址时分别接两组引脚。同一组引脚上各传感器的 I²C 地址必须唯一。每组引脚在 ZEMS 中对应一个监测点。

| SHT40     | 第一个监测点（首颗 EP1） | 第二个监测点（首颗 EP33） |
| --------- | ------------------------ | ------------------------- |
| VDD / VCC | 3V3                      | 3V3                       |
| GND       | GND                      | GND                       |
| SDA       | GPIO0                    | GPIO4                     |
| SCL       | GPIO1                    | GPIO5                     |

检查模块是否带上拉。没有上拉的短线接法可将 SDA、SCL 各通过一只 4.7 kΩ 电阻接至 3.3 V。接好传感器后，把 ESP32-H2-Zero 接到烧录电脑，ZBM-MG24 接到运行 Zigbee2MQTT 的主机。两者可以使用同一台电脑。详细接线见[固件说明](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware#接线)。

### 3. 烧录 ESP32-H2

安装并激活 ESP-IDF 6.2.0，在平台仓库根目录执行以下命令。如果已有固件工作副本，直接进入其目录。可通过插拔 ESP 板前后对比串口列表确认烧录端口。示例中的 /dev/ttyACM0 仅指 ESP 开发板。[ESP-IDF 入门文档](https://docs.espressif.com/projects/esp-idf/en/stable/esp32h2/get-started/)

```bash
git clone https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware.git firmware/zems_esp32_h2_zero
cd firmware/zems_esp32_h2_zero
ls -l /dev/serial/by-id/
idf.py --version
idf.py set-target esp32h2
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

首次构建会下载锁定的组件。若无法进入烧录模式，按住 BOOT，按一下 RESET，再松开 BOOT。看到采样日志后按 Ctrl+] 退出监控，回到平台仓库根目录。蓝灯慢闪表示正在搜索网络。普通 RESET 保留配网信息。[固件构建与状态灯说明](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware#构建与烧录)

```bash
cd ../..
```

### 4. 启动 MQTT、配置网关并加入设备

#### 4.1 Mosquitto

以下命令用于新装的 Arch 主机。Mosquitto 是 MQTT 消息服务器。示例使用本机回环地址 127.0.0.1 和端口 1883。已有 Broker 时沿用其地址、认证和 TLS 参数，并同步填写 Zigbee2MQTT 和 ZEMS 的配置。[Mosquitto 监听配置](https://mosquitto.org/documentation/migrating-to-2-0/)

```bash
sudo pacman -S --needed mosquitto zigbee2mqtt
sudo systemctl enable --now mosquitto.service
systemctl is-active mosquitto.service
mosquitto_sub -h 127.0.0.1 -p 1883 -t 'zems-test/ping' -C 1 -v
```

在另一个终端发布测试消息。第一个终端应输出 `zems-test/ping ok` 并退出。

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 -t 'zems-test/ping' -m 'ok'
```

#### 4.2 Zigbee2MQTT

Zigbee2MQTT 独占协调器串口。运行 `ls -l /dev/serial/by-id/`，找到 ZBM-MG24 对应的串口，本机为 Silicon Labs CP2102N。Arch 软件包通过 `/var/lib/zigbee2mqtt/configuration.yaml` 链接到 `/etc/zigbee2mqtt/configuration.yaml`。其他安装方式使用实际数据目录。[Linux 安装文档](https://www.zigbee2mqtt.io/guide/installation/01_linux.html) · [协调器配置](https://www.zigbee2mqtt.io/guide/configuration/adapter-settings.html)

用 `sudoedit /etc/zigbee2mqtt/configuration.yaml` 编辑配置。下例适用于全新 Zigbee2MQTT 2.14.4 网络。替换 port 的完整路径。已有网络请备份原配置和网络数据，按现有 YAML 层级合并所需字段，保留原有 network_key、pan_id、ext_pan_id 和信道。GENERATE 仅用于新网络。

```yaml
version: 5
mqtt:
  server: mqtt://127.0.0.1:1883
  base_topic: zigbee2mqtt
serial:
  port: /dev/serial/by-id/替换为协调器的实际文件名
  adapter: ember
frontend:
  enabled: true
  host: 127.0.0.1
  port: 8080
advanced:
  enable_external_js: true
  network_key: GENERATE
  pan_id: GENERATE
  ext_pan_id: GENERATE
```

安装固件仓库附带的 [zems-zed.mjs](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware/blob/main/zigbee2mqtt/zems-zed.mjs)。转换器根据端点输出温度和湿度，配网时设置测量上报。外部 JavaScript 在网关进程内执行，使用已核对的版本。以下命令从平台仓库根目录运行。[外部转换器文档](https://www.zigbee2mqtt.io/advanced/more/external_converters.html)

```bash
sudo install -d -o zigbee2mqtt -g zigbee2mqtt -m 750 /var/lib/zigbee2mqtt/external_converters
sudo install -o zigbee2mqtt -g zigbee2mqtt -m 640 \
  firmware/zems_esp32_h2_zero/zigbee2mqtt/zems-zed.mjs \
  /var/lib/zigbee2mqtt/external_converters/zems-zed.mjs
sudo systemctl enable zigbee2mqtt.service
sudo systemctl restart zigbee2mqtt.service
sudo journalctl -u zigbee2mqtt.service -n 40 --no-pager
```

检查启动日志中协调器初始化、Broker 连接和转换器加载结果。远程服务器可用 `ssh -L 8080:127.0.0.1:8080 用户@服务器` 转发网关页面。

#### 4.3 添加第一个节点

1. 打开 http://127.0.0.1:8080 ，短时开启 **Permit Join**，给新节点上电或按 RESET。
2. 等待设备列表出现 ZEMS-ZED，确认 **Interview** 成功，随后关闭 Permit Join。节点绿灯常亮表示已入网且采样正常。
3. 已入网节点更新转换器后执行 **Reconfigure**。增加传感器后重启节点，先执行 **Interview** 再执行 **Reconfigure**。
4. 订阅设备消息，核对主题和字段。以下命令假设设备名称中没有斜杠。若使用分层名称，将加号换成完整设备名称。[配网文档](https://www.zigbee2mqtt.io/guide/usage/pairing_devices.html)

```bash
mosquitto_sub -h 127.0.0.1 -p 1883 -t 'zigbee2mqtt/bridge/state' -C 1 -v
mosquitto_sub -h 127.0.0.1 -p 1883 -t 'zigbee2mqtt/+' -C 3 -v
```

第一条应收到 online 状态。第二条应看到持续发布的设备 JSON，例如下面这一行。设备主题末段可能是 IEEE 地址或自定义名称。

```text
zigbee2mqtt/0x1051dbfffe68f4ef {"temperature_ep1":23.7,"humidity_ep1":46.2,"linkquality":112}
```

若串口已有读数但 MQTT 缺少测量字段，先检查转换器加载和 Reconfigure 结果。第二组引脚的首颗传感器使用 temperature_ep33 和 humidity_ep33。SHT40 提供温湿度，CO₂ 等指标需要对应的硬件和转换器输出。

### 5. 安装 ZEMS 并验证全链路

在 Arch 上运行 `sudo pacman -S --needed uv`。准备专用 PostgreSQL 14+ 数据库，按 [secrets.env.example](../configs/secrets.env.example) 中的说明完成安装、初始化、创建账号和连接测试。已有专库可直接填写 URL。**数据库账号用于 ZEMS 连接 PostgreSQL，网页管理员在迁移后单独创建。**

选择下面的发布包或源码方式之一。检查 [zems.env](../configs/zems.env) 的 ZEMS_MQTT_HOST、ZEMS_MQTT_PORT 和 ZEMS_MQTT_BASE_TOPIC 与网关一致，认证信息填写在权限为 0600 的 configs/secrets.env。首次安装时复制模板，已有配置直接编辑。每个数据源只启动一个采集器。

#### 5.1 使用 Linux x86_64 发布包

目标机需要普通用户、Bash、常用 Linux 工具、uv 和可访问的 Python 软件源。默认使用用户级 systemd。请准备**专用外接 PostgreSQL 14+ 数据库**和已有的 MQTT 5 Broker。ZEMS 不安装 PostgreSQL、Mosquitto、Zigbee2MQTT 或 Node，不操作串口。构建好的 React 页面、后端 wheel、迁移、配置模板、原生启动器和文档在同一个压缩包里。

```bash
# 将 X.Y.Z 替换为已下载的发布版本
release_dir=zems-X.Y.Z-linux-x86_64
sha256sum -c "$release_dir.tar.gz.sha256"
tar xzf "$release_dir.tar.gz"
cd "$release_dir"
install -m 600 configs/secrets.env.example configs/secrets.env
# 编辑 configs/secrets.env 和 configs/zems.env，确认指向正确的数据库和 Broker
./install.sh
~/.local/bin/zems user add admin
~/.local/bin/zems check
```

在浏览器打开检查输出的入口，默认 http://127.0.0.1:8765 。远程访问可从工作站运行 `ssh -L 8765:127.0.0.1:8765 用户@服务器`。首次建账号需要交互设置密码。已有账号在迁移后继续有效。没有默认密码。安装成功后请妥善移除解压目录里的机密副本。

其他用户管理命令如下。源码运行时使用 `uv run --locked zems` 替代 `zems`。

```bash
zems user add operator --role viewer
zems user passwd admin
zems user delete operator
```

新增和改密时隐藏输入，也可用 `--generate-file` 将随机密码保存到一个新的私有文件。改密和删除会撤销该用户的现有登录会话。删除时需输入用户名确认。

#### 发布版在线更新

```bash
~/.local/bin/zems update --check
~/.local/bin/zems update
```

更新器读取 [GitHub 最新正式版](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases/latest)，只升级到更高版本。保留数据库、布局和用户配置。遇到数据库迁移会再次确认备份。旧版仍使用 `docs/` 路径时须先执行一次性过渡，详见[在线更新和恢复](#在线更新)。

#### 5.2 从源码运行

先准备 Git、Node.js 和 npm。Arch 用户可执行 `sudo pacman -S --needed git nodejs npm`。从仓库根目录运行以下命令。uv 根据 .python-version 获取 Python 3.14。

```bash
uv sync --locked
# 仅首次创建配置时复制
install -m 600 configs/secrets.env.example configs/secrets.env
# 此处先填写数据库连接及 MQTT 配置，再继续
uv run --locked zems check
uv run --locked zems migrate
uv run --locked zems user add admin
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked zems web
```

在另一个终端进入同一目录，执行 `uv run --locked zems ingest`。长期运行时使用发布版的每分钟清理定时器。自行构建发布包时准备 C 编译器和静态 libc，执行 `./scripts/build-release.sh`，产物位于 dist/。维护者将版本提交推送至 main 后，可运行 `./scripts/release.sh` [自动发布 GitHub Release](developer-guide.md#自动发布-github-release)。

### 6. 在控制台验收

管理员在「系统设置」管理网站标题、副标题、Logo 旁标题、节点监控、历史保留、MQTT 采集和 Web 服务。网站与监控设置保存后立即应用，连接参数须重启对应服务。机密仅在服务器配置。详情见[配置参考](user-guide.md#系统设置)。

1. 打开 http://127.0.0.1:8765 ，使用网页管理员登录。发布版可通过 `journalctl --user -u zems-ingest -n 30 --no-pager` 查看采集日志，正常时会出现 `Subscribed to zigbee2mqtt/#`。
2. 在「设备节点」找到对应 IEEE 地址，展开设备，进入监测点并命名。确认温湿度和接收时间随新消息变化。
3. 回到首页，打开「布局编辑 → 监测点」，选择位置、绑定监测点、设置实际高度并保存。切换「热力」，选择指标。打开历史分析，确认最近 15 分钟出现观测记录。


## 配置参考

源码使用根目录下的 configs，部署后使用 `~/.local/share/zems/configs`。所有路径由程序定位，切换工作目录不会改变配置。修改安装目录下的配置后，先运行 `~/.local/bin/zems check`，再执行 `systemctl --user restart zems.target`。检查命令会校验布局和数据库连接，Broker 的订阅结果请查采集日志。

### 连接与凭据

首次配置 PostgreSQL 时，按 [secrets.env.example](../configs/secrets.env.example) 中的步骤安装服务、创建账号和数据库、填写并验证连接。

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

### 常规参数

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
| ZEMS_WEB_TITLE | ZEMS · 环境监测 | 浏览器标签页与登录页公开显示的标题，1–64 个字符。 |
| ZEMS_WEB_SUBTITLE | 环境监测系统 | 登录页和 Logo 下方的副标题，最多 96 个字符，留空隐藏。 |
| ZEMS_BRAND_TITLE | 空 | 登录页和控制台 Logo 旁标题及页脚名称，最多 64 个字符，留空跟随网站标题。 |
| ZEMS_WEB_HOST | 127.0.0.1 | HTTP 绑定地址。0.0.0.0 会监听所有 IPv4 接口，浏览器要用真实主机名。 |
| ZEMS_WEB_PORT | 8765 | HTTP 和 WebSocket 共用的端口，1–65535。 |
| ZEMS_WEB_ORIGIN | 未设置 | 默认从请求协议和 Host 计算。使用反代时填写浏览器 Origin，含协议、域名及非默认端口，无路径。 |
| ZEMS_SECURE_COOKIE | false | HTTPS 下打开。纯 HTTP 下开启可能导致登录后无法保持会话。 |
| ZEMS_PREFER_AVAILABILITY | true | Bridge 在线时优先采用不早于最近通信的 availability。设为 false 忽略该状态，按通信时间判断。 |
| ZEMS_DEVICE_OFFLINE_SECONDS | 90 | 正整数。按通信时间判断时，距最近有效通信超过此秒数为离线，无记录为未知。 |
| ZEMS_METRIC_STALE_SECONDS | 90 | 正整数。按接收时间计算的读数有效秒数，总览均值和热力图共用。 |
| ZEMS_WS_IDLE_REFRESH_SECONDS | 20 | 1–86400 秒。无事件时重新计算并推送快照，同时检查登录会话。 |

Bridge 未在线时节点始终为未知。默认优先的 availability 没有独立超时，因此节点可能在线而读数已过期。通过页面修改上述四项立即生效。

### 系统设置

管理员在「系统设置」管理 zems.env 中的常规参数。观察员无法访问设置接口。网站标题、副标题和 Logo 标题公开显示，留空的 Logo 标题自动跟随网站标题。

| 类别 | 应用时间 |
| --- | --- |
| 网站及节点监控 | 保存后立即推送至在线控制台，已打开的登录页刷新后更新。 |
| 历史保留期 | 立即更新查询范围，采集器下次处理消息时读取，清理程序下次运行执行。缩短时需确认，超期记录删除后无法恢复。 |
| MQTT 连接与遥测 | 保存后执行 `systemctl --user restart zems-ingest.service`。使用自定义 CA 时只填写已放入 configs 的 PEM 文件名。 |
| Web 监听、Origin 和 Cookie | 保存后执行 `systemctl --user restart zems-web.service`，按新地址访问。 |

手工托管时重启对应进程。网页不会调用 systemctl。数据库 URL、MQTT 用户名和密码只在服务器的 secrets.env 修改，接口只提供已配置标志。已有 MQTT 凭据时，为防止把凭据转发到未经批准的服务器，Broker 主机、端口、TLS 和 CA 同样只能在 zems.env 中修改。首次启用 MQTT 凭据前，将这四项需要保留的网页覆盖值移入 zems.env，并清除 web.json 中对应字段。

Web 进程需要对 configs 目录有写权限。保存时以 0600 权限原子替换本机 `configs/web.json`，仅记录与启动默认值不同的字段。例如：

```json
{
  "web_title": "北区监测空间",
  "device_offline_seconds": 180
}
```

这些字段优先于启动时的环境变量和 dotenv 文件。未覆盖项沿用启动配置。点击「恢复默认值」后再保存会移除覆盖文件。手工恢复时，先停止服务并备份 web.json，再更正配置。运行 `zems check` 可核对最终生效值。请勿在服务运行时同时手工编辑覆盖文件。

在线更新及保留配置重装都会保留 web.json，换机时随 configs 一起备份。恢复错误监听设置时，建议仅移除 web.json 中相关字段，避免意外缩短历史保留期。

### 其他文件与开发变量

- [room.jsonc](../configs/room.jsonc) 是未保存布局时读取的模板。支持 // 行注释、/* … */ 块注释和尾逗号。缺少此文件时兼容旧版 room.json。所有 JSONC 字段和单位见[布局指南](#空间布局)。持久布局存入数据库。
- [alembic.ini](../configs/alembic.ini) 的 script_location 指向迁移目录，prepend_sys_path 使源码包可导入，path_separator 使用系统路径分隔符。连接由 Python 配置提供。
- systemd/ 中 target 的 Wants 定义启动集合，PartOf 传播停止与重启。ExecStart 通过 %h 定位用户启动器，Restart 和 RestartSec 让失败进程等待 5 秒重启，UMask 限制新文件权限，NoNewPrivileges 禁止提权。清理任务为 oneshot，OnCalendar 每分钟触发，AccuracySec 为 1 秒。改 unit 后运行 `systemctl --user daemon-reload`。
- 源码专有的 frontend/vite.config.ts 配置 React 插件、开发时 /api 的 HTTP 与 WS 代理、图表与 Three.js 分块。修改 Web 端口后同步修改代理。frontend/tsconfig.json 指定 ES2022、DOM、ESNext、Bundler 模块解析、React JSX、严格检查、Node 类型和输入文件，跳过第三方声明检查，由 Vite 负责输出。frontend 根目录同名软链接供工具自动发现。
- ZEMS_TEST_DATABASE_URL 仅传给 pytest，用专用测试库。ZEMS_ROOT 由原生启动器指定应用根目录，源码默认从代码位置推导。两者不写入 dotenv 文件。构建依赖和版本由 pyproject.toml、uv.lock、frontend/package.json 和 package-lock.json 管理。

摄像头录像目录可通过 `ZEMS_CAMERA_STORAGE_DIR` 指定，默认位于安装根目录的 `data/cameras`。参见[摄像头配置与运行](#rtsp-摄像头)。

## 部署与恢复

### 安装前

PostgreSQL 新手可打开 [secrets.env.example](../configs/secrets.env.example)，按其中的 Ubuntu、Debian 或 Arch Linux 步骤准备数据库并验证连接。

目标机为 Linux x86_64，使用 glibc 和可运行用户服务的 systemd。请准备 Bash、tar、gzip、coreutils、uv 和访问 Python 包源的网络。Python 3.14 可由 uv 自动获取。首次安装需要网络。另需外接 PostgreSQL 14+ 和已有的 MQTT 5 Broker。仅需给采集账号订阅对应前缀的权限。数据库连接必须支持事务、DDL、分区与持久 LISTEN，避免对通知连接使用事务池。

由数据库管理员提供独占的空库，或确认是原 ZEMS 专库。可在 psql 内按环境创建，已有数据库跳过此步。使用交互式密码输入避免泄露到命令行。

```sql
CREATE ROLE zems LOGIN;
\password zems
CREATE DATABASE zems OWNER zems;
```

为已有库做可恢复备份，停止旧采集器。检查 Client ID、Web 端口、用户单元名称冲突。按[首页](../README.md)填写[配置](#配置参考)后用普通用户安装。不要使用 sudo。安装器先检查配置、下载带哈希的运行依赖和安装本地 wheel，然后连接外接库升级到 head，维护月分区并清除超期数据。成功后复制原生可执行文件，注册并启用服务。输出的入口为回环地址时可用 SSH 转发。主机名绑定为通配符时使用实际主机地址访问。

服务端反代请转发根路径与 /api，保留 Host，支持 /api/v1/live 的 WebSocket Upgrade，将空闲超时设为大于 ZEMS_WS_IDLE_REFRESH_SECONDS（默认 20 秒）。配置 HTTPS 对应的 ZEMS_WEB_ORIGIN 和 ZEMS_SECURE_COOKIE。跨主机 Broker 建议使用 TLS。

### 文件清单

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

### 调整历史保留期

管理员可从系统设置调整保留天数。网页保存的覆盖项优先，使用文件配置时先移除对应覆盖项，再编辑生效目录的 configs/zems.env，例如填写 `ZEMS_RETENTION_DAYS=30`。缩短周期前先确认备份，定时器每分钟启动的清理进程会立即读取新配置，删除窗口外的记录。延长周期只能保留仍在库中的数据和后续上报。发布版运行 `systemctl --user restart zems.target`，开发版重启 web 和 ingest 进程。使用 `zems check` 和页面底部的历史留存天数核对设置。

### 日常操作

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

### 在线更新

#### 旧文档布局的一次性过渡

仍使用旧 `docs/` 路径的已安装版本，其在线更新器会因发布包文档布局变更而拒绝新版包。首次升级请按以下步骤操作：

1. 停止服务，按[备份说明](#备份换机与升级)备份数据库、原配置和旧版发布包。若已有摄像头录像，也备份并保留录像目录，包括 `ZEMS_CAMERA_STORAGE_DIR` 指定的目录或默认的安装目录下 `data/cameras`。
2. 用原安装用户执行旧版卸载命令 `~/.local/share/zems/uninstall.sh`。对“清空数据库”和“删除配置”两项均回答 **N**，保留原数据库及 `configs/`。确认录像目录仍存在；如有需要，从备份恢复到原路径。
3. 校验并解压新版完整包，在解压目录执行 `./install.sh`，沿用保留的配置与数据库。安装后检查登录、采集及已有录像。

完成过渡后，新布局的发布包之间可使用下方的在线更新命令。

#### 常规在线更新

使用安装时的普通用户运行。无需 sudo、Git、Node、GitHub Token 或系统 Python。需要 uv、可访问 GitHub Releases 及附件下载站点、可访问配置的 Python 软件源。

```bash
~/.local/bin/zems update --check
~/.local/bin/zems update
```

第一条只检查版本。第二条显示当前版本、目标版本和发布说明链接，输入 y 才下载更新。也可运行 `~/.local/share/zems/update.sh`。没有后台自动更新任务。使用 `--no-systemd` 安装的用户应事先停止手工托管的 Web、采集及定期清理，更新完自行启动。

**从 v1.0.x 首次升级且不涉及上述旧文档布局过渡**时，先从 [最新正式版](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases/latest) 下载完整包和同名 .sha256，按首页校验并解压。在解压目录运行 `./update.sh --check` 和 `./update.sh`。脚本使用已有安装的 Python，在线抓取最新正式版。之后便可直接使用 zems update。

维护者可在源码仓库运行 [自动发布脚本](developer-guide.md#自动发布-github-release)。手动发布时需要将标签设为 vX.Y.Z，将构建生成的 `zems-X.Y.Z-linux-x86_64.tar.gz` 和同名 `.sha256` 一起上传，并在 GitHub 上设为 Latest。更新器跟随 releases/latest，按数字比较版本，不安装旧版或预发布标签。只下载对应完整包与校验文件。SHA256 用于校验附件一致性，发布来源依赖 GitHub 仓库和 HTTPS。

更新器先在安装目录下创建临时 .update-* 目录，校验下载包，在独立虚拟环境中安装依赖并检查配置、数据库连接和 Alembic 版本。配置文件 zems.env、web.json、secrets.env、room.jsonc（旧版 room.json 也保留）、证书以及数据库中的布局均沿用原值。程序自带的 systemd 模板、alembic.ini、配置说明及机密示例随版本更新。需要迁移时先按下文备份，再单独确认。迁移调用 zems migrate，包含按当前保留策略清理历史数据。

systemd 模式要求服务处于运行状态。预检查完成后才停服切换，重新加载用户 unit 并检查 Web、采集器和清理定时器状态。更新后运行 `zems --version`、`zems check` 并刷新页面，核对最新读数。

切换前出错不会替换现有程序。未尝试数据库迁移时，切换或启动失败会尝试恢复旧程序。开始迁移后若失败，服务保持停止，旧程序保存在 `~/.local/share/zems/.update-backup`，不会自动降级数据库。遇到断电或残留备份，先停服并备份整个安装目录，确认数据库版本后按下文恢复匹配的发布包和数据库，核实恢复成功后再清理残留目录。备份目录中的 zems 对应 ~/.local/bin/zems，其他路径相对安装目录。正常完成时自动删除临时文件与程序备份。

### 备份、换机与升级

1. 用 `systemctl --user stop zems.target` 停止发布服务。独立运行时停止 Web、采集及清理。保存配置和适配当前版本的发布包。空间布局可额外导出 JSON。
2. 在有 PostgreSQL 客户端的运维机上指定连接环境 PGHOST、PGPORT、PGUSER、PGDATABASE，使用受保护的密码文件或交互认证。用 `pg_dump -Fc -f zems.backup` 备份并用 `pg_restore -l zems.backup` 检查清单。备份包含用户和有效会话，须加密保管，按现场数据政策处理备份生命周期。
3. 同一外接库可直接复用。换库时先向目标空库执行 `pg_restore --exit-on-error --no-owner --no-acl -d "$PGDATABASE" zems.backup`，用目标对象所有者运行，再安装 ZEMS。不同主版本先在测试库演练恢复。不要把本机的 Socket 路径带到另一台服务器。
4. 同机手工重装时先卸载，保留数据库与配置。比较新版本模板，补齐保留目录中的新参数，然后安装新包。重装会更新迁移配置、systemd 模板和说明文件。确认登录、最新读数、空间绑定和清理定时器。回退时停服，恢复升级前的库到单独空库，切回旧版配置和发布包。
5. 从开发实例切换时，先停其独立进程与旧定时器。新版本支持继续连接原外部库，不迁移物理数据目录。不要同时运行两套采集器。

### 卸载

```bash
~/.local/share/zems/uninstall.sh
```

如为手工托管，请先自行停掉进程。两个问题都默认否，直接回车保留库和配置。选择清库时还须核对目标主机、数据库和 schema，按屏幕要求输入 `DELETE 库名.schema名`。确认后同一连接内执行 Alembic downgrade base，删除 ZEMS 表、分区、触发器、函数和迁移记录。该操作不可逆，包括账号和布局。脚本没有 DROP DATABASE 或删除角色的权限需求。第二个问题仅控制安装目录的 configs。保留配置时再次安装会自动复用，若要更换数据库请先编辑保留的 secrets.env。

## RTSP 摄像头

管理员在「系统设置 → 摄像头管理」配置设备信息、布局绑定和共享的 RTSP 连接参数。每台摄像头可配置最多 16 个命名通道。每个通道配置主码流、子码流或两者。资源路径可写成 `stream1&channel=1` 或 `/stream1&channel=1`。用「添加通道」建立通道，填写通道名称并分别配置主码流和子码流。RTSP 默认端口 554，RTSPS 默认端口 322。编辑时密码留空保留原值，输入新密码则覆盖。更换访问目标时需填入新密码。

旧配置升级后会显示「通道 1」，沿用原连接、布局绑定和录像源。首页每台设备显示一张卡片，卡片列出各通道的码流选择和播放按钮。多个通道可同时播放，每个通道同一时间在当前页面播放一路码流。支持主子码流的通道默认选子码流。切换清晰度会释放当前播放器的旧直播租约，同一个码流的其他观看者可继续播放。录像仍使用设备级来源，新增摄像头取首通道的主码流，缺少主码流时取子码流。

首页和管理列表可直接打开摄像头后台。默认管理地址为 `http://<摄像头地址>:80`，可覆盖为完整 HTTP 或 HTTPS URL。打开管理页的设备需要能直达该地址，ZEMS 的媒体中转用于直播。

在 ZEMS 主机安装带 libx264 的 FFmpeg，并确保主机能访问摄像头 RTSP 端口。首页点击播放后，服务端以 TCP 拉取 RTSP 并转成同源 HLS。浏览器只需要能访问 ZEMS。默认转码最高 1280×720、15 帧/秒，视频目标码率约 1.2 Mbps，无音轨。最多四路按需直播，空闲约 60 秒后停止。直播有数秒缓冲。

录像默认关闭。管理员开启某台摄像头的录像后，Web 服务持续采集并按约 60 秒切分 MP4，首页可查看最近的已完成分段。单个 Web 实例最多八路录像。默认写入安装目录的 `data/cameras`，可在 `configs/zems.env` 设置 `ZEMS_CAMERA_STORAGE_DIR` 指向专用磁盘上的私有目录。完成的录像按七天和约 10 GiB 的总量滚动清理，正在写入的分段不计入软上限。使用多进程或多台 Web 实例时，录像和媒体目录需要专用单实例或独立协调。删除配置立即撤销其媒体访问，历史文件由保留策略清理。备份或复用媒体目录时应与对应数据库一起管理。

## 空间布局

### 第一次布点

1. 用管理员登录首页，打开「布局编辑」。先在 JSONC 页导出当前布局留作备份。查看者可以切换图层。
2. 现场以门所在的前墙左下角地面为原点，向右量 X、向后墙量 Y、向上量 Z。全部使用米。先改房间宽、深、高，再拖动物件或填写精确坐标。缩小房间前先把边缘物件移入新范围。
3. 初始模板按 8 × 6 × 3 m 绘制，两排各三柜，前排左侧为交换机柜。数量和尺寸是设计示例。柜体坐标是**底面中心**，监测点坐标是测量点。检查走道与离墙距离，系统校验边界，允许物件相互重叠。
4. 打开监测点页，在「门口上方」和「空调上方」分别绑定对应监测点，保存后观察温湿度。设备详情可以重命名 ESP 设备，监测点详情可以重命名监测点。图上优先显示监测点名称，尚未命名时显示位置标签。
5. 每个监测点的每种指标取支持该指标的活动来源中编号最小的 Endpoint。该来源缺测时保留空值。详情列出全部来源，标记参与绘图的指标。

旧版布局的 sensor_id 在读取时按所属监测点转换，保存后写入版本 2。已有多个位置关联同一监测点时，保留第一个绑定，其他位置保留坐标并显示灰色标记。导入旧版文件时请先处理重复绑定。跨库导入旧版文件前也要清空 sensor_id。

| 布点 | 现场参考 IEEE / Endpoint | 初始位置 (x, y, z) |
| --- | --- | --- |
| 门口上方 | 0x1051dbfffe690bd6 / EP1 | (0.95, 0.27, 2.35) |
| 空调上方 | 0x1051dbfffe68f4ef / EP1 | (0.30, 3.00, 2.35) |

发布模板的 channel_id 均为空。**跨库导入先清空全部 channel_id**，然后根据现场 IEEE 和 Endpoint 重新选择。不同库的同一个数字可能指向另一台设备。硬件重新枚举后也应检查绑定。整库恢复会保留原有 ID。

### 看图

「实体」适合核对机柜和空间，「透视」使用半透明材质，「热力」按选中指标着色。可独立切换显示名称、监测点标记和实时读数。3D 默认以 45° 透视视角打开，可切换平面图。小屏默认平面，3D 加载或渲染失败时回退平面。

#### 切换相机操作

3D 画面左上角可以选择「经典环绕」或「自由飞行」。默认自由飞行，浏览器通过 localStorage 的 zems-camera-mode 记住选择。切换操作方式会回到 45° 总览，不改变布局和监测点。平面图下点击「切换 3D」后可选相机。

**经典环绕** 使用正交投影，适合查看物件相对位置。左键拖动绕观察中心旋转，右键平移，滚轮朝指针位置缩放。单指环绕，双指平移或缩放。聚焦画布后 WASD 沿水平面平移相机和观察中心，空格上升，Shift 下降，Esc 退出。

**自由飞行** 使用透视投影，适合进入房间观察局部。

点击 3D 画布或用 Tab 聚焦后，W/S 沿视线前进、后退，低头前进会降低高度。A/D 沿镜头左右平移，空格和 Shift 始终竖直上升、下降。组合键可斜向飞行。旋转时保持画面正立。按 Esc、点击其他区域或切换窗口会停止移动。未绑定的布点显示灰色标记，关闭名称后只保留标记。

按住左键拖动可原地转头，松开即停止。右键拖动平移，滚轮调整镜头倍率。选择「进入室内」可从靠近前墙的位置平视场景。自由飞行不检测碰撞，可以穿过墙面和物件。触摸屏用单指转头、双指平移或捏合缩放。转到地面下方时自动隐藏底板。工具栏的「视角」可直接切换到顶视、正视、侧视或 45° 总览，选好后仍能继续拖动。点击准星会重新居中，恢复 45° 和适合窗口的缩放比例。实时读数更新或切换实体、透视、热力模式时保留观察位置。

#### 三维体积和水平切片

进入「热力」后选择指标。目录中能匹配插值模型且已发现活动来源的指标会自动出现在列表中。空间标记显示所选指标的实测值。右侧仍能查看其他指标。场景仅纳入在线、未退役、ZEMS_METRIC_STALE_SECONDS（默认 90 秒）内的非 retained 主来源读数。明确上报按观测时间判断，未验证快照按接收时间判断。

- 三维体积模式支持旋转视角。浏览器按房间真实尺寸构造体素网格，默认约 10 cm 采样，按总体积和单轴上限调节。WebGL 沿从相机出发的透视射线逐步累积颜色和透明度。
- 水平切片按 0.05 m 调节高度，三维视图在指定的物理高度绘制截面。平面图显示同一截面的俯视投影。
- 显示半径默认 1 m。距最近有效测点越远越透明，半径外留空。滑块改变显示范围，保留各测点原有的插值权重。体积模式的不透明度对应单位路径的吸收比例。
- 颜色从蓝、青到黄绿、橙红。图例端点来自每种指标独立的 scale_min 和 scale_max。超出色阶的值使用端点颜色。色阶属于可视化参数，不代表安全阈值。

第一版采用反距离平方加权。在房间坐标系中计算三维欧氏距离 d，以 1/d² 为权重求各点读数的加权平均。查询位置恰好落在测点上时取原值，重合测点取平均。空间估计依赖距离，无法表达气流方向、机柜阻隔或未布点热源。屏幕上的颜色表示空间估算，数据库只保存传感器观测。参考 [ArcGIS 的 IDW 方法说明](https://pro.arcgis.com/en/pro-app/2.9/help/analysis/geostatistical-analyst/how-inverse-distance-weighted-interpolation-works.htm)。

### 用 JSONC 描述空间

[完整模板](../configs/room.jsonc) 可直接导入。支持 UTF-8 编码的 .jsonc 和旧 .json 文件，最大 200 KB。允许 // 行注释、/* … */ 块注释和尾逗号，键和字符串仍须双引号。首次读取优先使用 room.jsonc，缺失时回退到 room.json。网页导出文件名为 zems-room.jsonc。以下最小例子放一台机柜和一个尚未绑定的监测点。

```jsonc
{
  // 尺寸和坐标单位均为米
  "version": 2,
  "room": {"name": "主监测空间", "width": 8, "depth": 6, "height": 3},
  "objects": [
    {"id": "rack-1", "kind": "rack", "name": "计算柜", "x": 3, "y": 2, "z": 0,
     "width": 0.8, "depth": 1.2, "height": 2, "rotation": 0}
  ],
  "probes": [
    {"id": "top-1", "name": "柜顶", "channel_id": null, "x": 3, "y": 2, "z": 2.1}
  ]
}
```

| 字段 | 校验与含义 |
| --- | --- |
| version / room | 格式版本 2。房间 width、depth 为 1–60，height 为 1–20。 |
| objects / probes | 两个数组均必填，可为空。最多 100 个物件、256 个布点（含未绑定位置）。新旧版布局共用此限制。 |
| id / name | 物件和监测点的 id 全局唯一，1–40 位 ASCII 字母、数字、下划线或连字符，首字符为字母或数字。所有 name 去首尾空格后 1–50 字符。 |
| x / y / z | 非负有限坐标，物件 z 默认 0，监测点三轴均必填。位置和完整外形必须在房间内。 |
| kind | door 门、ac 空调、rack 服务器柜、switch 交换机柜、desk 桌子、chair 椅子、kvm_cart 移动 KVM、fan 风扇。 |
| width / depth / height / rotation | 物件每边 0.03–60 米，绕竖轴旋转 0、90、180 或 270 度，默认 0。90 和 270 度会交换占地宽深。 |
| channel_id | 当前库 channels.id 的正整数或 null。绑定必须存在，同一监测点只能出现一次。 |

风扇为竖直的圆形扇体。编辑器中的直径同步设置 width 和 height，厚度对应 depth，z 为扇体下沿离地高度。旧布局宽高不同时按较小值绘制圆形，重新设置直径即可同步宽高。

不接受额外字段。在 JSONC 页导入或编辑后直接保存，切回其他页前先提交修改。导入导出的文件只含布局及注释。保存后可继续编辑原文，表单修改会按字段更新。删除物件时内部注释随物件删除。旧版 version 1 转换绑定时会重新生成布局，不保留原文。API 读取返回 revision 和 layout，保存时需连同读到的 revision 一起 PUT。409 表示他人先保存了新版本，先备份草稿再刷新合并。422 时检查边界、绑定、重复 ID 和类型。数据库已有 main 布局时修改模板不会覆盖它，恢复模板可通过 JSONC 导入并保存。

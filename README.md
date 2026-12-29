# ZEMS · 环境监测

ZEMS 将 Zigbee2MQTT 的多端点环境指标数据存入 PostgreSQL，在同一个 Web 入口提供实时总览、设备层级、历史统计和可编辑空间模型。一个监测点在图上绑定一个位置，温度和湿度分别统计。采集器可以在 Web 停机期间继续写入。

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Release](https://img.shields.io/github/v/release/binbla/Zigbee-Environmental-Monitoring-System)](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases)

![](/images/overview.png)



```text
SHT40 → ESP32-H2 → Coordinator → Zigbee2MQTT → Mosquitto
                                                 ↓ MQTT 5
                                            zems ingest
                                                 ↓ 事务
                  浏览器 ← HTTP / WebSocket ← zems web ↔ PostgreSQL
                                                           ↑
                                       zems-clean.timer → 按配置清理
```

摄像头由管理员在系统设置中登记和绑定监测点，控制台支持按需直播和录像。参见 [RTSP 摄像头部署](docs/development.md#rtsp-摄像头)。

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

在 Arch 上运行 `sudo pacman -S --needed uv`。准备专用 PostgreSQL 14+ 数据库，按 [secrets.env.example](configs/secrets.env.example) 中的说明完成安装、初始化、创建账号和连接测试。已有专库可直接填写 URL。**数据库账号用于 ZEMS 连接 PostgreSQL，网页管理员在迁移后单独创建。**

选择下面的发布包或源码方式之一。检查 [zems.env](configs/zems.env) 的 ZEMS_MQTT_HOST、ZEMS_MQTT_PORT 和 ZEMS_MQTT_BASE_TOPIC 与网关一致，认证信息填写在权限为 0600 的 configs/secrets.env。首次安装时复制模板，已有配置直接编辑。每个数据源只启动一个采集器。

#### 5.1 使用 Linux x86_64 发布包

目标机需要普通用户、Bash、常用 Linux 工具、uv 和可访问的 Python 软件源。默认使用用户级 systemd。请准备**专用外接 PostgreSQL 14+ 数据库**和已有的 MQTT 5 Broker。ZEMS 不安装 PostgreSQL、Mosquitto、Zigbee2MQTT 或 Node，不操作串口。构建好的 React 页面、后端 wheel、迁移、配置模板、原生启动器和文档在同一个压缩包里。

```bash
sha256sum -c zems-1.8.0-linux-x86_64.tar.gz.sha256
tar xzf zems-1.8.0-linux-x86_64.tar.gz
cd zems-1.8.0-linux-x86_64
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

更新器读取 [GitHub 最新正式版](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases/latest)，只升级到更高版本。保留数据库、布局和用户配置。遇到数据库迁移会再次确认备份。旧版没有 update 命令时，解压并校验新版完整包后，在解压目录运行 `./update.sh`。详见[在线更新和恢复](docs/deployment.md#在线更新)。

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

在另一个终端进入同一目录，执行 `uv run --locked zems ingest`。长期运行时使用发布版的每分钟清理定时器。自行构建发布包时准备 C 编译器和静态 libc，执行 `./scripts/build-release.sh`，产物位于 dist/。维护者将版本提交推送至 main 后，可运行 `./scripts/release.sh` [自动发布 GitHub Release](docs/development.md#自动发布-github-release)。

### 6. 在控制台验收

管理员在「系统设置」管理网站标题、副标题、Logo 旁标题、节点监控、历史保留、MQTT 采集和 Web 服务。网站与监控设置保存后立即应用，连接参数须重启对应服务。机密仅在服务器配置。详情见[配置参考](configs/README.md#系统设置)。

1. 打开 http://127.0.0.1:8765 ，使用网页管理员登录。发布版可通过 `journalctl --user -u zems-ingest -n 30 --no-pager` 查看采集日志，正常时会出现 `Subscribed to zigbee2mqtt/#`。
2. 在「设备节点」找到对应 IEEE 地址，展开设备，进入监测点并命名。确认温湿度和接收时间随新消息变化。
3. 回到首页，打开「布局编辑 → 监测点」，选择位置、绑定监测点、设置实际高度并保存。切换「热力」，选择指标。打开历史分析，确认最近 15 分钟出现观测记录。

## 文档索引

| 想完成的事                                 | 阅读位置                            |
| ------------------------------------------ | ----------------------------------- |
| 填写连接参数、TLS、反代与 Cookie           | [配置手册](configs/README.md)       |
| 修改机柜、绑定门口与空调探头、理解热力图   | [空间布局指南](docs/room-layout.md) |
| 理解表、索引、时间语义和清理范围           | [数据库设计](docs/database.md)      |
| 修改采集、API 或页面，运行测试，编译发布包 | [开发指南](docs/development.md)     |
| 部署、健康检查、备份、升级、恢复和卸载     | [运维手册](docs/deployment.md)      |

历史默认保留七天，通过 configs/zems.env 的 ZEMS_RETENTION_DAYS 调整。Bridge 管理消息用于识别设备和展示状态，尚未开放配网、移除或 OTA 控制。热力视图支持按指标选择三维体积或水平切片。热力颜色表示局部观测和估算，不能替代告警或实测。

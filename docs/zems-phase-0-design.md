# ZEMS Phase 0 现状分析与总体设计

> 本文是早期方案存档。当前实现、有效路径和版本请从[项目首页](../README.md)查阅。

2026-12-15 · Arch Linux · 现场证据来自固件源码、已安装软件及 Zigbee2MQTT 系统日志。数据获取层的实际部署与滚动七天保留策略见 [后端 README](../backend/README.md)。

## 1. 现场数据契约

工作区包含独立的固件 Git 仓库 [firmware/sht40_test](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware)。工作区根目录目前没有有效的 Git 元数据，后续后端和前端应位于固件仓库外。固件仓库的工作树检查前后均干净。已安装的 Zigbee2MQTT 版本为 **2.14.4**，其 systemd 单元使用 `/var/lib/zigbee2mqtt`。`/etc/zigbee2mqtt/zems-zed.mjs` 与仓库中的 [External Converter](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware/blob/main/zigbee2mqtt/zems-zed.mjs) 采用相同的测量转换逻辑。仓库版额外包含绑定和 3 秒上报配置，系统副本没有该函数。部署配置及 Zigbee2MQTT 数据目录当前不可读，实际加载的转换器副本和已经应用的设备配置仍需现场核对。

从最近 12,000 条 Zigbee2MQTT journal 记录中提取到 **400 条温湿度 MQTT 发布日志**。下表时间为发布日志的北京时间。属性上报与紧邻的同设备发布记录按 IEEE 地址核对。

| 发布时间     | MQTT Topic                       | 原始 JSON 内容（保留字段和值）                                     | 此次 Zigbee 上报      |
| ------------ | -------------------------------- | ------------------------------------------------------------------ | --------------------- |
| 17:49:31.369 | `zigbee2mqtt/0x1051dbfffe68f4ef` | `{"humidity_ep1":53.33,"temperature_ep1":16.45,"linkquality":224}` | EP1 温度，原始值 1645 |
| 17:49:31.737 | `zigbee2mqtt/0x1051dbfffe68f4ef` | `{"humidity_ep1":53.31,"temperature_ep1":16.45,"linkquality":220}` | EP1 湿度，原始值 5331 |
| 17:49:32.944 | `zigbee2mqtt/0x1051dbfffe690bd6` | `{"humidity_ep1":52.76,"temperature_ep1":16.59,"linkquality":220}` | EP1 温度，原始值 1659 |
| 17:49:33.071 | `zigbee2mqtt/0x1051dbfffe690bd6` | `{"humidity_ep1":52.78,"temperature_ep1":16.59,"linkquality":228}` | EP1 湿度，原始值 5278 |

两台设备分别对应 202 条与 198 条发布记录。发布数据含两个测量属性和 `linkquality`，本批样本未见 `last_seen` 或采样时间。采样周期约 2 秒，固件的 Zigbee 属性刷新周期约 1 秒，仓库版转换器将测量上报的最短和最长间隔都配置为 3 秒，日志中的相邻同类上报约间隔 3 秒。测量因采样故障暂停上报时，MQTT 状态中可能继续出现旧值。连续两次温度上报的值也可能完全相同，按值是否变化无法识别新鲜度。参见 [固件说明](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware#端点与测量数据)、[Zigbee2MQTT 2.14.4 发布实现](https://github.com/Koenkk/zigbee2mqtt/blob/2.14.4/lib/controller.ts)和 [缓存配置](https://www.zigbee2mqtt.io/guide/configuration/all-settings.html#cache-state)。

| 测量     | Cluster / Attribute                           | MQTT 字段           | MQTT 单位和有效范围 |
| -------- | --------------------------------------------- | ------------------- | ------------------- |
| 温度     | `0x0402 / 0x0000`，`msTemperatureMeasurement` | `temperature_ep<N>` | °C，-40～125        |
| 相对湿度 | `0x0405 / 0x0000`，`msRelativeHumidity`       | `humidity_ep<N>`    | % RH，0～100        |

转换器已执行百分之一单位换算。ZEMS 从字段名称映射 Cluster 和 Attribute，读取 `bridge/devices` 后可用端点输入 Cluster 补充或核对能力。端点 ID 先校验为 1～224，再以 `(endpoint_id - 1) >> 5` 得到 Channel ID。低五位只用于解释一次端点分配。EP1 和 EP32 对应 Channel 0，EP33 对应 Channel 1，EP224 对应 Channel 6。当前日志确认两台设备均有 EP1。EP33 和 EP224 经转换器测试验证。参见 [端点分配源码](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware/blob/main/components/zigbee_manager/endpoints.c#L10)。

直接连接 `127.0.0.1:1883` 和 `127.0.0.1:5432` 均被运行环境拒绝，系统返回 `Operation not permitted`。发布日志能证明 Zigbee2MQTT 生成了上述消息，订阅端 QoS、retain 标志、Bridge 快照、Broker 会话恢复和 PostgreSQL 服务状态仍需现场确认。Bridge 能力以下游安装版本、源码和官方协议为设计依据。

## 2. 独立数据获取层

Mosquitto 提供发布、订阅、QoS、保留消息和会话能力。可获取哪些设备字段、可执行哪些网络操作，由 Zigbee2MQTT 的 MQTT 接口定义。长期历史由 ZEMS 摄取后持久化。设备清单和 Bridge 状态通常通过订阅获取，Interview、Permit Join、Rename 等使用 Bridge request/response 主题。第 5 节列出操作契约和可用性依据。 [Mosquitto MQTT](https://mosquitto.org/man/mqtt-7.html)、[Zigbee2MQTT MQTT 接口](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html)

获取层独立于页面运行，即使无人登录也持续记录。订阅覆盖整个 Zigbee2MQTT 前缀，在持久化前识别消息所属域，并按不同用途保留数据。

| 消息域                           | 持久化用途                                                                                                                          |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| 设备遥测                         | 温湿度进入统一历史表。已识别的结构化扩展字段如 `linkquality`、可用时的 OTA 状态进入版本化设备状态，保留字段各自的来源和新鲜度语义。 |
| 设备登记及拓扑                   | 保存 IEEE、alias、型号、端点和 Cluster 的当前清单，以及登记或能力变更历史。                                                         |
| 设备可用性与 Bridge 状态         | 保存设备及 Bridge 的当前状态、必要的状态迁移和经过白名单处理的健康信息。                                                            |
| 设备事件与管理回执               | 已识别的入网、离网、Interview 事件与 ZEMS 发起操作的回执进入事件记录。支持去重和有限留存周期。                                      |
| 新增的结构化设备字段             | 有界记录字段和类型，诊断模式可保留经过清理的样本，待接入映射后可成为正式指标。                                                      |
| 未匹配主题、高频调试流与敏感内容 | 分类计数及有限诊断。Bridge 配置、凭据、密钥和网络备份排除在数据源持久化之外。                                                       |

数据获取层的独立验收包括验证各类记录可通过 SQL 查询、初次订阅的 retained 快照能够建档、服务重启能恢复连接、故障不会制造虚假样本。REST 和 WebSocket 以数据库及已提交的事件为数据来源。页面打开、刷新或重连均无需向 Zigbee2MQTT 拉取测量历史。

### 接入与数据可靠性

`Zigbee2MQTT → Mosquitto → MQTT Consumer → 接入服务 → PostgreSQL → 事件分发 → WebSocket → 浏览器`。Mosquitto 是 ZEMS 的 MQTT 接入点。FastAPI 通过 lifespan 管理一个 paho-mqtt 2.x 客户端，启用自动重连和退避。MQTT 回调只封装 topic、payload、标志及 UTC 接收时间，交给有界处理队列。初期使用一个后端工作进程，以便共享订阅、Bridge 响应等待表及 WebSocket 管理器。

- 订阅可配置前缀的 `<base>/#`，当前现场前缀为 `zigbee2mqtt`。先识别保留的 `bridge/` 子树，再匹配设备的完整主题或其 availability 主题。Bridge 状态、设备清单和响应分别路由。命令、分组、未知主题及属性镜像忽略。设备 topic 可以包含多段，用完整路径查 `bridge/devices` 的 alias→IEEE 索引。直接 IEEE topic 可立即接入符合 ZEMS 字段契约的设备。若消息携带 `device.ieeeAddr`，与已知映射冲突时隔离。未知别名只在有界暂存期内等候清单，避免误绑定和无限积压。Bridge 字段按白名单读取。 [MQTT Topics and Messages](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html)
- 支持两种明确的发布语义。**状态快照**模式适用于现场当前行为，为每个指标保存最新观察值及 `snapshot_unverified` 质量，允许在历史中选择查看快照记录。只有实际证明按字段增量发布后才启用**测量上报**模式，使用 `reported` 质量并参与常规采样覆盖率和断更判定。温湿度历史与统计均公开质量和时间来源。相同值的独立上报全部保留。订阅初始的 retained 遥测只用于初始化快照，不续期或写成新的历史测量。若需要证明按字段增量发布，先评估 Zigbee2MQTT 缓存选项对现有集成的影响，使用隔离实例验证后再决定是否调整现场配置。 [Zigbee2MQTT 缓存配置](https://www.zigbee2mqtt.io/guide/configuration/all-settings.html#cache-state)
- 订阅请求 QoS 1，实际交付仍受发布端 QoS 限制。QoS 1 使用固定的 ZEMS 专用 Client ID、持久会话及手动 ACK。事务提交后才 ACK，有效消息在同一事务写入历史、最新值和事件，非法消息记录有界诊断后 ACK，暂时性数据库故障则保留未确认消息并带退避重连。MQTT 5 优先在现场验证，以 Receive Maximum 约束未确认 QoS 1 入流。对队列满、会话丢失和 QoS 0 掉包单独计数，有告警时明确显示接入中断。 [Mosquitto MQTT](https://mosquitto.org/man/mqtt-7.html)、[Paho Python](https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html)
- 重复优先用上游稳定消息 ID 去重。现场 payload 缺少该 ID，QoS 1 接收账本只在可确认的会话范围内用 DUP、包 ID 和载荷摘要识别重投，正常复用的包 ID 覆写账本槽位。新连接须防止前一连接遗留任务误发 ACK。跨会话、QoS 0 或证据有歧义时保留观察记录，允许标记疑似重投。不会通过全局 payload 哈希删除合法的等值上报。
- 分别保留 `sampled_at`（现场当前为空）、`bridge_seen_at`（仅在可信 `last_seen` 存在时）和 `received_at`。生成用于查询的 `observed_at` 和 `time_source`。对可靠的字段采样时间优先使用采样时间，确认增量上报时可退回 Bridge 见报时间，再退回接收时间。状态快照使用观察时间，Bridge 时间更新设备的通信视图。延迟或乱序消息可入历史，当前值只在同质量序列内按时间及接收顺序推进。缺少上游时间时无法恢复源端顺序。 [Zigbee2MQTT last_seen](https://www.zigbee2mqtt.io/guide/configuration/all-settings.html#last-seen)
- 设备可用性存储来源、状态和时间。Bridge 正常时结合 availability 和可靠的通信时间判断。Bridge 或 MQTT 不可达时将受影响设备标为未知并展示数据链路故障，避免大批误报离线。设备在线与某项测量新鲜度分别计算。 [Device Availability](https://www.zigbee2mqtt.io/guide/configuration/device-availability.html)
- 收包限制大小，严格解析 JSON 对象，拒绝重复键、非法端点、非有限值、布尔值或越界值。混合消息只接纳合法字段，未知字段和错误计数。原始 topic 通过单消息信封索引保留。原始 payload 默认关闭，诊断开启时按字节和保留期限制；桥接配置和凭据不进入历史或诊断。

## 3. PostgreSQL 模型与约束

| 实体                                                  | 关键字段及关系                                                                                                                                              |
| ----------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `users` / `sessions`                                  | 规范化用户名唯一，Argon2id 密码哈希，角色和禁用状态。会话记录令牌哈希、有效期和撤销时间。                                                                   |
| `devices`                                             | 规范化 IEEE 地址唯一，业务名称、厂商、型号、首次发现、最近通信、状态来源和归档时间。设备 alias 和 Bridge registry 作为接入元数据维护。                      |
| `channels`                                            | `(device_id, channel_id)` 唯一，Channel ID 0～6，保存业务名称和描述。                                                                                       |
| `sensors`                                             | 一行对应一个端点实例，具有业务 UUID、Device、Channel、Endpoint ID、名称、启用时间、退役时间。每台设备每个 Endpoint 最多一个在役实例。组合外键保证归属一致。 |
| `sensor_metrics`                                      | `(sensor_id, measurement_type)` 唯一，保存单位、有效范围和预期上报间隔。指标状态及最新值保留来源、时间和质量。                                              |
| `measurements`                                        | 统一历史表。带 metric、sensor、device、channel、value、质量、三类时间和消息信封引用。组合外键保证冗余的查询维度与指标归属一致。                             |
| `zigbee_registry` / `device_states` / `source_events` | 可独立追踪 Bridge 设备登记、设备与接入状态、拓扑变更和管理回执。结构化扩展状态使用有版本的字段定义。                                                        |
| `mqtt_receipts` / `realtime_events`                   | 会话接收账本及收包信息。持久实时事件保存序号、实体、类型、版本与提交时间，按较短保留期清理。                                                                |
| 后续 Phase                                            | 告警规则及事件、机房及平面图、分区、传感器空间布点、3D 资产引用，以及网络管理操作审计。                                                                     |

设备、Channel 和传感器分别保存业务名称，自动发现仅更新受管元数据。清单可以按已完成 Interview 的 ZEMS 端点提前创建指标，合法遥测可补充发现。成功清单明确显示某端点消失或能力发生变化时，可以退役对应实例，并在端点重新出现时分配新实例。能力相同的端点在重启后换了物理探头，现有协议没有观察依据。业务 API 提供显式换绑，在单事务退役旧实例并创建新实例，保留历史及原有空间布点记录的有效期。换绑登记生效时间，具有可信上游时间的晚到数据归入对应有效期。缺少该时间且处在切换窗口的堆积数据应隔离或标记不确定。选定切换窗口时先暂停目标维度接入并处理已有积压。业务删除采用归档并抑制自动重建，支持显式恢复，历史仍可查询。

历史索引使用 `(sensor_id, observed_at DESC, id)`、`(device_id, observed_at DESC, id)`、`(channel_id, observed_at DESC, id)`。最新值独立于历史查询。按两个指标每 3 秒各一次计算，一个满载端点每天最多约 57,600 个上报观察值，30 天约 173 万行。Phase 1 起按 UTC 观察时间范围规划月分区，自动提前创建下一分区，监测缺失分区和积压。分区主键包含 `observed_at`，跨分区去重放在独立账本。按实际容量和保留策略评估分区留存、备份及小时级预聚合，任何历史清理需显式配置。 [PostgreSQL 分区约束](https://www.postgresql.org/docs/current/ddl-partitioning.html)

## 4. API、实时推送与 Web

| API（前缀 `/api/v1`）                                                               | 用途                                                                |
| ----------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `POST /auth/login`、`GET /auth/me`、`POST /auth/logout`                             | 登录、会话验证与撤销                                                |
| `GET /dashboard`、`GET /devices`、`GET/PATCH/DELETE /devices/{id}`                  | 总览、分页筛选、设备详情、业务改名及归档                            |
| `GET/PATCH /channels/{id}`、`GET/PATCH /sensors/{id}`、`POST /sensors/{id}/replace` | 层级详情、业务配置与端点换绑                                        |
| `GET /measurements`、`GET /statistics`                                              | 同一套查询参数支持 device、channel 或 sensor 范围，可以选指标与质量 |
| `WS /realtime`                                                                      | 当前值、设备状态、拓扑、告警事件和断线恢复                          |
| `/zigbee/bridge`、`/zigbee/devices`、`/zigbee/actions`                              | 网络与设备状态、管理操作                                            |
| `/alerts/rules`、`/alerts/events`、`/rooms`                                         | 阈值、告警历史、空间资源及布点                                      |

同源部署使用数据库会话、HttpOnly Cookie、生产 HTTPS/Secure、SameSite、写操作 CSRF 检查、登录限速，以及 WebSocket Origin 校验。初始管理员由本地 CLI 安全提示创建。读取和变更权限在服务端统一判断。WebSocket 检查会话有效期与撤销状态，退出登录后关闭相应连接。

历史查询采用 UTC 半开时间区间 `[from,to)`。预设 15 分钟、1/6/24 小时、7/30 天和自定义窗口。数据库按窗口聚合并为折线按桶保留首尾和极值，上限默认为每指标 1,200 点。空桶留空，图表以断点呈现。统计基于相同范围和质量条件下的历史数据，包含样本数、最小、最大、平均、中位数和总体标准差。缺失率按预期上报桶的覆盖度计算，同一桶内重复或突发上报只计一次，校验范围截到传感器实例有效期。快照或预期间隔未知时返回不可计算。超长自定义范围按粒度及查询成本限制，提供更粗粒度或缩短区间。温湿度分图，每图允许多系列。时间范围比较按相对时间对齐，Tooltip 显示原始日期及质量。

快照 API 按同一数据库快照返回数据和事件游标，浏览器据此连接并重放后续事件。事件序号按可重放的提交顺序分配。首版所有产生实时事件的业务事务统一通过数据库事务锁顺序分配序号。实时管理器按序派发已提交事件，客户端按事件 ID 去重，心跳探测活性并用退避重连。连接可订阅一个或多个实体范围，重复订阅自然合并。慢连接队列封顶，背压、游标过期或漏序时重新取快照。趋势实时更新与历史区间回填分开，浏览器无需定时轮询数据库。

React、TypeScript、Vite、Tailwind CSS、shadcn/ui 和 ECharts 支撑登录及总览、设备列表与详情、Channel 和 Sensor 独立路由。总览提供设备、Channel、传感器计数、当前温湿平均、环境异常和近一小时趋势。平均值按同一测量类型聚合当前有效值。未知状态、缓存值和告警覆盖不足在界面分别标记。支持深浅主题、响应式布局、缩放、时间轴拖动及 Tooltip。

## 5. 模块化设备管理与 Zigbee2MQTT Bridge 能力

设备页先提供 ZEMS 的设备列表、实时值、历史与组织配置。网络管理阶段在同一设备入口增加模块化的「Zigbee 网络」面板，使用 IEEE 地址关联业务详情和 Bridge 登记。面板展示能力、端点、Interview 状态及可用操作，并提供进入全网 Permit Join 和拓扑视图的入口。用户可将 ZEMS 业务名称与 Zigbee2MQTT alias 分别修改，界面显示各自影响范围。设备网络操作经 ZigbeeService 执行，后端单独维护命令和审计。

本表的请求操作均相对于 `<base>/bridge/request/`，响应相对于 `<base>/bridge/response/`。

| 能力                  | 数据或调用                                                        | ZEMS 行为                                                            |
| --------------------- | ----------------------------------------------------------------- | -------------------------------------------------------------------- |
| Bridge 状态和设备清单 | `bridge/state`、`bridge/info`、`bridge/devices`                   | 订阅快照。提取版本、状态、Permit Join 期限、网络信道和设备端点能力。 |
| 重新 Interview        | `device/interview`，`{"id":"<IEEE>"}`                             | 显式操作，刷新能力并记录 Interview 结果。                            |
| Permit Join 开关      | `permit_join`，`{"time":60}` 或 `{"time":0}`                      | 限时，最长 254 秒，界面显示剩余时间。                                |
| Remove                | `device/remove`，`{"id":"<IEEE>"}`                                | 二次确认并显式显示目标，默认普通移除。ZEMS 历史继续保留。            |
| Rename                | `device/rename`，`{"from":"<IEEE>","to":"<alias>"}`               | 二次确认后更新 Zigbee2MQTT alias，随新清单刷新 MQTT 路由。           |
| 网络拓扑              | `bridge/info`，按需 `networkmap`，`{"type":"raw","routes":false}` | 显式确认后手动扫描，扫描期间交互可能变慢。                           |
| OTA 状态              | 设备主题的 `update`，支持时手动 `device/ota_update/check`         | 显示能力和状态，支持性按设备定义和实际状态判断。                     |

协议支持带 `transaction` 的请求响应关联。ZigbeeService 同时匹配操作主题与事务 ID，超时后查询当前状态，避免自动重发可能已经生效的操作。以用户、目标、操作和过期时间绑定单次确认；管理员权限及审计记录包括请求结果或超时。网络管理使用受限的专用发布权限。界面分别显示 Zigbee2MQTT 登记、最近已知的 Zigbee 网络状态和 ZEMS 业务记录。Phase 0 没有向 Broker 发布命令。 [Bridge API](https://www.zigbee2mqtt.io/guide/usage/mqtt_topics_and_messages.html)、[OTA 状态](https://www.zigbee2mqtt.io/guide/usage/ota_updates.html#update-status)

## 6. 模块、部署与恢复

后端规划为 `backend/app/{api,core,models,schemas,repositories,services,mqtt,websocket,tasks}`，数据库会话与查询集中于 repositories。MQTT Consumer 和 REST API 通过 services 操作业务实体。ZigbeeService 独立管理 Bridge 协议。Alembic 位于 `backend/migrations`，测试位于 `backend/tests`。前端规划为 `frontend/src/{api,components,layouts,pages,hooks,stores,types,utils}`，复用实时订阅、历史查询和图表配置。

开发使用项目内 Python 虚拟环境和前端锁文件。使用现有 Mosquitto 和 Zigbee2MQTT。PostgreSQL 优先使用现有实例中的独立 ZEMS 数据库及角色。部署时构建 Vite 静态文件，并与 FastAPI REST/WS 通过同一 HTTPS 入口公开。可选 systemd 用户服务负责启动及重启，初期单工作进程。新增依赖、数据和配置按以下位置规划，实际路径记入项目 README。

| 资源                          | 位置                                                                             | 停用、卸载或恢复                                                           |
| ----------------------------- | -------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| Python 与 Node 依赖、前端构建 | `backend/.venv`、`frontend/node_modules`、`frontend/dist`                        | 停止 ZEMS 后清理项目依赖及构建目录，按锁文件恢复。                         |
| 本地开发配置                  | `backend/.env`，仓库只提供变量模板                                               | 私密文件设为仅所有者可读，按模板恢复；轮换独立凭据。                       |
| 部署配置与服务                | `~/.config/zems/backend.env`、可选 `~/.config/systemd/user/zems-backend.service` | 停用并移除 ZEMS 单元，再执行用户级 daemon-reload。配置按部署记录恢复。     |
| 数据库                        | 独立的 `zems` 数据库和专用角色，实际服务器及数据目录由现场登记                   | 先做 `pg_dump`，按需用 `pg_restore` 恢复。确认后仅移除 ZEMS 库与专用角色。 |
| 日志及空间资源                | systemd journal，平面图/模型放在 `~/.local/share/zems/rooms`，可配置             | 文件与数据库布点一并备份，按 ZEMS 资源清单回收。                           |
| MQTT ACL                      | 使用现有 Broker 的配置机制，新增条目位置按实际部署登记                           | 移除 ZEMS 专用账号和条目，保留既有集成配置。                               |

健康接口分别报告 Web/API 存活、数据库就绪及 MQTT/Bridge 摄取状态。生产单元和系统包的变更在实施时登记，Phase 0 未安装依赖、启动服务或修改系统配置。

## 7. 阶段交付与验收

| 阶段    | 实现重点                                 | 独立验收                                                                                                                                                                                                                                                        |
| ------- | ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Phase 0 | 现场证据、兼容性与本报告                 | 仓库与系统转换器差异核对、执行验证和日志对照。现场订阅验收需具备本地端口访问能力。                                                                                                                                                                              |
| Phase 1 | 独立数据获取层、迁移、FastAPI 和基础认证 | 确认 Broker 订阅的 MQTT Topic、Payload、QoS、retain 与设备元数据。以真实设备写入新数据库并查询。自动化覆盖解析、映射、快照、重投、乱序、事务失败与重启。                                                                                                        |
| Phase 2 | 组织管理、历史、统计、WebSocket          | 验证鉴权、归档/恢复、端点换绑、缺失率、分页、断线续传和 WebSocket 慢客户端。                                                                                                                                                                                    |
| Phase 3 | 登录、总览、设备/Channel/Sensor 页面     | 验证主题、响应式布局、实时更新、区间比较、放大和历史回填。                                                                                                                                                                                                      |
| Phase 4 | Bridge Service 和网络页                  | 在隔离环境验证请求关联、超时、权限和二次确认，现场优先验收订阅快照及状态。                                                                                                                                                                                      |
| Phase 5 | 告警、平面热力图、3D 扩展和高级统计      | 阈值支持正常、警告、严重和已恢复，规则带持续条件及恢复滞回。验证平面图上传、布点、标定、区域和异常色阶，只有在样点覆盖可靠的范围内插值。3D 先提供 Three.js 或 React Three Fiber 接口，用同一套米制 XYZ 坐标、楼层原点与平面坐标变换支持探头标签和后续高度切片。 |

本阶段验证结果为两份转换器语法通过、使用已安装的 zigbee-herdsman-converters 完成 22 项断言、两台设备的 400 条发布记录和原始上报对照完成。转换器断言覆盖端点筛选、Exposes 字段、温湿度换算、非法值拒绝及两份副本的上报配置差异。首个现场待验收项是用只读 MQTT 客户端观察实际设备和 Bridge 主题，获取 Broker 交付标志并确认 PostgreSQL 可达性。直连前根据现场配置选择 Broker 地址、前缀与专用账号。订阅可通过如下命令以默认前缀核对当前两台设备，认证参数沿用现场已有的安全方式，`bridge/info` 只提取允许公开的字段。

```sh
mosquitto_sub -h 127.0.0.1 -p 1883 -q 1 -W 20 \
  -t 'zigbee2mqtt/bridge/state' -t 'zigbee2mqtt/bridge/devices' \
  -t 'zigbee2mqtt/0x1051dbfffe68f4ef' -t 'zigbee2mqtt/0x1051dbfffe690bd6' \
  -t 'zigbee2mqtt/0x1051dbfffe68f4ef/availability' \
  -F '%I qos=%q retain=%r %t %p'
```

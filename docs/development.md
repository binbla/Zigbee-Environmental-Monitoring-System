# 开发指南

## 快速定位

源码仓库根目录为 uv 项目，发布包仅分发编译后的前端和后端 wheel，二次开发请使用源码。主应用目录为 backend/zems/ 和 frontend/src/。

| 功能 | 后端入口 | 前端入口 |
| --- | --- | --- |
| 命令行、配置、升级与维护 | cli.py、config.py、operations.py、db.py、retention.py | 无 |
| MQTT 5 网络连接、退避、手动 ACK | mqtt.py | 无 |
| Topic 路由、Bridge 白名单、自动发现 | ingest.py、protocol.py、repository.py | pages/Devices.tsx |
| 表结构、约束、存储 | models.py、repository.py、backend/migrations | api/client.ts 声明接口类型 |
| HTTP 服务、登录和权限 | web/app.py、web/auth.py | main.tsx、pages/Login.tsx |
| 业务改名、总览状态 | web/routes.py、web/queries/snapshot.py | pages/Dashboard.tsx、pages/Devices.tsx、components/Common.tsx |
| 历史曲线和统计 | web/queries/history.py | hooks/useHistory.ts、pages/HistoryPage.tsx、components/Trends.tsx |
| 实时链路 | web/live.py、迁移 0003 和 0004 | hooks/useLive.ts |
| 通用空间视图 | spatial.py 定义 Space 和物件几何约束 | spatial/index.ts 导出组件和类型，camera/、RoomScene、RoomShell、RoomObject、Furniture、FloorPlan、spatial.css 负责显示和交互 |
| 环境监测布局 | web/layout.py 扩展 Space，web/rooms.py 读写 | components/room 下 RoomPanel、RoomEditor、DraftMap、model.ts、heatmap/、ProbeLabel |
| 样式、显示格式和主题 | 无 | styles.css、components/room/room.css、format.ts、main.tsx |
| 构建和部署 | scripts/launcher.c、build-release.sh、install.sh、uninstall.sh | configs/frontend、frontend/package.json |

## 独立使用空间视图

从 frontend/src 下的业务页面导入 spatial 公共入口。最小示例只需房间和物件，组件内部不请求 API，也不订阅 WebSocket。

```tsx
import { SpatialViewport, type Space } from '../spatial'

export function Assets({open}: {open: (id: string) => void}) {
  const space: Space = {
    room: {name: '实验室', width: 8, depth: 6, height: 3},
    objects: [{id: 'rack-01', kind: 'rack', name: 'A01', x: 2, y: 3, z: 0,
      width: 0.6, depth: 1, height: 2, rotation: 0}],
  }
  return <SpatialViewport space={space} onSelectItem={item => open(item.id)} />
}
```

平面和三维视图共用物件点击回调。建议未来硬件模块按房间与稳定的物件 ID 关联资产，独立处理权限、库存和详情。标注通过 markers 提供位置、颜色和 React 标签。sceneLayer 接收 React Three Fiber 场景节点，planLayer 接收平面 DOM，legend 接收图例。用 point(room, position) 将布局坐标转换为 Three.js 坐标。传入 plan 和 onPlanChange 可由外部页面控制平面模式。

依赖方向为业务模块导入 spatial。空间层只处理几何、投影与交互。环境监测页面由 RoomPanel 将快照与布点组合成标注，通过上述图层接口挂载热力图。后端 Space 只校验 room 和 objects，Layout 增加版本、布点与绑定约束。现有 /api/v1/room 和数据库布局文档保持兼容，保存时仍需携带完整监测布局及 revision。管理员用 GET /api/v1/room?include_source=true 获取可选的 source 字符串，PUT 时一并提交。后端验证 JSONC 解析结果与 layout 一致后在同一事务写入两者。不提交 source 的旧客户端保存时清空原文。后端解析入口是 web/layout_source.py，前端用 components/room/layoutSource.ts 和 jsonc-parser 按字段编辑。

## 采集与实时链路

Paho 建立 MQTT 5 持久会话，以 QoS 1 订阅 base_topic/#。单个采集器按包处理，每条消息用一个 SQLAlchemy Core 事务。断开后按 1–30 秒退避。QoS 1 提交后 ACK，事务异常时断开等重投。只有 DUP 标记、会话代次、packet_id 和摘要匹配才跳过。QoS 0 发布遇到断线仍可能丢失。同值连续上报保留。

设备 Topic 可用 IEEE 或清单中的唯一别名。解析 UTF-8 JSON，拒绝超过 1 MiB、重复键、非有限值与过深结构。采集器每次连接 Broker 时从 metric_catalog 加载定义。temperature_epN 对应 msTemperatureMeasurement，范围 −40 到 125 °C。humidity_epN 对应 msRelativeHumidity，范围 0 到 100 % RH。co2_epN 对应 msCO2，按 ppm 接收。Cluster 信息取自 Bridge 清单，转换后的 JSON 字段表达测量含义。get、set 与不支持的管理消息被排除。Bridge 接收 devices、state、info、health、event 和允许的 response 摘要，过滤凭据与网络备份。详情见[数据库设计](database.md)。

设备在线推断先看 Bridge，Bridge 未在线时返回 unknown。在线时默认优先使用（ZEMS_PREFER_AVAILABILITY）不早于最近通信的 availability，否则按 ZEMS_DEVICE_OFFLINE_SECONDS（默认 90 秒）的通信窗口判断。环境均值仅使用在线、活动、ZEMS_METRIC_STALE_SECONDS（默认 90 秒）内的非 retained 有效读数（明确上报按观测时间，未验证快照按接收时间）。新设备没有可靠状态时保留未知。

最新值、设备层级、来源状态、会话与房间布局的语句级触发器在事务提交后发出 zems_changed。Web 进程通过独立 psycopg 连接 LISTEN，约 200 ms 合并通知，每连接只排队一份最新快照。空闲达到 ZEMS_WS_IDLE_REFRESH_SECONDS（默认 20 秒）时刷新并校验会话。浏览器 1–15 秒退避重连。历史仍走 HTTP，通知丢失可用完整快照恢复。前端按需加载 ECharts、空间模型与编辑器。

## HTTP 与 WebSocket

路径统一加 /api/v1。登录和修改请求使用 application/json，同源请求携带 Origin，浏览器自动管理 HttpOnly、SameSite=Strict 的 zems_session，期限 12 小时。每进程每分钟同地址最多 20 次、同用户名最多 8 次登录尝试。viewer 读取，admin 另可编辑。401 检查登录，403 检查权限和 Origin，404 检查记录，409 重新载入布局，422 检查字段，429 等待限流窗口。

| 方法与路径 | 输入 | 输出 |
| --- | --- | --- |
| POST /auth/login | username、password | 用户名、角色和会话 Cookie |
| GET /auth/me，POST /auth/logout | 当前 Cookie | 用户信息或退出结果 |
| GET /site | 无需登录 | 仅公开 web_title、web_subtitle、brand_title |
| GET /settings | admin | values、defaults 和 revision |
| PUT /settings | admin、同源、revision 与完整 values，缩短保留期需 confirm_retention=true | 保存覆盖参数并唤醒实时推送，版本冲突返回 409 |
| GET /snapshot | 无 | generated_at、web_title、retention_days、metric_stale_seconds、room_revision、bridge、totals、ambient、devices 嵌套树 |
| GET /history | period 取 15m、1h、6h、24h、7d、30d、all（完整保留期），默认 1h。或成对指定带时区的 start、end。可选 device_id、channel_id、sensor_id、statistics、averages、average_only、average_channel_ids | from、to、bucket_seconds、truncated、series。启用 averages 或 average_only 时返回 averages |
| PATCH /resources/{kind}/{resource_id} | kind 为 devices、channels。name 最长 80，channels 另有 description 最长 400，传 null 清空 | id 和 name |
| GET /room，PUT /room | 写入 revision 和 layout | 已保存的 revision 与 layout |
| WS /live | Origin 与 Cookie，连接后自动订阅 | type 为 snapshot，realtime 表示通知链路连接状态，data 同总览 |

总览和历史使用 web/queries/sources.py 按监测点、指标类型选择最小活动 Endpoint，快照中的 primary 标识绘图来源。显式查询 sensor_id 可查原始来源。历史按数据库行 ID 过滤，例 `/api/v1/history?sensor_id=1&period=6h&statistics=true`。时间窗左闭右开，自动裁剪至配置的保留期。最多返回 32 个指标，truncated 为真时缩小筛选范围。每个指标按 date_bin 聚合约 360 桶，最小桶宽 3 秒。明细和平均曲线都以 Unix 纪元（UTC）对齐桶边界，使桶宽相同时滚动刷新不会重新切分重叠时段。首尾桶仅统计查询范围内的观测。明细点为 [桶开始时间, 均值, 最小, 最大, 条数]。统计基于原始观察，包含总数、极值、平均、中位数、总体标准差和快照数。只有存在预期周期、有 reported 覆盖且无未验证快照时才计算缺失率，按生命周期内已占周期数估算。比较使用前一等长区间，受同一保留窗限制。

首页和历史分析的「环境趋势」可以先选采集器，再选择显示采集器、叠加平均值或只显示平均值。前端使用 `average_only=true` 请求均线，并重复传入 `average_channel_ids` 指定已选监测点（最多 64 个）。该筛选与设备、监测点和传感器范围取交集。服务端按指标类型和单位分组，在每个时间桶内先计算各监测点均值，再对有记录的监测点等权平均。点格式为 `[桶开始时间, 均值, 参与监测点数]`。均线计算使用筛选后的来源，覆盖明细列表上限之外的指标。

## 开发、测试和发布

使用 uv、Python 3.14、Node 与 npm，构建发布包还需要 Linux x86_64 的 C 编译器和静态 libc。按[项目首页](../README.md)初始化开发库。开发热更新运行 `npm --prefix frontend run dev`，后端单独运行 `uv run zems web`。运行测试前把 shell 中的测试 URL 指向独立空库。

```bash
uv sync --locked
export ZEMS_TEST_DATABASE_URL='postgresql+psycopg:///zems_test'
uv run --locked pytest -q
ZEMS_DATABASE_URL="$ZEMS_TEST_DATABASE_URL" uv run zems migrate
ZEMS_DATABASE_URL="$ZEMS_TEST_DATABASE_URL" uv run alembic -c configs/alembic.ini check
npm --prefix frontend ci
npm --prefix frontend run build
./scripts/build-release.sh
```

pytest 为各用例建临时 schema 并回收。MQTT 传输测试需要 PATH 中有 mosquitto，自动在临时端口启动独立实例。缺少测试库或 Broker 程序时相关用例跳过。发布脚本执行 npm ci 和生产构建，编译静态 ELF 启动器，在临时目录构建 wheel，用 [uv](https://docs.astral.sh/uv/concepts/projects/sync/) 锁文件导出带哈希的运行依赖，并按白名单打包。发布版本以 pyproject.toml 为准。前端构建使用 uv version --short 读取同一版本，npm 清单和锁文件只管理前端依赖。确认 zems.env 只含通用配置，room.jsonc 不含现场绑定。不要直接压缩工作区。

新增接口应把鉴权放在路由，查询放在 web/queries，事务写入集中在 repository 或独立业务模块。不要从浏览器直接连接 Broker。

## 发布回归

在普通用户下将 PostgreSQL 14+ 的 initdb、pg_ctl、createdb 和 psql 加入 PATH，构建后运行 `./scripts/test-release.sh`。脚本在 /tmp 创建临时 HOME 与仅监听私有 Unix Socket 的测试集群，验证包内资源、空库迁移、权限、创建账号、卸载保留、重装、错误确认拒绝清理和精确清表。结束时停库并删除临时目录。脚本使用 --no-systemd。另需在目标环境检查用户单元和 Broker 订阅日志。前端第三方许可证由 Vite 汇总到发布包的 frontend/dist/THIRD-PARTY.md。

## 增加数值指标

迁移 0005 建立 metric_catalog，初始定义保存在 backend/zems/catalog_v1.py。后续通过新迁移增加定义。下面是照度示例，上游转换器应提供已经换算为 lx 的 illuminance_epN 数值。

```sql
INSERT INTO metric_catalog
  (key, label, description, cluster, unit, minimum, maximum, scale_min, scale_max,
   decimals, expected_interval_seconds, heat_model, sort_order)
VALUES
  ('illuminance', '照度', '传感器位置的光照强度', 'msIlluminanceMeasurement', 'lx',
   0, 100000, 0, 1000, 0, NULL, 'idw', 40);
```

- key 是 1–24 位小写字母、数字和下划线，以字母开头。MQTT 解析匹配 key_epN，例如 illuminance_ep33。cluster 是 Bridge 清单输入 Cluster 的唯一名称。已完成 Interview 的 ZEMS-ZED 必须在该 Endpoint 声明对应能力。保留现有设备筛选规则。
- minimum、maximum 是入库合法范围。scale_min、scale_max 是独立的颜色映射界限。decimals 取 0–6，控制读数和图表精度。expected_interval_seconds 未知时留空。heat_model 为空时只绘制历史，填 idw 可启用空间估算。sort_order 控制展示顺序。
- 重启采集器加载新增定义，随后等待清单或遥测。新指标按定义初始化 sensor_metrics 的单位、上下限和预期间隔。修改单位或数值含义时使用新键或显式迁移历史值。现有实例的预期周期可单独设置。仪表盘通过 snapshot.catalog 接收已发现的活动指标，历史响应随每条 series 返回标签、单位、描述、精度和排序。
- 一条验证用发布为 `{"temperature_ep1":24.2,"humidity_ep1":48,"co2_ep1":620,"co2_ep33":1470}`。两个监测点分别使用 EP1 和 EP33。CO₂ 的约定单位为 ppm，转换器须在发布前完成换算。测试命令 `uv run pytest backend/tests/test_mqtt.py -q` 使用独立测试库和本机临时 Broker。

## 扩展空间模型

frontend/src/components/room/heatmap/field.ts 定义 SpatialModel 和模型注册表。模型工厂接收米制测点及显示半径，返回按三维位置查询 value 和 alpha 的函数。新建模型模块，注册模型键，并在目录的 heat_model 选用该键。idw.ts 负责首版距离加权。paintHeat 和 voxelGrid 复用采样函数及色阶，HeatVolume.tsx 负责三维纹理和光线步进。切换指标、测点值或显示半径时重新采样。改变视角或不透明度时复用体素。


### Web 设置

`web/preferences.py` 管理单 Web 进程的配置快照和串行写入，按 `config.WebOptions` 限定可编辑字段。扩展时同步调整前端 `pages/Settings.tsx` 和配置参考。运行期快照和 WebSocket 等待时间读取当前配置。采集器启动和清理程序使用 Settings.with_overrides()。采集器处理消息前检测 web.json 的修改时间，仅动态应用保留期。Web 启动时固定监听和认证选项。多实例部署需另行设计共享存储与跨进程通知。

## 自动发布 GitHub Release

维护者在 Linux 源码仓库运行。需要 Bash、Git、uv、Python 3.11+ 和官方仓库的标签推送权限。首次使用前将 `scripts/release.sh` 和 `.github/workflows/release.yml` 提交并推送到 main，确保 GitHub Actions 已启用且允许发布任务写入仓库内容。工作流使用 GitHub 提供的临时令牌，本地无需 gh 或个人令牌。

1. 用 `uv version --bump patch`、`uv version --bump minor` 或 `uv version X.Y.Z` 升版。uv 更新 pyproject.toml 和 uv.lock，无需同步 npm 版本。检查提交中的 configs/room.jsonc 和 configs/zems.env 是否适合公开，构建去除布局的通道绑定和自定义注释，保留名称和坐标。
2. 提交本次发布内容并推送到 origin/main。未提交的修改不会进入发布包。
3. 在仓库根目录运行以下命令。

```bash
./scripts/release.sh --dry-run  # 可选，仅离线核对 HEAD 版本和文件名
./scripts/release.sh            # 立即推送正式标签并触发发布
```

脚本核对官方 origin、远端 main 的提交和已有版本标签，只推送指向该提交的 vX.Y.Z 标签。普通分支推送不会发布。手动推送相同格式的标签也会触发工作流。脚本返回代表标签推送成功，最终结果查看 [Actions](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/actions/workflows/release.yml)。

工作流在 Ubuntu x86_64 上调用 build-release.sh，验证 SHA256，在临时 PostgreSQL 集群运行 test-release.sh。通过后单独的发布任务调用 [gh release create](https://cli.github.com/manual/gh_release_create)，生成发布说明、上传压缩包与校验文件并设为 Latest。可在已安装的服务器执行 `zems update --check` 核对。只想本地打包时继续使用 `./scripts/build-release.sh`。

临时网络或运行器故障可在 Actions 中重跑失败任务。若上传中断，先检查 Releases 是否遗留同名草稿，核对附件后再决定是否清理草稿并重跑。若需修改源码，请提交新版本，保留已发布标签。

## AI 助手

部署者在 `configs/secrets.env` 配置 `ZEMS_AI_CHAT_URL` 和 `ZEMS_AI_MODEL`，需要认证时设置 `ZEMS_AI_API_KEY`，重启 Web 服务生效。URL 支持服务根地址、以 `/v1` 结尾的基础地址和完整的 OpenAI 兼容 Chat Completions 路径，模型需支持 function calling。环境监测摘要和用户问题会发送给配置的服务。对话上下文留在当前浏览器会话的页面内存中。

工具在 `backend/zems/web/ai/tools.py` 中注册，声明参数和处理函数。内置工具查询实时摘要、节点状态和过去 1–24 小时的历史统计。新增工具沿用现有查询和权限边界。

AI 管理设置通过 `GET/PUT /api/v1/ai/settings` 提供，需管理员登录，PUT 还需同源请求。设置写入独立的 `configs/ai.local.json`（权限 0600，不纳入 Git），首次使用环境变量作为默认值；URL 与模型同时为空可禁用 AI。PUT 省略 `api_key`、传空字符串或 `null` 都保留现有值，输入非空值才覆盖；接口仅返回密钥是否已配置。修改立即影响状态与新对话。

在系统设置的「AI 助手配置」中可设置运行参数。API 的 `runtime` 对象包含 `reasoning_effort`、`temperature`、`max_completion_tokens` 和 `timeout_seconds`。前三项仅在设置了值时随每轮 Chat Completions 请求发送，模型需支持所选参数。超时用于每轮上游 HTTP 请求的连接和读取，留空为 15 秒。将字段设为 `null` 恢复默认，旧客户端的 PUT 省略整个 `runtime` 时保留已保存的运行参数。

管理员可在「AI 助手配置」设置最多 8000 字符的系统提示词。API 字段是 `system_prompt`，清空即停用，旧客户端的 PUT 省略该字段时保留原值。保存后，后端将非空提示词作为首条 `system` 消息发送到所配置的模型端点，每次请求读取同一份配置快照。

### 布局点位分析工具

`list_monitoring_points` 分页返回已绑定点位、布局版本和可用指标。先按名称找到稳定的点位 ID，再用 `get_point_readings` 查询当前值或按高低排名；排名先覆盖全部所选点位，再应用返回条数限制。读数使用与快照相同的在线、主来源和时效标准。

`analyze_point_history` 以当前布局绑定和活跃主指标查询单个指标。默认返回最近 24 小时的摘要，可用 `peak` 对峰值排名或用 `trend` 查看至多三个明确点位的分桶趋势，每个点至多 24 桶。实际窗口裁剪到数据保留期，历史统计保留质量和样本时间信息。设置 `probe_revision` 可检测查询前的布局编辑。当前布局不能用于还原过去的物理位置。

新工具使用只读一致性事务，SQL 语句设置 4 秒超时。模型最多收到单工具 16 KiB、每条消息所有工具合计 32 KiB 的 UTF-8 结果。超限返回结构化错误，模型可缩小范围后重查。查询先由 PostgreSQL 聚合，不把原始历史明细传给模型。趋势结果使用 `bucket_columns` 对应紧凑数据行。工具调用达到轮次上限时，最后一轮关闭工具调用，由模型基于已获取的数据总结并注明未完成的检查。

### 本机登录截图

安装 Python `httpx`、系统 Chromium 和匹配的 `chromedriver`，启动本机控制台及后端。脚本读取 `~/.config/zems-dev/web-admin-password`（应为 0600），使用正常登录与登出接口，不修改认证配置：

```bash
.venv/bin/python scripts/dev-screenshot.py --output /tmp/zems-desktop.png --path /settings --wait-for '#ai-settings-heading'
.venv/bin/python scripts/dev-screenshot.py --port 8765 --device mobile --output /tmp/zems-mobile.png
```

仅支持 `127.0.0.1:5173` 或 `127.0.0.1:8765`；可用 `--username`、`--password-file`、`--timeout` 调整账号、凭据文件和等待时间。截图可能包含敏感页面数据，请妥善保管。

## RTSP 摄像头

管理员在「系统设置 → 摄像头管理」填写名称、描述、厂商、型号和布局绑定位置。RTSP 访问设置包括协议、地址、端口、用户、密码和资源路径，资源路径可写成 `stream1&channel=1` 或 `/stream1&channel=1`，系统会自动补上缺失的前导斜杠并保留原有参数。RTSP 默认端口 554，RTSPS 默认端口 322。已有完整 RTSP 地址会拆分为这些字段，密码不会回显。编辑时密码留空保留原值，输入新密码则覆盖。更换访问目标时需填入新密码。

首页和管理列表可直接打开摄像头后台。默认管理地址为 `http://<摄像头地址>:80`，可覆盖为完整 HTTP 或 HTTPS URL。打开管理页的设备需要能直达该地址，ZEMS 的媒体中转用于直播。执行 `uv run zems migrate` 部署新的管理地址字段，旧摄像头配置自动沿用。

在 ZEMS 主机安装带 libx264 的 FFmpeg，并确保主机能访问摄像头 RTSP 端口。首页点击播放后，服务端以 TCP 拉取 RTSP 并转成同源 HLS。浏览器只需要能访问 ZEMS。默认转码最高 1280×720、15 帧/秒，视频目标码率约 1.2 Mbps，无音轨。最多四路按需直播，空闲约 60 秒后停止。直播有数秒缓冲。

录像默认关闭。管理员开启某台摄像头的录像后，Web 服务持续采集并按约 60 秒切分 MP4，首页可查看最近的已完成分段。单个 Web 实例最多八路录像。默认写入安装目录的 `data/cameras`，可在 `configs/zems.env` 设置 `ZEMS_CAMERA_STORAGE_DIR` 指向专用磁盘上的私有目录。完成的录像按七天和约 10 GiB 的总量滚动清理，正在写入的分段不计入软上限。使用多进程或多台 Web 实例时，录像和媒体目录需要专用单实例或独立协调。删除配置立即撤销其媒体访问，历史文件由保留策略清理。备份或复用媒体目录时应与对应数据库一起管理。

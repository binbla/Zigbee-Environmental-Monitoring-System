# PostgreSQL 数据设计

## 从一个 MQTT 包到两条时间序列

假设 `zigbee2mqtt/0x1051dbfffe68f4ef` 发布 `{"temperature_ep1":23.7,"humidity_ep1":46.2}`。程序按 IEEE 定位 Device，将 EP1 解码为 Bus 0，创建或复用一个 Channel 和一个活动 Sensor。该 Sensor 下的两个 Metric 各有自己的单位、范围、最新值、时间序列与统计。普通有效发布写两行历史。整个过程共用一个数据库事务。

```text
devices ──< channels ──< sensors ──< sensor_metrics ──< measurements
                                            └────────< metric_latest
zigbee_registry  ··· ieee_address ··· devices
room_layouts.layout.probes[] ··· channel_id ··· channels
users ──< web_sessions            mqtt_sessions ──< mqtt_receipts
```

实线表示外键，点线表示业务关联。表定义见源码 backend/zems/models.py，实际建表由 backend/migrations/versions/ 管理。时间均为带时区的 PostgreSQL 时间戳，应用连接使用 UTC，界面按浏览器时区呈现。业务数字主键采用 bigint identity。

## 表与约束

| 表 | 键与字段 | 目的 |
| --- | --- | --- |
| devices | id，唯一 ieee_address，name，manufacturer，model，discovered_at，last_received_at，bridge_seen_at，archived_at | IEEE 定位设备，业务名称独立维护。归档设备从总览排除。在线状态由查询推导。 |
| channels | id，device_id，channel_id，name，description | 同设备内总线编号 0–6 唯一。**channels.id 是行主键，channels.channel_id 是 Bus 编号**。 |
| sensors | id，device_id，channel_id，endpoint_id，name，discovered_at，retired_at | channel_id 指向 channels.id。复合外键保证同设备。部分唯一索引 uq_active_endpoint 只约束未退役的设备和 Endpoint 组合。 |
| metric_catalog | key 主键，label、description、cluster、unit、minimum、maximum、scale_min、scale_max、decimals、expected_interval_seconds、heat_model、sort_order | 每种数值指标一行。key 对应 MQTT 属性的 _epN 前缀，cluster 用于清单发现，sensor_metrics.measurement_type 外键指向 key。 |
| sensor_metrics | id，sensor_id，measurement_type，unit，minimum，maximum，expected_interval_seconds | 每个 Sensor 和类型唯一。正常范围用于过滤，预期间隔用于缺失率。 |
| measurements | 主键 (id, observed_at)，metric_id，sensor_id，device_id，channel_id，value，sampled_at，bridge_seen_at，received_at，quality，time_source，topic | 统一按 observed_at 范围分区。两组复合外键保证冗余的查询维度一致，无原始整包列。 |
| metric_latest | 主键 (metric_id, quality)，value，observed_at，received_at | 仅当观察和接收时间元组不倒退时更新。查询优先取非 retained 的最新值。 |
| zigbee_registry | ieee_address 主键，alias 索引，registered，details JSONB，updated_at | Bridge 清单和已确认能力。清单不再列出时标记未登记，保留业务历史。 |
| source_state | 主键 (subject, kind)，value JSONB，received_at，retained | Bridge 状态、选定配置、设备可用性、链路与 OTA 最近状态。 |
| source_events | id，received_at 索引，kind，subject，topic，value JSONB | 保存筛选后的来源事件和变化记录。 |
| mqtt_sessions | client_id 主键，generation UUID | Broker 会话恢复时复用代次，丢失会话时创建新代次。 |
| mqtt_receipts | 主键 (client_id, packet_id)，generation，digest | 主题和载荷的 SHA-256 摘要辅助判定 QoS 重投。新一代会话清除旧回执。 |
| pending_alias_messages | id，alias 索引，topic，received_at，retained，value JSONB | 未解析别名的候选消息，最多 512 条。只重放两分钟内的候选。 |
| users | id，唯一 username，password_hash，role，enabled | Argon2id 密码哈希，角色 admin / viewer，可禁用。 |
| web_sessions | token_digest 主键，user_id，expires_at 索引 | 只存令牌摘要，删除用户级联移除会话，成功登录时清理过期会话。 |
| room_layouts | slug 主键，revision，layout JSONB，source TEXT 可空，updated_at | main 保存当前布局。接口验证绑定存在性，revision 用于乐观锁，只保存当前版本。 |
| alembic_version | version_num | Alembic 迁移游标，ZEMS 要求独立数据库或独占 schema。 |

Endpoint 范围 1–224。计算 `bus = (endpoint - 1) >> 5`，例如 EP32 属于 0，EP33 属于 1。低五位是临时枚举序号，数据库不存其物理映射。已完成 Interview 的 ZEMS-ZED 清单出现 Endpoint 消失或支持的指标集合变化时，旧记录退役，新实例可继续使用相同 Endpoint。仅交换两颗同规格探头无法从相同的 Cluster 集合推断，需人工复核。

## 时间、质量和保留

- received_at 是后端收包时间。bridge_seen_at 来自合法 last_seen，支持带时区的 ISO 时间或 Unix 毫秒。sampled_at 留空，因为当前没有独立采样时间。
- snapshot_unverified 使用 received_at 作为 observed_at，time_source 为 received。同包的另一字段可能是缓存。reported 模式通过上游缓存检查后，若有有效 last_seen，使用 bridge_seen，否则仍按 received。retained_snapshot 只更新当前值。
- measurements 的每个 UTC 月分区有 (metric_id / sensor_id / device_id / channel_id, observed_at DESC, id) 四条独立索引及 observed_at 清理索引。维护预创建上月、当月和次月分区。保留期内的更早补报会按需建分区。时间条件直接约束 observed_at，便于分区裁剪。旧空分区不会自动删除。
- ZEMS_RETENTION_DAYS 默认 7，每天按 24 小时滚动计算。采集拒绝越界旧测量，查询立即裁剪时间窗。清理按 observed_at 删除 measurements 和 metric_latest，按 received_at 删除 source_events 及 availability、bridge_health、linkquality、ota 四类 source_state。登记、布局、账号、协议会话与 Bridge 基础状态有独立生命周期。
- 定时器每分钟执行 DELETE，数据库停机、用户服务退出或任务失败会延迟物理清理。启动维护时补清。磁盘占用还受 PostgreSQL VACUUM、WAL 和外部备份影响。容量可按每秒实际入库行数乘以保留天数和 86400 估算，另计索引。监控长事务、死元组和清理耗时。

## 常用只读 SQL

```sql
SELECT d.ieee_address, c.channel_id AS bus, s.id AS sensor_id,
       s.endpoint_id, m.measurement_type, m.unit, l.quality, l.value, l.received_at
FROM devices d JOIN channels c ON c.device_id=d.id
JOIN sensors s ON s.channel_id=c.id
JOIN sensor_metrics m ON m.sensor_id=s.id
LEFT JOIN metric_latest l ON l.metric_id=m.id
WHERE s.retired_at IS NULL AND d.archived_at IS NULL
ORDER BY d.id, c.channel_id, s.endpoint_id, m.id, l.quality;

SELECT quality, time_source, count(*), min(observed_at), max(received_at)
FROM measurements GROUP BY quality, time_source;

-- 默认 7 天，按部署配置替换小时数
SELECT count(*) AS overdue FROM measurements
WHERE observed_at < now() - interval '168 hours';

SELECT relid::regclass, pg_size_pretty(pg_total_relation_size(relid))
FROM pg_partition_tree('measurements') WHERE isleaf;
```

## 迁移约定

0001 建采集结构，0002 增保留索引，0003 加账号、会话和事务通知，0004 加空间布局，0005 引入指标目录和外键，0006 为 room_layouts 增加可空的 JSONC 原文，原有 JSONB 保持不变。修改模型后在临时库执行下列命令，审查生成脚本，尤其是分区、触发器、部分索引和降级数据损失。已发布迁移保持不变。

```bash
uv run alembic -c configs/alembic.ini revision --autogenerate -m 'describe change'
uv run zems migrate
uv run alembic -c configs/alembic.ini check
```

迁移过滤自动创建的 measurements_ 月表。迁移与采集写事务使用相同的事务级 advisory lock 72461182。外部连接池要让 LISTEN 会话持有固定连接。迁移前备份，生产库不要用 downgrade 测试回滚。

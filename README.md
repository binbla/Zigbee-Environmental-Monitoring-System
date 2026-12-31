# ZEMS · 环境监测

ZEMS 将 Zigbee2MQTT 环境数据存入 PostgreSQL，提供实时监测、历史统计、空间布局和摄像头功能。采集器可独立于 Web 服务运行。

- [用户指南](docs/user-guide.md)：硬件接入、安装、使用、配置和运维。
- [开发指南](docs/developer-guide.md)：架构、数据库、空间模型、API、测试和发布。
- [固件仓库](https://github.com/binbla/Zigbee-Environmental-Monitoring-System-Firmware)
- [发布版本](https://github.com/binbla/Zigbee-Environmental-Monitoring-System/releases)

软件和固件分别维护。部署前请准备 PostgreSQL 14+ 和 MQTT 5 Broker，详细步骤见用户指南。

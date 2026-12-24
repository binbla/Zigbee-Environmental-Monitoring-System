import logging
import signal
from datetime import datetime, timezone
from threading import Event

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties
from sqlalchemy.exc import SQLAlchemyError

from .config import CONFIGS, Settings
from .db import maintain, make_engine
from .ingest import Ingestor
from .protocol import Packet


log = logging.getLogger("zems.mqtt")


class Collector:
    def __init__(self, settings, engine, defaults=None):
        self.defaults = defaults
        self.revision = None
        self.settings = settings
        self.engine = engine
        self.ingestor = Ingestor(
            self.engine, settings.mqtt_base_topic, settings.telemetry_mode, settings.mqtt_client_id,
            settings.history_window,
        )
        self.stop_requested = Event()
        self.generation = None
        self.last_maintenance = None
        self.ready = False
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=settings.mqtt_client_id,
            protocol=mqtt.MQTTv5, manual_ack=True, reconnect_on_failure=False,
        )
        if settings.mqtt_username:
            password = settings.mqtt_password
            self.client.username_pw_set(settings.mqtt_username, password.get_secret_value() if password else None)
        if settings.mqtt_tls:
            self.client.tls_set(ca_certs=settings.mqtt_ca_file)
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_message = self.on_message

    def request_stop(self, *_):
        self.stop_requested.set()
        self.client.disconnect()

    def cleanup(self, now):
        # A longer retention period must also reach the collector before daily cleanup.
        if self.defaults:
            path = CONFIGS / "web.json"
            try:
                revision = path.stat().st_mtime_ns
            except FileNotFoundError:
                revision = 0
            except OSError as error:
                log.warning("Cannot read live configuration (%s); skipping maintenance", type(error).__name__)
                return
            if revision != self.revision:
                try:
                    current = self.defaults.with_overrides(path)
                except (OSError, ValueError) as error:
                    log.warning("Invalid live configuration (%s); keeping previous settings and skipping maintenance", type(error).__name__)
                    return
                self.ingestor.window = current.history_window
                self.settings.retention_days = current.retention_days
                self.revision = revision
        if self.last_maintenance != now.date():
            with self.engine.begin() as connection:
                maintain(connection, now, self.settings.history_window)
            self.last_maintenance = now.date()

    def on_connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            log.error("Broker rejected the connection: %s", reason)
            client.disconnect()
            return
        try:
            self.generation = self.ingestor.connect(flags.session_present)
        except SQLAlchemyError as error:
            log.error("Could not register MQTT session in PostgreSQL (%s)", type(error).__name__)
            client.disconnect()
            return
        result, _ = client.subscribe(self.ingestor.prefix + "#", qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            log.error("Subscribe failed: %s", result)
            client.disconnect()

    def on_subscribe(self, client, userdata, mid, reasons, properties):
        if not reasons or any(reason.is_failure for reason in reasons):
            log.error("Broker rejected the subscription: %s", reasons)
            client.disconnect()
            return
        self.ready = True
        log.info("Subscribed to %s# in %s mode", self.ingestor.prefix, self.ingestor.mode)

    def on_message(self, client, userdata, message):
        now = datetime.now(timezone.utc)
        packet = Packet(message.topic, message.payload, now, message.retain, message.qos, message.mid, message.dup)
        try:
            self.cleanup(now)
            self.ingestor.store(packet, self.generation)
        except SQLAlchemyError as error:
            self.ingestor.counts["db_failures"] += 1
            log.error("Message transaction failed (%s, QoS %s)", type(error).__name__, packet.qos)
            client.disconnect()
            return
        if message.qos and client.ack(message.mid, message.qos) != mqtt.MQTT_ERR_SUCCESS:
            log.warning("ACK could not be sent; reconnecting for redelivery")
            client.disconnect()

    def run(self):
        connect_properties = Properties(PacketTypes.CONNECT)
        connect_properties.SessionExpiryInterval = self.settings.mqtt_session_seconds
        # The broker can send QoS 0 at any rate. QoS 1 backpressure is explicit.
        connect_properties.ReceiveMaximum = 16
        delay = 1
        while not self.stop_requested.is_set():
            self.ready = False
            try:
                self.cleanup(datetime.now(timezone.utc))
                self.client.connect(
                    self.settings.mqtt_host, self.settings.mqtt_port, keepalive=30,
                    clean_start=False, properties=connect_properties,
                )
                self.client.loop_forever()
            except (OSError, SQLAlchemyError) as error:
                log.error("Collector unavailable (%s); retrying", type(error).__name__)
            if self.stop_requested.is_set():
                break
            if self.ready:
                delay = 1
            log.info("Reconnect in %ss", delay)
            self.stop_requested.wait(delay)
            delay = min(delay * 2, 30)
        log.info("Collector stopped. Counts: %s", dict(self.ingestor.counts))
        self.engine.dispose()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    defaults = Settings()
    settings = defaults.with_overrides().model_copy()
    collector = Collector(settings, make_engine(settings), defaults)
    signal.signal(signal.SIGINT, collector.request_stop)
    signal.signal(signal.SIGTERM, collector.request_stop)
    collector.run()


if __name__ == "__main__":
    main()

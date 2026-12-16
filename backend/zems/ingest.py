from collections import Counter
import re
from datetime import datetime, timezone

import sqlalchemy as sa

from . import models as m
from .protocol import Packet, bridge_time, ieee_address, number, read_payload, readings, text_value
from .repository import Repository, confirmed_endpoints, endpoint_metrics
from .retention import DEFAULT_WINDOW


DEVICE_EVENTS = {"device_joined", "device_leave", "device_interview", "device_announce"}
COMMAND_SUFFIXES = {"get", "set"}
OTA_STATES = {"idle", "available", "scheduled", "updating"}
CLUSTER = re.compile(r"[A-Za-z0-9_]{1,60}", re.ASCII)
BRIDGE_TOPICS = {"devices", "state", "info", "health", "event"}
BRIDGE_RESPONSES = {
    "permit_join", "device/interview", "device/remove", "device/rename",
    "device/ota_update/check", "networkmap",
}


def object_value(value):
    return value if isinstance(value, dict) else {}


def on_off(value):
    if isinstance(value, str) and value in {"online", "offline"}:
        return value
    return None


def scalar_fields(payload, fields):
    result = {}
    for key in fields:
        value = payload.get(key)
        if type(value) is bool or number(value, -1e15, 1e15) or text_value(value):
            result[key] = value
    return result


def registry_entries(payload):
    if not isinstance(payload, list) or not payload:
        return None
    entries = {}
    for item in payload:
        item = object_value(item)
        ieee = ieee_address(item.get("ieee_address"))
        alias = text_value(item.get("friendly_name"), 256)
        if ieee is None or ieee in entries or alias is None:
            return None
        endpoints = {}
        raw_endpoints = item.get("endpoints")
        for endpoint, info in object_value(raw_endpoints).items():
            if not (endpoint.isascii() and endpoint.isdecimal() and len(endpoint) <= 3 and 0 < int(endpoint) <= 255):
                continue
            io = object_value(object_value(info).get("clusters"))
            endpoints[str(int(endpoint))] = {}
            for side in ("input", "output"):
                values = io.get(side)
                if isinstance(values, list):
                    endpoints[str(int(endpoint))][side] = sorted({
                        value for value in values if isinstance(value, str) and CLUSTER.fullmatch(value)
                    })
        details = scalar_fields(item, ("type", "model_id", "network_address", "power_source",
                                       "interview_state", "supported", "disabled", "software_build_id"))
        definition = object_value(item.get("definition"))
        if not details.get("model_id") and (model := text_value(definition.get("model"))):
            details["model_id"] = model
        details.update(
            endpoints=endpoints, friendly_name=alias,
            interview_complete=isinstance(raw_endpoints, dict)
            and (item.get("interview_state") == "SUCCESSFUL" or item.get("interview_completed") is True),
        )
        manufacturer = text_value(item.get("manufacturer")) or text_value(definition.get("vendor"))
        if manufacturer:
            details["manufacturer"] = manufacturer
        entries[ieee] = details
    return entries


def device_fields(payload):
    data = {}
    linkquality = payload.get("linkquality")
    if number(linkquality, 0, 255):
        data["linkquality"] = linkquality
    update = object_value(payload.get("update"))
    state = update.get("state")
    if isinstance(state, str) and state in OTA_STATES:
        data["ota"] = {"state": state}
        for key, maximum in (("progress", 100), ("remaining", 604800)):
            if number(update.get(key), 0, maximum):
                data["ota"][key] = update[key]
    return data


class Ingestor:
    def __init__(self, engine, base_topic, telemetry_mode, client_id, window=DEFAULT_WINDOW):
        self.window = window
        self.catalog = {}
        self.engine = engine
        self.prefix = base_topic + "/"
        self.mode = telemetry_mode
        self.client_id = client_id
        self.counts = Counter()
        self.connected_at = datetime.now(timezone.utc)

    def connect(self, resumed):
        self.connected_at = datetime.now(timezone.utc)
        with self.engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(72461182)")
            self.catalog = {row["key"]: row for row in connection.execute(sa.select(m.catalog)).mappings()}
            return Repository(connection, self.window, self.catalog).open_session(self.client_id, resumed)

    def store(self, packet, generation):
        path = packet.topic.removeprefix(self.prefix)
        if path == packet.topic or not path or len(path) > 400:
            self.counts["ignored"] += 1
            return
        action = path.removeprefix("bridge/")
        if action != path and action not in BRIDGE_TOPICS and not (
            action.startswith("response/") and action.removeprefix("response/") in BRIDGE_RESPONSES
        ):
            self.counts["ignored"] += 1
            return
        payload = read_payload(packet.payload)
        with self.engine.begin() as connection:
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(72461182)")
            repo = Repository(connection, self.window, self.catalog)
            if repo.is_retry(packet, self.client_id, generation):
                outcome = "duplicate"
            elif action != path:
                outcome = self.bridge(repo, packet, action, payload)
            elif isinstance(payload, dict):
                outcome = self.device(repo, packet, path, payload)
            else:
                outcome = "invalid"
        self.counts[outcome] += 1

    def bridge(self, repo, packet, action, payload):
        if action == "devices":
            entries = registry_entries(payload)
            if entries is None:
                return "invalid"
            repo.inventory(packet, entries)
            for waiting in repo.found_pending((row["friendly_name"] for row in entries.values()), packet.received_at):
                original = Packet(waiting.topic, b"", waiting.received_at, waiting.retained)
                self.device(repo, original, waiting.topic.removeprefix(self.prefix), waiting.value, replay=True)
            return "registry"
        if not isinstance(payload, dict):
            return "invalid"
        if action == "state" and (state := on_off(payload.get("state"))):
            repo.state(packet, "bridge_state", "bridge", {"state": state})
            return "bridge"
        if action == "info":
            info = scalar_fields(payload, ("version", "permit_join", "permit_join_end", "restart_required"))
            for key, fields in (
                ("network", ("channel", "pan_id")), ("mqtt", ("version",)),
                ("coordinator", ("type", "ieee_address")),
            ):
                info[key] = scalar_fields(object_value(payload.get(key)), fields)
            advanced = object_value(object_value(payload.get("config")).get("advanced"))
            info["telemetry_options"] = scalar_fields(
                advanced, ("cache_state", "cache_state_send_on_startup", "last_seen", "output")
            )
            repo.state(packet, "bridge_info", "bridge", info)
            return "bridge"
        if action == "health":
            health = scalar_fields(payload, ("response_time",))
            for key, fields in (
                ("mqtt", ("connected", "queued", "published", "received")),
                ("process", ("uptime_sec", "memory_used_mb", "memory_percent")),
                ("os", ("memory_used_mb", "memory_percent")),
            ):
                health[key] = scalar_fields(object_value(payload.get(key)), fields)
            health["devices"] = {
                ieee: scalar_fields(object_value(metrics), (
                    "messages", "messages_per_sec", "leave_count", "network_address_changes",
                ))
                for address, metrics in object_value(payload.get("devices")).items()
                if (ieee := ieee_address(address))
            }
            repo.state(packet, "bridge_health", "bridge", health, history=False)
            return "bridge"
        if action == "event":
            event = text_value(payload.get("type"))
            data = object_value(payload.get("data"))
            ieee = ieee_address(data.get("ieee_address"))
            if not packet.retained and event in DEVICE_EVENTS and ieee:
                repo.event(packet, event, ieee, scalar_fields(data, ("status", "friendly_name", "supported")))
                return "bridge"
        if action.startswith("response/") and not packet.retained:
            name = action.removeprefix("response/")
            status = payload.get("status")
            if status in ("ok", "error"):
                repo.event(packet, "bridge_response", name, {"status": status})
                return "bridge"
        return "ignored"

    def device(self, repo, packet, path, payload, *, replay=False):
        availability = path.endswith("/availability")
        alias = path.removesuffix("/availability") if availability else path
        direct = ieee_address(alias)
        ieee, unambiguous = repo.match_alias(alias, direct)
        declared = ieee_address(object_value(payload.get("device")).get("ieeeAddr"))
        if not unambiguous or (ieee and declared and ieee != declared):
            return "invalid"
        if ieee is None and any(part in COMMAND_SUFFIXES for part in path.split("/")):
            return "ignored"

        state = on_off(payload.get("state")) if availability else None
        values = [] if availability else list(readings(payload, self.catalog))
        fields = {} if availability else device_fields(payload)
        if not values and not fields and state is None:
            return "ignored"
        if ieee is None:
            # Unknown alias payloads must be minimal and expire even when no registry arrives.
            if not replay and not packet.retained and (values or state):
                safe = {f"{kind}_ep{endpoint}": value for endpoint, kind, value in values}
                seen = bridge_time(payload.get("last_seen"), packet.received_at)
                if seen is not None:
                    safe["last_seen"] = seen.isoformat()
                if state:
                    safe["state"] = state
                if declared:
                    safe["device"] = {"ieeeAddr": declared}
                repo.pending_alias(packet, alias, safe)
                return "pending"
            return "ignored"

        mode = self.telemetry_mode(repo) if values else self.mode
        known = repo.db.execute(sa.select(m.registry).where(m.registry.c.ieee_address == ieee)).first()
        if known is not None:
            details = known.details
            if details.get("type") == "Coordinator":
                return "ignored"
            if details.get("model_id") == "ZEMS-ZED" and confirmed_endpoints(details) is not None and known.registered:
                supported = endpoint_metrics(details, self.catalog)
                seen = bridge_time(payload.get("last_seen"), packet.received_at)
                historical = (
                    mode == "reported" and not packet.retained and seen is not None
                    and packet.received_at - self.window <= seen < known.updated_at
                )
                values = [
                    (ep, kind, value) for ep, kind, value in values
                    if kind in supported.get(ep, ()) or (historical and repo.has_retired_metric(ieee, ep, kind, seen))
                ]
            elif details.get("model_id") != "ZEMS-ZED":
                values = []
        if state is not None:
            repo.state(packet, "availability", ieee, {"state": state})
        if values:
            repo.observe(packet, ieee, payload, values, mode)
        for key, field in fields.items():
            repo.state(packet, key, ieee, {"value": field}, history=key == "ota")
        return "telemetry" if values or fields or state is not None else "ignored"

    def telemetry_mode(self, repo):
        if self.mode == "reported":
            bridge = repo.db.execute(sa.select(m.source_state).where(
                m.source_state.c.subject == "bridge", m.source_state.c.kind == "bridge_info",
                m.source_state.c.received_at >= self.connected_at,
            )).first()
            if bridge and bridge.value["telemetry_options"].get("cache_state") is False:
                return "reported"
        return "snapshot"

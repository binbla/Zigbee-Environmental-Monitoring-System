"""Explicit, read-only tools exposed to the model."""
import json
from datetime import datetime, timedelta, timezone

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError

from ..queries import snapshot, history
from ..queries.point_history import point_history
from ..queries.point_readings import list_points, point_readings
from .tool_inputs import AnalyzePointHistory, GetPointReadings, ListMonitoringPoints, RecentHistory, ToolInput


def realtime(request, args):
    with request.app.state.engine.connect() as conn:
        data = snapshot(conn.execution_options(isolation_level="REPEATABLE READ"), request.app.state.preferences.current)
    return {key: data[key] for key in ("generated_at", "bridge", "totals", "ambient")}


def nodes(request, args):
    with request.app.state.engine.connect() as conn:
        data = snapshot(conn.execution_options(isolation_level="REPEATABLE READ"), request.app.state.preferences.current)
    devices = data["devices"]
    return {"devices": [{k: d.get(k) for k in ("id", "name", "status", "last_received_at")} for d in devices[:100]], "truncated": len(devices) > 100}


def history_summary(request, args):
    hours = args["hours"]
    end = datetime.now(timezone.utc)
    start = end - min(timedelta(hours=hours), request.app.state.preferences.current.history_window)
    with request.app.state.engine.connect() as conn:
        data = history(conn.execution_options(isolation_level="REPEATABLE READ"), start, end, max(3, int((end-start).total_seconds()/360)), statistics=True)
    return {"from": data["from"], "to": data["to"], "truncated": data["truncated"], "series": [{k: s.get(k) for k in ("label", "unit", "device_name", "channel_name", "stats")} for s in data["series"]]}


def read_query(query):
    def run(request, args):
        state = request.app.state
        try:
            with state.engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                connection.exec_driver_sql("SET LOCAL statement_timeout = '4s'")
                return query(connection, state.preferences.current, **args)
        except DBAPIError as error:
            if getattr(error.orig, "sqlstate", None) == "57014":
                raise ValueError("Query timed out; use fewer points or a shorter time range") from None
            raise
    return run


TREND_COLUMNS = ("index", "from", "to", "count", "min", "max", "mean",
                 "reported_with_observation_time", "unverified_snapshots")


def history_for_model(connection, settings, **args):
    result = point_history(connection, settings, **args)
    if result["mode"] == "trend":
        result["bucket_columns"] = TREND_COLUMNS
        for series in result["series"]:
            series["buckets"] = [[bucket[column] for column in TREND_COLUMNS] for bucket in series["buckets"]]
    return result


REGISTRY = {
    "realtime_summary": ("Current environmental summary across devices", ToolInput, realtime),
    "list_nodes": ("List up to 100 Zigbee devices, not physical layout points", ToolInput, nodes),
    "history_summary": ("Legacy device statistics; use analyze_point_history for named layout points", RecentHistory, history_summary),
    "list_monitoring_points": (
        "Discover bound layout point IDs, names, metric keys and layout revision before querying named physical points.",
        ListMonitoringPoints, read_query(list_points),
    ),
    "get_point_readings": (
        "Get or rank current readings for one metric at bound layout points. Reports which readings were excluded and why.",
        GetPointReadings, read_query(point_readings),
    ),
    "analyze_point_history": (
        "Summarize or rank one metric for layout points over a limited lookback. Use peak for highest values and their times; "
        "use trend with 1 to 3 explicit point IDs only for a detailed trend. Trend rows follow bucket_columns. History follows current layout bindings.",
        AnalyzePointHistory, read_query(history_for_model),
    ),
}


def schemas():
    return [
        {"type": "function", "function": {"name": name, "description": description,
                                         "parameters": arguments.model_json_schema()}}
        for name, (description, arguments, _) in REGISTRY.items()
    ]


def execute(request, name, arguments):
    if not isinstance(name, str) or name not in REGISTRY or not isinstance(arguments, dict):
        raise ValueError("Unknown tool or invalid arguments")
    _, model, run = REGISTRY[name]
    try:
        values = model.model_validate(arguments).model_dump()
    except ValidationError as error:
        issues = []
        for item in error.errors(include_input=False, include_context=False, include_url=False)[:3]:
            field = item["loc"][0] if item["loc"] else None
            if field in model.model_fields:
                issues.append(f"{field}: {item['msg']}")
            elif item["type"] == "extra_forbidden":
                issues.append("Unexpected parameter")
        detail = "; ".join(dict.fromkeys(issues))
        raise ValueError("Invalid tool arguments" + (": " + detail if detail else "; check the parameter schema")) from None
    return json.dumps(jsonable_encoder(run(request, values)), ensure_ascii=False, separators=(",", ":"), allow_nan=False)

"""Presentation of the measured-in-simulation evidence; no model inputs are changed."""

from collections import defaultdict
from math import floor, hypot, log10, sqrt

NODE_KIND = {
    "source": "Источник",
    "operation": "Операция",
    "quality": "Контроль качества",
    "buffer": "Буфер",
    "sink": "Получатель",
}

WAIT_REASONS = (
    "Ресурс занят",
    "Выходной буфер заполнен",
)


def _ru(number):
    return f"{number:g}".replace(".", ",")


def station_signal(row, horizon):
    """Distinguish a saturated process from a post waiting for an external cause."""
    util = row.get("util", 0)
    queue = row.get("queue", 0)
    if util >= 90 and queue >= 1:
        return "limit", "Возможное узкое место", (
            f"Пост занят {_ru(util)}% смены; перед ним в среднем "
            f"{_ru(queue)} готовых партий."
        )
    blocked = row.get("blocked", {})
    reason, seconds = max(
        ((why, blocked.get(why, 0)) for why in WAIT_REASONS),
        key=lambda pair: pair[1],
    )
    if seconds >= 0.2 * horizon:
        return "wait", "Нужно проверить ожидание", f"{reason}: {_ru(seconds)} с смены."
    return "", "", ""


def _longest_single_piece_operation(nodes, flows):
    """Screen for a long modeled cycle, not an engineering standard or throughput proof."""
    downstream = {n["id"] for n in nodes if n["kind"] == "sink"}
    for _ in nodes:
        added = {f.get("src") for f in flows if f.get("dst") in downstream} - downstream
        if not added:
            break
        downstream.update(added)
    candidates = sorted(
        (n for n in nodes if n["id"] in downstream and n["kind"] == "operation"
         and sum(n.get("outputs", {}).values()) == 1 and n.get("seconds", 0) > 0),
        key=lambda n: n["seconds"], reverse=True,
    )
    if len(candidates) < 3:
        return None, None
    longest, next_longest = candidates[:2]
    return (longest["id"], next_longest["seconds"]) if longest["seconds"] >= 1.5 * next_longest["seconds"] else (None, None)


def _cycle_signal(node, row, reference):
    cycle, norm = node.get("seconds"), node.get("norm_seconds")
    if node.get("kind") not in {"operation", "quality"} or not cycle:
        return "", "", ""
    not_run = " В этом прогоне ни один цикл не завершён: оценка по настройкам модели." if not row.get("done") else ""
    if norm is not None and cycle > norm:
        return "over-norm", "Выше нормы", (
            f"В модели {_ru(cycle)} с/цикл при норме {_ru(norm)} с/цикл: "
            f"на {_ru(cycle - norm)} с дольше (+{_ru(round(100 * (cycle - norm) / norm, 1))}%). "
            "Ожидание деталей и ресурса в эту разницу не входит." + not_run
        )
    if norm is None and reference is not None:
        return "long-cycle", "Долгий цикл", (
            f"В модели {_ru(cycle)} с/цикл, следующая по длительности операция с выпуском одной единицы за цикл — "
            f"{_ru(reference)} с/цикл. Норматив не задан; это повод проверить операцию, не доказательство узкого места."
            + not_run
        )
    return "", "", ""


def _bounds(nodes, points=()):
    xmax = max([510, *(n["x"] for n in nodes), *(p[0] for p in points)])
    ymax = max([250, *(n["y"] for n in nodes), *(p[1] for p in points)])
    return {"width": xmax + 160, "height": ymax + 75}


def _polyline(points):
    return " ".join(f"{x:g},{y:g}" for x, y in points)


def _path_arrow(points):
    """Place a direction marker inside the path (an end marker may hide under a node)."""
    segments = [(a, b, hypot(b[0] - a[0], b[1] - a[1])) for a, b in zip(points, points[1:])]
    total = sum(d for _, _, d in segments)
    if not total:
        return ""
    position = 0.64 * total
    for (x1, y1), (x2, y2), distance in segments:
        if not distance:
            continue
        if position <= distance:
            ux, uy = (x2 - x1) / distance, (y2 - y1) / distance
            x, y = x1 + ux * position, y1 + uy * position
            extent = min(7, total / 6)
            span = extent / 2
            return _polyline([
                (x - ux * extent - uy * span, y - uy * extent + ux * span),
                (x + ux * extent, y + uy * extent),
                (x - ux * extent + uy * span, y - uy * extent - ux * span),
            ])
        position -= distance
    return ""


def _process_edges(snapshot, by_id, result, horizon):
    """Replicate editor.js edgePath: trim flow drawings around the saved node centers."""
    edges, warnings = [], []
    transport_stats = result.get("flow_stats", {})
    resources = {r["id"]:r for r in result.get("resource", [])}
    for flow in snapshot.get("flows", []):
        a,b = by_id.get(flow["src"]),by_id.get(flow["dst"])
        if not a or not b:
            continue
        x,y = a["x"],a["y"]
        xx,yy = b["x"],b["y"]
        dx,dy = xx - x, yy - y
        title = f"{a['name']} → {b['name']}"
        stat = transport_stats.get(flow["id"], {})
        wait, pending = stat.get("wait"), stat.get("pending", 0)
        util = resources.get(flow.get("resource"), {}).get("util", 0)
        flagged = (wait is not None and wait >= .10 * horizon) or (pending > 0 and util >= 90)
        if flagged:
            measures = []
            if wait is not None:
                measures.append(f"среднее ожидание назначения {_ru(wait)} с")
            measures.extend([f"не назначено к концу смены: {pending}", f"загрузка логиста {_ru(util)}%"])
            warnings.append({"src": a["id"], "src_name": a["name"], "title": title,
                             "detail": "; ".join(measures).capitalize() + "."})
        if not dx and not dy:
            continue
        k = min(47 / abs(dx) if dx else float("inf"), 26 / abs(dy) if dy else float("inf"), .46)
        j = min(48 / abs(dx) if dx else float("inf"), 27 / abs(dy) if dy else float("inf"), .46)
        edges.append({"title": title, "wait": flagged,
                      "points": _polyline([(x+k*dx,y+k*dy), (xx-j*dx,yy-j*dy)])})
    return sorted(edges, key=lambda e: e["wait"]), warnings


def _spaghetti(snapshot, result, nodes):
    spatial = bool(snapshot.get("spatial"))
    configured = any(f.get("resource") for f in snapshot.get("flows", []))
    if not spatial or not configured:
        return {"available": False, "spatial": spatial, "configured": configured}

    by_id = {n["id"]:n for n in nodes}
    by_resource = {r["id"]: r.get("name", "Логист") for r in snapshot.get("resources", [])}
    grouped = {}
    workers = {}
    sequence = []
    totals = defaultdict(lambda: {"count": 0, "total": 0.0})
    # The event calendar already saves legs in execution order; keep a stable order on ties.
    for leg in result.get("routes", []):
        points = tuple(tuple(p) for p in leg["points"])
        loaded = leg["loaded"]
        key = (leg["src"], leg["dst"], loaded, points, leg["meters"])
        if key not in grouped:
            grouped[key] = {
                "index": len(grouped), "src": by_id[leg["src"]]["name"], "dst": by_id[leg["dst"]]["name"],
                "points": _polyline(points), "arrow": _path_arrow(points), "raw_points": points,
                "loaded": loaded, "meters": leg["meters"], "raw_meters": leg["meters"], "passages": 0, "total": 0.0,
                "workers": set(),
            }
        route = grouped[key]
        route["passages"] += 1
        route["total"] += leg["meters"]
        worker_key = (leg.get("resource"), leg.get("worker"))
        if worker_key not in workers:
            worker = by_resource.get(worker_key[0], "Логист")
            if worker_key[1] is not None:
                worker += f" №{worker_key[1]}"
            workers[worker_key] = {"index": len(workers), "name": worker}
        worker = workers[worker_key]
        route["workers"].add(worker["name"])
        # Compact: the sequence references reusable route geometries, rather than duplicating them.
        sequence.append([route["index"], worker["index"], leg.get("time")])
        totals[loaded]["count"] += 1
        totals[loaded]["total"] += leg["meters"]

    rows = sorted(grouped.values(), key=lambda p: (-p["total"], -p["passages"], p["src"],p["dst"]))
    for p in rows:
        p["workers"] = ", ".join(sorted(p["workers"]))
        p["total"] = round(p["total"], 2)
        p["meters"] = round(p["meters"], 2)
    empty, total = totals[False]["total"], totals[False]["total"] + totals[True]["total"]
    for loaded in (False, True):
        totals[loaded]["total"] = round(totals[loaded]["total"], 2)
    # Thick loaded lines below dashed empty lines: both still visible when they coincide.
    peak = max((p["passages"] for p in rows), default=1)
    for p in rows:
        p["width"] = round(1.7 + 4.3 * sqrt(p["passages"] / peak), 2)
        if p["loaded"]:
            p["width"] += 2
    paths = sorted((p for p in rows if p["arrow"]), key=lambda p: (not p["loaded"], p["passages"]))
    coordinates = snapshot.get("distance_mode") == "coordinates"
    scale = snapshot.get("units_per_meter") if coordinates else None
    scale_bar = None
    if scale:
        # Keep a readable scale using a 1/2/5 multiplier; do not attach a scale to manual distances.
        low = 42 / scale
        decade = 10 ** floor(log10(low))
        meters = next(decade * k for k in (1, 2, 5, 10) if decade * k >= low)
        scale_bar = {"meters": _ru(meters), "width": scale * meters}
    trace = {
        "workers": [w["name"] for w in workers.values()],
        "routes": [
            [p["src"], p["dst"], p["loaded"], p["raw_meters"]]
            for p in grouped.values()
        ],
        "legs": sequence,
    }
    return {
        "available": True, "coordinates": coordinates, "scale_bar": scale_bar,
        "workers": list(workers.values()), "trace": trace,
        "scale": snapshot.get("units_per_meter"),
        "paths": paths, "rows": rows, "empty": totals[False], "loaded": totals[True],
        "empty_share": round(100 * empty / total, 1) if total else None,
        "top_empty": next((p for p in rows if not p["loaded"] and p["total"] > 0), None),
        **_bounds(nodes, [pt for p in paths for pt in p["raw_points"]]),
    }


def visual_review(snapshot, result, horizon):
    nodes, stations = [], {}
    source_nodes = snapshot.get("nodes", [])
    definitions = {n["id"]: n for n in source_nodes}
    longest, reference = _longest_single_piece_operation(source_nodes, snapshot.get("flows", []))
    for entry in result.get("station", []):
        id_ = entry["id"]
        node = definitions[id_]
        observed = station_signal(entry, horizon)
        cycle = _cycle_signal(node, entry, reference if id_ == longest else None)
        signals = [signal for signal in (cycle, observed) if signal[0]]
        if observed[0] == "limit":
            signals.reverse()
        status, label, _ = signals[0] if signals else ("", "", "")
        stations[id_] = {
            **entry, "status": status, "label": label,
            "explanation": " ".join(x[2] for x in signals),
            "signals": [{"status": x[0], "label": x[1], "explanation": x[2]} for x in signals],
            "cycle_seconds": node.get("seconds"), "norm_seconds": node.get("norm_seconds"),
        }
    for index, node in enumerate(source_nodes, 1):
        status = stations.get(node["id"], {}).get("status", "")
        name = node["name"]
        nodes.append({**node, "short": name if len(name) <= 13 else name[:12].rstrip() + "…",
                      "kind_label": NODE_KIND.get(node["kind"], "Узел"), "status": status, "index": index,
                      "label": stations.get(node["id"], {}).get("label", ""),
                      "explanation": stations.get(node["id"], {}).get("explanation", "")})
    by_id = {n["id"]:n for n in nodes}
    edges, transport_alerts = _process_edges(snapshot, by_id, result, horizon)
    for alert in transport_alerts:
        origin = by_id[alert["src"]]
        alert["index"] = origin["index"]
        if not origin["status"]:
            origin.update(status="transport", label="Ждёт логиста", explanation=alert["detail"])
    for station in stations.values():
        station["index"] = by_id[station["id"]]["index"]
    spaghetti = _spaghetti(snapshot, result, nodes)
    bounds = ({k:spaghetti[k] for k in ("width", "height")}
              if spaghetti["available"] else _bounds(nodes))
    return {
        "layout": {"edges": edges, **bounds},
        "nodes": nodes, "stations": list(stations.values()),
        "alerts": [p for p in stations.values() if p["status"]],
        "transport_alerts": transport_alerts,
        "spaghetti": spaghetti,
    }

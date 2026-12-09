"""One-station siting trials for Euclidean logistics. Not a floor planner."""
from collections import Counter
from math import hypot

# Same envelope as the constructor's cards, in schematic (not physical) units.
CARD_X, CARD_Y = 92, 51
MAX_TRIALS = 12


def _routes(result):
    return Counter(
        (leg["src"], leg["dst"], leg["resource"], leg["loaded"])
        for leg in result.get("routes", [])
    )


def suggest_moves(config, base, station=None):
    if not config.get("spatial"):
        return "disabled", []
    if config.get("distance_mode") != "coordinates":
        return "manual", []
    passes = _routes(base)
    if not passes or (station and not any(station in leg[:2] for leg in passes)):
        return "no_routes", []

    nodes = config["nodes"]
    by_id = {node["id"]: node for node in nodes}
    points = {k: (n["x"], n["y"]) for k, n in by_id.items()}
    xmin, xmax = min(x for x, _ in points.values()), max(x for x, _ in points.values())
    ymin, ymax = min(y for _, y in points.values()), max(y for _, y in points.values())
    scale = config["units_per_meter"]
    proposals = []
    for i, n in enumerate(nodes):
        if n["kind"] not in ("operation", "quality") or (station and n["id"] != station):
            continue
        key = n["id"]
        weights = Counter()
        for (src, dst, _, _), quantity in passes.items():
            if src == key:
                weights[dst] += quantity
            elif dst == key:
                weights[src] += quantity
        if not weights:
            continue
        old_x, old_y = points[key]
        others = [p for k, p in points.items() if k != key]
        old_gap = min(max(abs(old_x-a)/CARD_X, abs(old_y-b)/CARD_Y) for a,b in others)
        clearance = min(1, old_gap)  # Existing tight layouts need not first be redesigned.
        anchors = [points[k] for k, _ in weights.most_common(5)]
        count = weights.total()
        centers = anchors + [
            (sum(points[k][0]*v for k,v in weights.items())/count,
             sum(points[k][1]*v for k,v in weights.items())/count)
        ]
        lattice = set(centers)
        for cx,cy in centers:
            lattice.add(((old_x + cx)/2, (old_y + cy)/2))
            lattice.update((cx+dx,cy+dy) for dx in (-CARD_X,0,CARD_X)
                           for dy in (-CARD_Y,0,CARD_Y))
        lattice.update((old_x,cy) for _,cy in centers)
        lattice.update((cx,old_y) for cx,_ in centers)
        lattice = {(round(max(xmin,min(xmax,x)), 1),round(max(ymin,min(ymax,y)), 1))
                   for x,y in lattice}
        def travel(p):
            x,y = p
            return sum(hypot(x-points[k][0],y-points[k][1])*w/scale for k,w in weights.items())
        current = travel((old_x,old_y))
        scored = []
        for x,y in lattice:
            if any((x,y)==(a,b) or max(abs(x-a)/CARD_X,abs(y-b)/CARD_Y) + 1e-9 < clearance
                   for a,b in others):
                continue
            gain = current - travel((x,y))
            if gain >= .01:
                scored.append((-gain, hypot(x-old_x,y-old_y), x, y))
        # Compare more positions when a single station was requested. Later reruns may change the routes.
        for j, (neg_gain, _, x, y) in enumerate(sorted(scored)[:MAX_TRIALS if station else 2]):
            edits = [("nodes",i,k,v) for k,v,old in (("x",x,old_x),("y",y,old_y)) if v != old]
            proposals.append((j,neg_gain,i,edits,(old_x,old_y),(x,y),count))
    selected = sorted(proposals)[:MAX_TRIALS]
    return "scored" if selected else "no_moves", selected


def align_manual_route_ends(config, node_index):
    """Match editor dragging; preserve dormant manual distances as entered."""
    node = config["nodes"][node_index]
    point = [node["x"], node["y"]]
    routes = config.get("routes")
    for route in routes if isinstance(routes, list) else ():
        points = route.get("points") if isinstance(route, dict) else None
        if not isinstance(points, list) or len(points) < 2:
            continue
        if route.get("src") == node["id"]:
            points[0] = point.copy()
        if route.get("dst") == node["id"]:
            points[-1] = point.copy()


def move_effect(config, base, alternative, edits, old, new):
    """Measure equal travel work; reject lower delivery counts or slower receipts."""
    node_index = edits[0][1]
    moved = config["nodes"][node_index]
    after = {n["id"]: (n["x"], n["y"]) for n in config["nodes"]}
    before = {**after, moved["id"]: old}
    baseline_routes, revised_routes = _routes(base), _routes(alternative)
    ids = {n["id"]: n["name"] for n in config["nodes"]}
    scale = config["units_per_meter"]
    before_m = after_m = before_s = after_s = 0.
    speeds = {r["id"]: r["speed"] for r in config["resources"] if r["kind"] == "transport"}
    details = []
    for (a,b,r,loaded), count in sorted((baseline_routes & revised_routes).items()):
        # Unchanged legs cancel in the delta and needn't be shown.
        if moved["id"] not in (a,b):
            continue
        x1,y1 = before[a]; x2,y2 = before[b]
        u1,v1 = after[a]; u2,v2 = after[b]
        p,q = hypot(x1-x2,y1-y2)/scale, hypot(u1-u2,v1-v2)/scale
        before_m += count*p
        after_m += count*q
        before_s += count*p/speeds[r]
        after_s += count*q/speeds[r]
        details.append(dict(src=ids[a], dst=ids[b], loaded=loaded, count=count,
                            before=round(p,2), after=round(q,2), effect=abs(p-q)*count))
    not_less = (alternative["accepted"] >= base["accepted"] and
                all(alternative["flow_stats"][k]["delivered"] >= v["delivered"]
                    for k,v in base["flow_stats"].items()))
    # Check earlier output, too: more output at the end must not hide a slower
    # delivery of any of the baseline's first items.
    on_time = all(b <= a + .01 for a,b in zip(base["acceptance"],alternative["acceptance"]))
    before_m, after_m, before_s, after_s = (round(v,2) for v in (before_m,after_m,before_s,after_s))
    saving = round(before_m-after_m,2)
    saving_s = round(before_s-after_s,2)
    if not not_less or not on_time or saving <= 0 or saving_s <= 0:
        return None
    return dict(name=moved["name"], old=old, new=new, move_m=round(hypot(old[0]-new[0],old[1]-new[1])/scale,2),
                routes=sorted(details,key=lambda row:row["effect"],reverse=True)[:5],
                comparable_count=sum(row["count"] for row in details),
                before_m=before_m,after_m=after_m,saving=saving,
                before_s=before_s,after_s=after_s,saving_s=saving_s,
                first_before=round(base["acceptance"][0],2) if base["acceptance"] else None,
                first_after=round(alternative["acceptance"][0],2) if alternative["acceptance"] else None,
                deliveries_before=base["trips"],deliveries_after=alternative["trips"])

"""Reproduce the v0.3 VENIO-C alternatives without Django."""
import csv,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from twin.domain import run_model
from twin.fixtures import venio

def changed(workers=1,last_batch=2,rm8=171):
    c=venio()
    next(r for r in c["resources"] if r["id"]=="log")["qty"]=workers
    next(n for n in c["nodes"] if n["id"]=="n8")["seconds"]=rm8
    for f in c["flows"]:
        if f["id"] in {"f8_9","f9_10"}:
            f["items"]={k:last_batch for k in f["items"]}
    return c

if __name__=="__main__":
    w=csv.writer(sys.stdout)
    w.writerow(["horizon_s","variant","accepted","first_accept_s","avg_wait_logist_s","logistics_pool_util_pct","vpp_s"])
    for h in (1200,1800):
        for label,config in [
            ("base",changed()),("rm8_120_only",changed(rm8=120)),
            ("last_batches_1_only",changed(last_batch=1)),("2_logists_only",changed(workers=2)),
            ("2_logists_and_last_batches_1",changed(workers=2,last_batch=1)),
            ("2_logists_last_batches_1_rm8_120",changed(workers=2,last_batch=1,rm8=120))]:
            r=run_model(config,h,10)
            w.writerow([h,label,r["accepted"],next(iter(r["acceptance"]),None),r["wait"],r["resource"][-1]["util"],r["vpp"]])

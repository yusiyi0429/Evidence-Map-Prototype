"""Demo server. Run: uv run uvicorn demo.app:app --port 8000"""
import json
import logging
import os
import queue
import threading
from datetime import date, datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from demo import auth, synth_data
from demo.answer import answer
from demo.personas import PERSONAS
from demo.state import derive
from pipeline.build import main as rebuild_graph
from pipeline.kb import ROOT, load_env, load_kb
from retrieval import tools
from retrieval.store import session

log = logging.getLogger(__name__)
app = FastAPI(title="health-evidence-graph demo")
app.middleware("http")(auth.gate)
app.include_router(auth.router)
STATIC = ROOT / "demo/static"


def _folder(pid: str):
    if pid not in PERSONAS:
        raise HTTPException(404, f"unknown persona {pid}")
    return synth_data.RUNTIME / pid


def _features(pid: str) -> list[dict]:
    days = _folder(pid) / "days.json"
    return derive(json.loads(days.read_text())) if days.exists() else []


def _days(pid: str) -> list[dict]:
    """The last 28 daily summaries, for the sparklines; the same file the features are derived from."""
    days = _folder(pid) / "days.json"
    return json.loads(days.read_text())[-28:] if days.exists() else []


def _conversation(pid: str) -> list[dict]:
    log = _folder(pid) / "conversation.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    """Liveness for the container healthcheck, open without a login: the app answers and Neo4j accepts a query."""
    with session() as s:
        s.run("RETURN 1").consume()
    return {"ok": True}


@app.get("/api/status")
def status():
    load_env()
    with session() as s:
        counts = s.run("MATCH (c:Claim) RETURN count(c) AS claims, "
                       "sum(CASE WHEN c.status = 'superseded' THEN 1 ELSE 0 END) AS superseded, "
                       "sum(CASE WHEN c.status = 'active' THEN 1 ELSE 0 END) AS reviewed").single(strict=True)
        sources = s.run("MATCH (s:Source) WHERE s.source_type <> 'Placeholder' RETURN count(s) AS n").single(strict=True)["n"]
    return {"mode": "llm" if os.environ.get("DEEPSEEK_API_KEY") else "offline",
            "model": os.environ.get("HKG_MODEL", "deepseek-flash"), "as_of": date.today().isoformat(),
            "claims": counts["claims"], "superseded": counts["superseded"], "reviewed": counts["reviewed"], "sources": sources,
            "auth": auth.enabled()}


@app.get("/api/personas")
def personas():
    return [{"id": pid, **p, "has_data": (_folder(pid) / "days.json").exists(), "features": _features(pid),
             "days": _days(pid), "conversation": _conversation(pid)} for pid, p in PERSONAS.items()]


@app.post("/api/personas/{pid}/regenerate")
def regenerate(pid: str):
    _folder(pid)
    synth_data.write(pid, date.today())
    return {"features": _features(pid)}


@app.delete("/api/personas/{pid}")
def delete_persona(pid: str):
    """Deletes daily summaries, derived features (computed from them, never stored) and the conversation log.
    The demo keeps no other cache: evidence packages are discarded when an answer ends."""
    _folder(pid)
    return {"removed": synth_data.delete(pid)}


class Ask(BaseModel):
    persona: str
    question: str


def _answer(req: Ask, on_step=lambda step: None) -> dict:
    """Answer for a persona and append it to that persona's conversation log. The log keeps the sentences and the
    claim ids they cite, not the evidence package: claims are looked up again when an old answer is opened."""
    features = _features(req.persona)
    result = answer(req.question, PERSONAS[req.persona]["population_ids"], date.today().isoformat(), features,
                    on_step)
    result["features"] = features
    folder = _folder(req.persona)
    if folder.exists():
        entry = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "question": req.question,
                 "mode": result["mode"], "refusal": result["refusal"], "faithfulness": result["faithfulness"],
                 "sentences": [{k: s.get(k) for k in ("text", "kind", "claim_ids", "feature_ids", "metric_ids",
                                                      "supported")}
                               for s in result["sentences"]]}
        with (folder / "conversation.jsonl").open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return result


@app.post("/api/ask")
def ask(req: Ask):
    _folder(req.persona)  # 404 for an unknown persona
    return _answer(req)


@app.post("/api/ask/stream")
def ask_stream(req: Ask):
    """/api/ask as NDJSON: one {"type": "step"} line per tool call while the answer is built, then one
    {"type": "result"} line (or {"type": "error"}). Only the checked answer is sent; model text is never streamed."""
    _folder(req.persona)
    events: queue.Queue = queue.Queue()

    def work():
        try:
            events.put({"type": "result", **_answer(req, lambda step: events.put({"type": "step", **step}))})
        except Exception as err:  # the 200 status is already sent, so the failure goes into the stream
            log.exception("answer failed")
            events.put({"type": "error", "message": str(err)})

    threading.Thread(target=work, daemon=True).start()

    def lines():
        while True:
            event = events.get()
            yield json.dumps(jsonable_encoder(event), ensure_ascii=False) + "\n"
            if event["type"] != "step":
                return

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.get("/api/labels")
def labels():
    """Concept and population labels, so the UI can say what a tool call looked up."""
    return {c["id"]: c["pref_label"] for c in load_kb()["concepts"]}


@app.get("/api/claims/{claim_id}")
def claim(claim_id: str):
    return tools.get_claim(claim_id)


@app.get("/api/metrics/{metric_id:path}")
def metric(metric_id: str):
    """A metric definition, for answers read back from the log (which keep only the ids they cite)."""
    return tools.get_metric_definition(metric_id)


@app.post("/api/claims/{claim_id}/supersede")
def supersede(claim_id: str):
    """Demo shortcut: end a claim's validity in the Neo4j projection only. The YAML is untouched, so
    /api/rebuild restores it; a real supersession is a reviewed YAML edit with superseded_by."""
    with session() as s:
        row = s.run("MATCH (c:Claim {id: $id}) SET c.valid_to = date(), c.status = 'superseded' "
                    "RETURN c.id AS id, toString(c.valid_to) AS valid_to", id=claim_id).single()
    if row is None:
        raise HTTPException(404, "unknown claim")
    return dict(row)


@app.post("/api/rebuild")
def rebuild():
    code = rebuild_graph()
    if code:
        raise HTTPException(500, "SHACL validation failed; see server log")
    return status()

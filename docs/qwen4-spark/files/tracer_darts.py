#!/usr/bin/env python3
"""tracer_darts.py â€” Hybrid Deterministic-Spine + Single-Hop LLM Edge-Oracle Tracer.

Architecture:
  1. Spine: Deterministic Python AST index (definitions, static calls, ambiguous dynamic sites).
  2. Dart: Parallel BFS walker over the spine from seed symbols (forward & backward).
     At ambiguous edges only, asks an OpenAI-compatible LLM one narrow single-hop JSON question
     using response_format={"type": "json_object"} (avoiding tool-call buffering like SGLang #55434).
  3. Verifier: Checks every model-claimed snippet against disk and resolves target symbols.
     Failed checks are marked "unverified", never silently promoted.
  4. Ledger: Shared thread-safe append-only JSONL edge ledger ("pheromone trail") for dedup
     and multi-seed cross-validation.
  5. Merger: Produces a verified edge graph plus an explicit frontier of unresolved edges.

Stdlib only (Python 3.10+). No secrets or hostnames hardcoded.

Example:
  python3 tracer_darts.py --repo ./src --seeds parse_config,handle_request \
      --base-url http://SPARK_HOST:8000/v1 --model qwen4-35b-a3b --workers 16
"""
import argparse
import ast
import concurrent.futures
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from pathlib import Path

STOP_BOUNDARY_MODULES = {
    "subprocess", "socket", "urllib", "http", "requests", "httpx", "aiohttp",
    "sqlite3", "psycopg2", "pymysql", "os", "shutil", "pathlib",
}


class PythonASTSpine:
    """Deterministic lexical symbol and call-site index over a Python repository."""

    def __init__(self, repo: Path, max_files: int = 400):
        self.repo = repo.resolve()
        self.files: dict[str, list[str]] = {}
        self.defs: dict[str, list[dict]] = defaultdict(list)       # sym -> [{file, line, end_line, kind}]
        self.static_out: dict[str, list[dict]] = defaultdict(list) # sym -> [edge]
        self.static_in: dict[str, list[dict]] = defaultdict(list)  # sym -> [edge]
        self.ambiguous: dict[str, list[dict]] = defaultdict(list)  # sym -> [ambiguous call sites]
        self._index(max_files)

    def _index(self, max_files: int):
        py_files = sorted(
            p for p in self.repo.rglob("*.py")
            if not any(part.startswith(".") or part in ("__pycache__", "venv", ".venv", "node_modules") for part in p.parts)
        )[:max_files]

        for p in py_files:
            rel = str(p.relative_to(self.repo)).replace("\\", "/")
            try:
                src = p.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(src, filename=rel)
            except Exception:
                continue
            lines = src.splitlines()
            self.files[rel] = lines

            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    self.defs[node.name].append({
                        "file": rel,
                        "line": node.lineno,
                        "end_line": getattr(node, "end_lineno", node.lineno),
                        "kind": "class" if isinstance(node, ast.ClassDef) else "func",
                    })

        # Second pass: resolve lexical calls inside each function body
        for rel, lines in self.files.items():
            try:
                tree = ast.parse("\n".join(lines), filename=rel)
            except Exception:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                caller = node.name
                for sub in ast.walk(node):
                    if not isinstance(sub, ast.Call):
                        continue
                    ln = getattr(sub, "lineno", node.lineno)
                    snippet = lines[ln - 1].strip() if 0 < ln <= len(lines) else ""
                    callee, is_ambig, boundary = self._classify_call(sub)
                    if boundary:
                        edge = {
                            "from": {"file": rel, "line": ln, "sym": caller},
                            "to": {"file": "<boundary>", "line": 0, "sym": callee},
                            "kind": "boundary",
                            "evidence": {"file": rel, "line": ln, "snippet": snippet},
                            "verdict": "static",
                            "confidence": 1.0,
                        }
                        self.static_out[caller].append(edge)
                        continue
                    if callee and callee in self.defs and len(self.defs[callee]) == 1 and not is_ambig:
                        tgt = self.defs[callee][0]
                        edge = {
                            "from": {"file": rel, "line": ln, "sym": caller},
                            "to": {"file": tgt["file"], "line": tgt["line"], "sym": callee},
                            "kind": "call",
                            "evidence": {"file": rel, "line": ln, "snippet": snippet},
                            "verdict": "static",
                            "confidence": 1.0,
                        }
                        self.static_out[caller].append(edge)
                        self.static_in[callee].append(edge)
                    elif is_ambig or (callee and callee in self.defs and len(self.defs[callee]) > 1):
                        candidates = self.defs.get(callee, [])[:8] if callee else []
                        ctx_lo = max(0, ln - 5)
                        ctx_hi = min(len(lines), ln + 4)
                        self.ambiguous[caller].append({
                            "file": rel,
                            "line": ln,
                            "sym": caller,
                            "raw_callee": callee or "<dynamic>",
                            "snippet": snippet,
                            "context": "\n".join(f"{i+1}: {lines[i]}" for i in range(ctx_lo, ctx_hi)),
                            "candidates": candidates,
                        })

    def _classify_call(self, call: ast.Call):
        fn = call.func
        if isinstance(fn, ast.Name):
            if fn.id in ("getattr", "eval", "exec", "__import__"):
                return fn.id, True, False
            return fn.id, False, False
        if isinstance(fn, ast.Attribute):
            root = fn.value
            if isinstance(root, ast.Name) and root.id in STOP_BOUNDARY_MODULES:
                return f"{root.id}.{fn.attr}", False, True
            # Method or attribute call on dynamic receiver -> ambiguous if defined locally
            return fn.attr, (fn.attr in self.defs), False
        return None, True, False

    def verify_snippet(self, file_rel: str, line: int, snippet: str) -> bool:
        lines = self.files.get(file_rel)
        if not lines or not snippet:
            return False
        lo = max(0, line - 4)
        hi = min(len(lines), line + 4)
        window = "\n".join(lines[lo:hi])
        clean = snippet.strip()
        return clean in window or (len(clean) >= 12 and clean[:24] in window)


def ask_edge_oracle(
    *,
    base_url: str,
    api_key: str,
    model: str,
    site: dict,
    question: str,
    effort: str = "off",
    temperature: float = 0.7,
    top_p: float = 0.80,
    top_k: int = 20,
    presence_penalty: float = 0.0,
    timeout: float = 60.0,
) -> dict:
    """Single-hop JSON oracle via response_format (no tool calls -> zero #55434 buffering)."""
    sys_msg = (
        "You are a single-hop static-analysis edge oracle. Answer strictly in valid JSON with keys: "
        '{"flows": "yes"|"no"|"unknown", "target_file": str, "target_line": int, "target_sym": str, '
        '"kind": "call"|"arg"|"field"|"string"|"config"|"test", "evidence_snippet": str, "confidence": float}. '
        "Copy evidence_snippet verbatim from the provided code. Never invent files or lines; use flows=\"unknown\" if unsure."
    )
    user_msg = (
        f"Question: {question}\n"
        f"Caller: {site['sym']} at {site['file']}:{site['line']}\n"
        f"Call expression: {site['raw_callee']}\n"
        f"Candidate local definitions: {json.dumps(site['candidates'])}\n"
        f"Code context:\n{site['context']}\n"
        "Resolve whether this call edge flows to one of the candidate targets (or another boundary). JSON only."
    )
    extra_body = {"top_k": top_k}
    if effort == "off":
        extra_body["chat_template_kwargs"] = {"enable_thinking": False}
    else:
        extra_body["chat_template_kwargs"] = {"reasoning_effort": effort}

    payload = {
        "model": model,
        "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}],
        "temperature": temperature,
        "top_p": top_p,
        "presence_penalty": presence_penalty,
        "max_tokens": 512 if effort == "off" else 1536,
        "response_format": {"type": "json_object"},
        "extra_body": extra_body,
        "stream": False,
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", errors="replace"))
        text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "{}"
        parsed = json.loads(text)
        return {"ok": True, "parsed": parsed, "elapsed_s": round(time.perf_counter() - t0, 3)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200], "elapsed_s": round(time.perf_counter() - t0, 3)}


class SharedLedger:
    """Thread-safe append-only edge ledger (pheromone trail) shared by all concurrent darts."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.edges: dict[tuple, dict] = {}
        self.seen_by: dict[tuple, set] = defaultdict(set)
        self.frontier: list[dict] = []
        if path.exists():
            path.unlink()

    def record_edge(self, dart_id: str, seed: str, direction: str, hop: dict) -> bool:
        key = (
            hop["from"]["file"], hop["from"]["line"], hop["from"]["sym"],
            hop["to"]["file"], hop["to"]["line"], hop["to"]["sym"], hop["kind"],
        )
        with self._lock:
            is_new = key not in self.edges
            self.seen_by[key].add(seed)
            if is_new:
                self.edges[key] = hop
            row = {"dart": dart_id, "seed": seed, "direction": direction, "hop": hop}
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            return is_new

    def record_frontier(self, item: dict):
        with self._lock:
            self.frontier.append(item)


def run_dart(
    dart_id: str,
    seed: str,
    direction: str,
    spine: PythonASTSpine,
    ledger: SharedLedger,
    args,
):
    """Deterministic BFS walker over spine; invokes single-hop LLM oracle only on ambiguous edges."""
    visited = set()
    q = deque([(seed, 0)])
    oracle_calls = 0

    while q:
        sym, depth = q.popleft()
        if sym in visited or depth >= args.max_hops:
            if depth >= args.max_hops and sym not in visited:
                ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "reason": "hop_budget"})
            continue
        visited.add(sym)

        # 1. Deterministic lexical edges from spine
        static_edges = spine.static_out.get(sym, []) if direction == "forward" else spine.static_in.get(sym, [])
        for edge in static_edges:
            ledger.record_edge(dart_id, seed, direction, edge)
            if edge["kind"] == "boundary":
                ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "boundary": edge["to"]["sym"], "reason": "process_or_io_boundary"})
                continue
            nxt = edge["to"]["sym"] if direction == "forward" else edge["from"]["sym"]
            if nxt not in visited:
                q.append((nxt, depth + 1))

        # 2. Ambiguous dynamic edges -> single-hop LLM oracle (forward only)
        if direction == "forward":
            for site in spine.ambiguous.get(sym, [])[: args.max_oracle_per_sym]:
                if oracle_calls >= args.max_oracle_per_dart:
                    ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "site": site["snippet"], "reason": "oracle_budget"})
                    break
                oracle_calls += 1
                res = ask_edge_oracle(
                    base_url=args.base_url, api_key=args.api_key, model=args.model,
                    site=site, question=args.question, effort=args.effort,
                    temperature=args.temperature, top_p=args.top_p, top_k=args.top_k,
                    presence_penalty=args.presence_penalty,
                )
                if not res["ok"]:
                    ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "site": site["snippet"], "reason": f"oracle_err:{res['error']}"})
                    continue
                p = res["parsed"]
                flows = str(p.get("flows", "unknown")).lower()
                if flows != "yes":
                    if flows == "unknown":
                        ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "site": site["snippet"], "reason": "model_unknown"})
                    continue
                ev_snip = str(p.get("evidence_snippet") or site["snippet"])
                verified = spine.verify_snippet(site["file"], site["line"], ev_snip)
                tgt_sym = str(p.get("target_sym") or site["raw_callee"])
                tgt_file = str(p.get("target_file") or "")
                tgt_line = int(p.get("target_line") or 0)
                if tgt_sym in spine.defs and not tgt_file:
                    tgt_file = spine.defs[tgt_sym][0]["file"]
                    tgt_line = spine.defs[tgt_sym][0]["line"]
                verdict = "model" if (verified and tgt_file in spine.files) else "unverified"
                hop = {
                    "from": {"file": site["file"], "line": site["line"], "sym": sym},
                    "to": {"file": tgt_file or "<unresolved>", "line": tgt_line, "sym": tgt_sym},
                    "kind": str(p.get("kind") or "call"),
                    "evidence": {"file": site["file"], "line": site["line"], "snippet": ev_snip[:160]},
                    "verdict": verdict,
                    "confidence": float(p.get("confidence") or 0.5),
                }
                ledger.record_edge(dart_id, seed, direction, hop)
                if verdict == "unverified":
                    ledger.record_frontier({"dart": dart_id, "seed": seed, "sym": sym, "target": tgt_sym, "reason": "unverified_evidence"})
                elif tgt_sym not in visited:
                    q.append((tgt_sym, depth + 1))

    return {"dart": dart_id, "seed": seed, "direction": direction, "visited": len(visited), "oracle_calls": oracle_calls}


def main():
    ap = argparse.ArgumentParser(description="Hybrid deterministic-spine + single-hop LLM edge-oracle tracer.")
    ap.add_argument("--repo", required=True, help="Target Python repository path")
    ap.add_argument("--seeds", required=True, help="Comma-separated seed symbol names")
    ap.add_argument("--question", default="Does data or control flow from this call site to one of the candidate targets?")
    ap.add_argument("--base-url", default=os.environ.get("TRACER_BASE_URL", "http://127.0.0.1:8000/v1"))
    ap.add_argument("--api-key", default=os.environ.get("TRACER_API_KEY", "none"))
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--effort", default="off", choices=["off", "low", "high"])
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.80)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--presence-penalty", type=float, default=0.0)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--max-hops", type=int, default=5)
    ap.add_argument("--max-oracle-per-sym", type=int, default=4)
    ap.add_argument("--max-oracle-per-dart", type=int, default=12)
    ap.add_argument("--bidirectional", action="store_true", help="Launch both forward and backward darts per seed")
    ap.add_argument("--out-dir", default="./tracer_out")
    args = ap.parse_args()

    t0 = time.perf_counter()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    spine = PythonASTSpine(Path(args.repo))
    ledger = SharedLedger(out_dir / "ledger.jsonl")

    seeds = [s.strip() for s in args.seeds.split(",") if s.strip()]
    dart_specs = []
    idx = 0
    for s in seeds:
        idx += 1
        dart_specs.append((f"d{idx:02d}f", s, "forward"))
        if args.bidirectional:
            dart_specs.append((f"d{idx:02d}b", s, "backward"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        dart_stats = list(ex.map(lambda sp: run_dart(sp[0], sp[1], sp[2], spine, ledger, args), dart_specs))

    # Merge ledger: separate verified static, verified model, unverified, and cross-validated edges
    verified_static, verified_model, unverified, cross_val = [], [], [], []
    for k, hop in ledger.edges.items():
        seeds_hit = sorted(ledger.seen_by[k])
        entry = {**hop, "seen_by_seeds": seeds_hit}
        if len(seeds_hit) > 1:
            cross_val.append(entry)
        if hop["verdict"] == "static":
            verified_static.append(entry)
        elif hop["verdict"] == "model":
            verified_model.append(entry)
        else:
            unverified.append(entry)

    report = {
        "repo_files_indexed": len(spine.files),
        "symbols_indexed": len(spine.defs),
        "darts_run": len(dart_specs),
        "wall_s": round(time.perf_counter() - t0, 2),
        "total_oracle_calls": sum(d["oracle_calls"] for d in dart_stats),
        "counts": {
            "static_edges": len(verified_static),
            "model_verified_edges": len(verified_model),
            "unverified_edges": len(unverified),
            "cross_validated_edges": len(cross_val),
            "frontier_items": len(ledger.frontier),
        },
        "dart_stats": dart_stats,
        "verified_model_edges": verified_model,
        "unverified_edges": unverified,
        "cross_validated_edges": cross_val,
        "frontier": ledger.frontier[:50],
    }
    (out_dir / "trace_graph.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["counts"], indent=2))
    print(f"Done in {report['wall_s']}s ({report['total_oracle_calls']} oracle calls) -> {out_dir / 'trace_graph.json'}")


if __name__ == "__main__":
    main()


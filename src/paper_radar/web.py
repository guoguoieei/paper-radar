"""
本地看板 + JSON API
===================

纯标准库 http.server，不引入 Flask。端口默认 8402。
打开 http://127.0.0.1:8402 就是看板，右边是接口列表。

接口（和番茄雷达一个套路，方便复用看板习惯）：
    GET /api/meta                     本地库概况
    GET /api/papers?q=&tier=&sort=&top=   文献列表（可筛可得性、可排序）
    GET /api/paper?id=<归一化标题>     单篇详情
    GET /api/probe?doi=               即时探测某篇
    GET /api/score?q=                 对本地库重新排序
"""

import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import store, probe, scoring

DASHBOARD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>文献雷达 Paper Radar</title>
<style>
:root{--bg:#0f1115;--card:#171a21;--line:#252a34;--ink:#e8ebf0;--dim:#8a93a3;--ok:#43d17a;--warn:#e0b34c;--bad:#d9636b}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"PingFang SC",sans-serif}
header{padding:18px 22px;border-bottom:1px solid var(--line);display:flex;gap:18px;align-items:baseline}
h1{font-size:17px;margin:0;letter-spacing:.5px}
.stat{color:var(--dim);font-size:13px}.stat b{color:var(--ink);font-weight:600}
main{padding:18px 22px;max-width:1000px}
.bar{display:flex;gap:8px;margin-bottom:14px}
input,select{background:var(--card);border:1px solid var(--line);color:var(--ink);padding:8px 10px;border-radius:6px;outline:none}
input{flex:1}
.item{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin-bottom:10px}
.title{font-weight:600;margin-bottom:4px}
.meta{color:var(--dim);font-size:12px}
.tag{display:inline-block;padding:1px 7px;border-radius:4px;font-size:11px;margin-right:6px;border:1px solid}
.t-oa_pdf{color:var(--ok);border-color:var(--ok)}.t-oa_landing{color:var(--warn);border-color:var(--warn)}
.t-preprint{color:#9d8cf5;border-color:#9d8cf5}.t-abstract{color:var(--warn);border-color:var(--warn)}
.t-closed{color:var(--bad);border-color:var(--bad)}
.score{float:right;font-size:18px;font-weight:700;color:var(--ok)}
.pick{background:linear-gradient(180deg,#1b2230,#151922);border:1px solid #2b3446;border-radius:10px;padding:14px 16px;margin-bottom:18px}
.pick h2{font-size:13px;color:var(--dim);font-weight:500;margin:0 0 10px;letter-spacing:1px}
.pick .item{background:transparent;border:0;padding:8px 0;margin:0;border-bottom:1px dashed var(--line)}
.pick .item:last-child{border-bottom:0}
.why{color:#9fb4d0;font-size:12px;margin-top:4px}
</style></head>
<body>
<header><h1>文献雷达</h1><span class="stat">库内 <b id="n">—</b> 篇</span>
<span class="stat">开放全文 <b id="oa">—</b> 篇</span><span class="stat">快照 <b id="s">—</b> 份</span></header>
<main>
<div class="bar">
  <input id="q" placeholder="在本地库里搜标题/摘要…">
  <select id="tier"><option value="">全部可得性</option>
    <option value="oa_pdf">开放全文</option><option value="oa_landing">免费落地页</option>
    <option value="preprint">预印本</option><option value="abstract">仅题录</option>
    <option value="closed">付费墙</option></select>
</div>
<section id="pick"></section>
<div id="list"></div>
</main>
<script>
const label={oa_pdf:"开放全文",oa_landing:"免费落地页",preprint:"预印本",abstract:"仅题录",closed:"付费墙"};
async function load(){
  const q=document.getElementById('q').value.trim();
  const tier=document.getElementById('tier').value;
  const r=await fetch(`/api/papers?top=60&q=${encodeURIComponent(q)}&tier=${tier}`);
  const d=await r.json();
  document.getElementById('list').innerHTML=d.papers.map(p=>`
    <div class="item">
      <div class="score">${p.score?p.score.total:'—'}</div>
      <div class="title">${p.title}</div>
      <div class="meta">
        <span class="tag t-${p.availability.tier}">${label[p.availability.tier]||p.availability.tier}</span>
        ${p.year||''} · ${p.venue||'来源未知'} · 被引 ${p.citations||0}
        ${p.availability.note?' · '+p.availability.note:''}
      </div>
    </div>`).join('')||'<div class="meta">本地库还没有数据，先跑 paper-radar search。</div>';
}
async function meta(){
  const m=await (await fetch('/api/meta')).json();
  document.getElementById('n').textContent=m.papers;
  document.getElementById('oa').textContent=m.open_fulltext;
  document.getElementById('s').textContent=m.snapshots;
}
document.getElementById('q').addEventListener('input',load);
document.getElementById('tier').addEventListener('change',load);
async function digest(){
  try{
    const d=await (await fetch('/api/digest?top=5&rows=8')).json();
    if(!d.picked||!d.picked.length) return;
    document.getElementById('pick').innerHTML=`<div class="pick">
      <h2>本周推荐 · 扫了 ${d.scanned} 条，挑出 ${d.picked.length} 篇</h2>
      ${d.picked.map(p=>`<div class="item">
        <div class="score">${p.score}</div>
        <div class="title">${p.title}</div>
        <div class="why">${p.why}</div>
      </div>`).join('')}</div>`;
  }catch(e){}
}
meta();digest();load();
</script></body></html>"""


_DIGEST_CACHE = {"key": None, "ts": 0.0, "data": None}
_DIGEST_TTL = 3600          # 推荐结果缓存一小时，避免每次刷新都重扫


class Handler(BaseHTTPRequestHandler):
    data_dir = None

    def log_message(self, fmt, *args):        # 静默访问日志，避免刷屏
        pass

    def _send(self, payload, status=200, content_type="application/json; charset=utf-8"):
        body = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(
            payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):                          # noqa: N802 - http.server 的约定命名
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self._send(DASHBOARD, content_type="text/html; charset=utf-8")

        if path == "/api/digest":
            import time
            from . import digest, interest
            top = int((qs.get("top") or ["5"])[0])
            rows = int((qs.get("rows") or ["10"])[0])
            key = f"{top}-{rows}"
            if (_DIGEST_CACHE["data"] and _DIGEST_CACHE["key"] == key
                    and time.time() - _DIGEST_CACHE["ts"] < _DIGEST_TTL):
                return self._send(_DIGEST_CACHE["data"])
            profile = interest.load_profile()
            result = digest.build(profile, rows=rows, top=top)
            payload = {"picked": result["picked"], "scanned": result["scanned"],
                       "unique": result["unique"]}
            _DIGEST_CACHE.update({"key": key, "ts": time.time(), "data": payload})
            return self._send(payload)

        if path == "/api/meta":
            return self._send(store.meta(self.data_dir))

        if path == "/api/papers":
            from . import interest
            papers = store.load_library(self.data_dir)
            # 看板列表也按兴趣画像排，而不是旧的四维分
            scoring.rank(papers, query="", profile=interest.load_profile())
            query = (qs.get("q") or [""])[0].strip().lower()
            tier = (qs.get("tier") or [""])[0]
            if query:
                papers = [p for p in papers
                          if query in p.title.lower() or query in p.abstract.lower()]
            if tier:
                papers = [p for p in papers if p.availability.tier == tier]
            papers.sort(key=lambda p: (p.score or {}).get("total", 0), reverse=True)
            top = int((qs.get("top") or ["60"])[0])
            return self._send({"count": len(papers), "papers": [p.to_dict() for p in papers[:top]]})

        if path == "/api/paper":
            key = (qs.get("id") or [""])[0]
            for paper in store.load_library(self.data_dir):
                if paper.norm_title == key:
                    return self._send(paper.to_dict())
            return self._send({"error": "not found"}, status=404)

        if path == "/api/probe":
            doi = (qs.get("doi") or [""])[0]
            email = (qs.get("email") or ["radar@example.com"])[0]
            avail = probe.probe_doi(doi, email)
            return self._send({"doi": doi, "availability": avail.__dict__ | {"label": avail.label}})

        if path == "/api/score":
            query = (qs.get("q") or [""])[0]
            papers = store.load_library(self.data_dir)
            scoring.rank(papers, query=query)
            return self._send({"papers": [p.to_dict() for p in papers[:30]]})

        return self._send({"error": "unknown endpoint"}, status=404)


def main(argv=None):
    """给 console script 用的入口，支持 --port / --data-dir。"""
    import argparse
    parser = argparse.ArgumentParser(prog="paper-radar-web", description="文献雷达看板")
    parser.add_argument("--port", type=int, default=8402)
    parser.add_argument("--data-dir", default=None)
    args = parser.parse_args(argv)
    serve(port=args.port, data_dir=args.data_dir)


def serve(port=8402, data_dir=None):
    Handler.data_dir = data_dir
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"文献雷达看板已启动： http://127.0.0.1:{port}")
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")

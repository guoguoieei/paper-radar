"""
MCP Server（给 AI 助手直接调用）
==============================

MCP = Model Context Protocol，一个让 Claude Code / Cursor / Codex 这类客户端
「安装」外部能力的协议。装好之后，你直接说「帮我找几篇讲 X 的文献、看哪些能白下」，
助手就会调用这里的工具，而不是靠模型自己瞎编。

实现方式：标准输入输出上跑 JSON-RPC 2.0（stdio 传输），零第三方依赖。
提供的工具：
    search_papers   检索并打分
    probe_paper     探测某篇（按 DOI）能不能白拿
    rank_papers     对本地库重新排序
    list_downloadable  列出可直接下载的文献
"""

import json
import sys

from . import __version__, sources, probe, scoring, store

TOOLS = [
    {
        "name": "search_papers",
        "description": "跨库检索文献（Crossref/arXiv/OpenAlex），自动去重、四维评分，返回最值得先读的几篇。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索词，中英文均可"},
                "rows": {"type": "integer", "description": "每个源取多少条，默认 20"},
                "top": {"type": "integer", "description": "返回前几条，默认 10"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "weekly_digest",
        "description": "按用户兴趣画像扫一批新文献，返回「这周值得读的几篇」，每篇带一句为什么读。这是首选工具，用户问『最近有什么值得看的』时用它。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "top": {"type": "integer", "description": "返回几篇，默认 5"},
                "rows": {"type": "integer", "description": "每个检索词取多少条，默认 12"},
            },
        },
    },
    {
        "name": "probe_paper",
        "description": "按 DOI 探测这篇文献有没有免费全文，返回可得性分层与免费链接。",
        "inputSchema": {
            "type": "object",
            "properties": {"doi": {"type": "string"}},
            "required": ["doi"],
        },
    },
    {
        "name": "rank_papers",
        "description": "对本地库重新打分排序，解释为什么某篇排在前面。",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "top": {"type": "integer"}},
        },
    },
    {
        "name": "list_downloadable",
        "description": "列出本地库里可以直接下载的开放全文（含 PDF 直链）。",
        "inputSchema": {
            "type": "object",
            "properties": {"top": {"type": "integer"}},
        },
    },
]


def call_tool(name, args):
    if name == "search_papers":
        papers, errors = sources.search(
            args["query"], rows=int(args.get("rows", 20)),
            sources=("crossref", "arxiv", "openalex"), quiet=True)
        scoring.rank(papers, query=args["query"])
        top = int(args.get("top", 10))
        return {
            "count": len(papers),
            "errors": errors,
            "papers": [{
                "title": p.title, "year": p.year, "venue": p.venue,
                "citations": p.citations, "doi": p.doi,
                "availability": p.availability.label,
                "score": (p.score or {}).get("total"),
            } for p in papers[:top]],
        }

    if name == "weekly_digest":
        from . import digest, interest
        profile = interest.load_profile()
        result = digest.build(profile, rows=int(args.get("rows", 12)),
                              top=int(args.get("top", 5)))
        return {"scanned": result["scanned"], "unique": result["unique"],
                "picked": result["picked"]}

    if name == "probe_paper":
        avail = probe.probe_doi(args["doi"], sources.DEFAULT_MAILTO)
        return {"doi": args["doi"], "tier": avail.tier, "label": avail.label,
                "pdf_url": avail.pdf_url, "landing_url": avail.landing_url,
                "note": avail.note}

    if name == "rank_papers":
        papers = store.load_library()
        query = args.get("query", "")
        scoring.rank(papers, query=query, top=int(args.get("top", 10)))
        return {"papers": [{
            "title": p.title, "score": p.score["total"],
            "breakdown": p.score["breakdown"],
        } for p in papers[:int(args.get("top", 10))]]}

    if name == "list_downloadable":
        papers = [p for p in store.load_library()
                  if p.availability.tier in ("oa_pdf", "oa_landing")]
        papers.sort(key=lambda p: (p.score or {}).get("total", 0), reverse=True)
        return {"count": len(papers),
                "papers": [{"title": p.title, "pdf_url": p.availability.pdf_url,
                            "doi": p.doi} for p in papers[:int(args.get("top", 20))]]}

    raise ValueError(f"未知工具：{name}")


def handle(msg):
    """处理一条 JSON-RPC 消息，返回响应 dict（通知类消息返回 None）。"""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params", {})

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "paper-radar", "version": __version__},
        }}

    if method in ("notifications/initialized", "initialized"):
        return None

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            result = call_tool(name, args)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            }}
        except Exception as exc:               # noqa: BLE001
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "isError": True,
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
            }}

    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": -32601, "message": f"未知方法：{method}"}}


def main():
    """stdio 循环：一行一条 JSON。"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

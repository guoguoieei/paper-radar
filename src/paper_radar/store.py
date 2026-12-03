"""
本地库（store）
==============

每次检索的结果存成一个快照文件，方便：
- 回头查「上周搜过什么」
- 两份快照做差分，看某个方向是不是在冒新东西

目录结构：
    data/snapshots/2026-12-03-2230.json
    data/papers.json          # 全量去重后的总库
"""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from .schema import Paper

DEFAULT_DIR = Path(os.environ.get("PAPER_RADAR_DATA", Path.cwd() / "data"))


def _atomic_write(path, payload):
    """先写临时文件再替换，避免写到一半中断留下坏 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent),
                                     delete=False, suffix=".tmp") as tmp:
        json.dump(payload, tmp, ensure_ascii=False, indent=2)
        tmp_path = tmp.name
    os.replace(tmp_path, path)


def save_snapshot(papers, query="", base_dir=None):
    base_dir = Path(base_dir or DEFAULT_DIR)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    path = base_dir / "snapshots" / f"{stamp}.json"
    _atomic_write(path, {
        "query": query,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "count": len(papers),
        "papers": [p.to_dict() for p in papers],
    })
    _merge_into_library(papers, base_dir)
    return path


def _merge_into_library(papers, base_dir):
    """把新检索并入总库，按归一化标题去重，保留得分更高的那条。"""
    lib_path = base_dir / "papers.json"
    library = {}
    if lib_path.exists():
        try:
            for item in json.loads(lib_path.read_text(encoding="utf-8")):
                paper = Paper.from_dict(item)
                library[paper.norm_title] = paper
        except Exception:      # noqa: BLE001 - 库损坏时宁可从空开始，也不阻塞新检索
            library = {}
    for paper in papers:
        key = paper.norm_title
        old = library.get(key)
        if old is None:
            library[key] = paper
        else:
            old_total = (old.score or {}).get("total", -1)
            new_total = (paper.score or {}).get("total", -1)
            if new_total > old_total:
                library[key] = paper
            elif paper.abstract and len(paper.abstract) > len(old.abstract):
                old.abstract = paper.abstract
    _atomic_write(lib_path, [p.to_dict() for p in library.values()])


def load_library(base_dir=None):
    base_dir = Path(base_dir or DEFAULT_DIR)
    path = base_dir / "papers.json"
    if not path.exists():
        return []
    return [Paper.from_dict(item) for item in json.loads(path.read_text(encoding="utf-8"))]


def latest_snapshot(base_dir=None):
    base_dir = Path(base_dir or DEFAULT_DIR)
    folder = base_dir / "snapshots"
    if not folder.exists():
        return None, []
    files = sorted(folder.glob("*.json"))
    if not files:
        return None, []
    path = files[-1]
    data = json.loads(path.read_text(encoding="utf-8"))
    return path, [Paper.from_dict(p) for p in data.get("papers", [])]


def meta(base_dir=None):
    """给前端/API 用的概览信息。"""
    base_dir = Path(base_dir or DEFAULT_DIR)
    library = load_library(base_dir)
    folder = base_dir / "snapshots"
    snaps = sorted(folder.glob("*.json")) if folder.exists() else []
    return {
        "papers": len(library),
        "snapshots": len(snaps),
        "latest_snapshot": snaps[-1].stem if snaps else None,
        "open_fulltext": sum(1 for p in library if p.availability.tier == "oa_pdf"),
    }

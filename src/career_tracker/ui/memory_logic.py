"""Career Tracker — Gradio Web UI

Run with:
    py ui.py

Then open http://localhost:7860 in your browser.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo
from pathlib import Path

from career_tracker.ui.utils import *

def explore_memory(collection_name: str, query: str = ""):
    from career_tracker.memory.store import get_memory_store
    import html as _h
    import json
    
    try:
        store = get_memory_store()
        coll = store._get_collection(collection_name)
        
        if query.strip():
            results = store.search(collection_name, query.strip(), n_results=50)
            items = []
            for r in results:
                items.append({
                    "id": r["id"],
                    "content": r["content"],
                    "metadata": r["metadata"],
                    "dist": r.get("distance")
                })
        else:
            data = coll.get()
            docs = data.get("documents", [])
            metas = data.get("metadatas", [])
            ids = data.get("ids", [])
            items = []
            for idx in range(len(ids)):
                items.append({
                    "id": ids[idx],
                    "content": docs[idx] if docs[idx] else "",
                    "metadata": metas[idx] if metas[idx] else {},
                    "dist": None
                })
            
        if not items:
            return f"<p style='color:#94a3b8;padding:16px;'>No records found in '{collection_name}'.</p>"
            
        cards = ""
        for it in items:
            dist_badge = f"<span style='font-size:11px;color:#cbd5e1;background:rgba(255,255,255,0.1);padding:2px 6px;border-radius:4px;'>Distance: {it['dist']:.3f}</span>" if it["dist"] is not None else ""
            meta_str = json.dumps(it["metadata"], indent=2) if it["metadata"] else "{}"
            cards += f'''
            <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.08);border-radius:8px;padding:14px;margin-bottom:12px;">
                <div style="display:flex;justify-content:space-between;margin-bottom:8px;">
                    <span style="font-size:12px;font-family:monospace;color:#38bdf8;">ID: {_h.escape(it['id'])}</span>
                    {dist_badge}
                </div>
                <div style="font-size:14px;color:#e2e8f0;white-space:pre-wrap;margin-bottom:10px;line-height:1.5;">{_h.escape(it['content'])}</div>
                <details>
                    <summary style="font-size:12px;color:#94a3b8;cursor:pointer;user-select:none;">View Metadata</summary>
                    <pre style="background:#0f172a;padding:8px;border-radius:4px;font-size:11px;color:#a78bfa;margin-top:6px;overflow-x:auto;">{_h.escape(meta_str)}</pre>
                </details>
            </div>
            '''
            
        return f"<div style='max-height:600px;overflow-y:auto;padding-right:8px;'>{cards}</div>"
    except Exception as e:
        return f"<p style='color:#ef4444;'>Error: {e}</p>"


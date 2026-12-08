#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公共工具：配置加载、路径、CSV 读写、LLM 调用"""

import csv
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"

PIPELINE_CFG = CONFIG_DIR / "pipeline.yaml"
RULES_CFG = CONFIG_DIR / "rules.yaml"

TOPICS_CSV = DATA_DIR / "topics.csv"
POSTS_CSV = DATA_DIR / "posts.csv"
METRICS_CSV = DATA_DIR / "metrics.csv"

TOPIC_FIELDS = [
    "id", "created", "source", "source_url", "raw_material",
    "theme", "hook_draft", "score", "status", "note",
]

POST_FIELDS = [
    "id", "topic_id", "created", "title", "hook", "body",
    "option_a", "option_b", "option_c",
    "ending_a", "ending_b", "ending_c",
    "tags", "cover_path", "check_status", "published_at", "note",
]

METRIC_FIELDS = [
    "post_id", "recorded_at", "hours_since_publish",
    "impressions", "views", "cover_ctr", "likes", "collects",
    "comments", "votes", "followers_gained", "note",
]


def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def cfg():
    return load_yaml(PIPELINE_CFG)


def rules():
    return load_yaml(RULES_CFG)


def ensure_csv(path, fields):
    """CSV 不存在则创建表头"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
        return False
    return True


def read_csv(path):
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def append_csv(path, row, fields):
    ensure_csv(path, fields)
    with open(path, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writerow({k: row.get(k, "") for k in fields})


def next_id(rows, prefix):
    """生成递增 ID：T001 / P001"""
    n = 0
    for r in rows:
        rid = str(r.get("id", ""))
        m = re.match(rf"{prefix}(\d+)", rid)
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}{n + 1:03d}"


def today():
    return datetime.now().strftime("%Y-%m-%d")


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def slug(text, maxlen=20):
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "-", str(text)).strip("-")
    return s[:maxlen] or "untitled"


# ── LLM 调用 ─────────────────────────────────────────

def llm_available():
    c = cfg().get("llm", {})
    if not c.get("enabled"):
        return False
    return bool(os.environ.get(c.get("api_key_env", "XHS_LLM_KEY")))


def call_llm(system_prompt, user_prompt):
    """调用 OpenAI 兼容接口。失败返回 None。"""
    c = cfg().get("llm", {})
    key = os.environ.get(c.get("api_key_env", "XHS_LLM_KEY"))
    if not key:
        return None
    try:
        import urllib.request
        payload = {
            "model": c.get("model", "gpt-4o-mini"),
            "temperature": c.get("temperature", 0.8),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            c.get("base_url", "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]
    except Exception as e:  # noqa: BLE001
        print(f"  [LLM 调用失败] {e}", file=sys.stderr)
        return None


def extract_json(text):
    """从 LLM 输出中提取 JSON（容忍 ```json 包裹）"""
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    start = t.find("{")
    end = t.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError:
        return None


def read_prompt(name):
    p = CONFIG_DIR / "prompts" / f"{name}.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""

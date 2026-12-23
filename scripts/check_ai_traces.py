#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 痕迹检查器 — Word/WPS/Office 文档与图片只读扫描主入口（纯标准库）。
六类: 1文本水印 2图片水印 3代码痕迹 4脚本生成元数据 5AI署名 6编辑历史时间
退出码: 0=无实质发现 1=有发现 2=出错
"""
import argparse
import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from doc_extra_check import check_git, check_pdf, check_rtf, check_textfile
from image_ai_check import IMAGE_EXT, is_image_magic, scan_image_data
from ooxml_ole_check import check_ole, check_ooxml
from text_ai_check import kw_scan_bytes, scan_text_content

CATS = {1: "文本水印", 2: "图片水印", 3: "代码痕迹", 4: "脚本生成元数据", 5: "AI 署名", 6: "编辑历史时间"}
SEV_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
SEV_CN = {"high": "高", "medium": "中", "low": "低", "info": "信息"}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
DOC_EXT = {
    ".docx", ".doc", ".wps", ".docm", ".dotx", ".dot", ".xlsx", ".xls", ".xlsm",
    ".et", ".ett", ".pptx", ".ppt", ".pptm", ".dps", ".dpt", ".rtf", ".pdf",
    ".txt", ".md", ".markdown", ".csv",
} | IMAGE_EXT
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}
MAX_IMAGE_BYTES = 100 * 1024 * 1024


class Report:
    def __init__(self, path):
        self.path = path
        self.fmt = ""
        self.findings = []
        self.images = []

    def add(self, cat, sev, title, detail="", loc=""):
        self.findings.append({"cat": cat, "sev": sev, "title": title, "detail": detail, "loc": loc})

    def meta(self, title, detail):
        self.add(4, "info", title, detail)


def check_imagefile(path, rep, opts):
    with open(path, "rb") as f:
        data = f.read(MAX_IMAGE_BYTES)
    img_fmt = is_image_magic(data[:512]) or "image"
    rep.fmt = f"图片 ({img_fmt.upper()})"
    scan_image_data(os.path.basename(path), data, rep, kw_scan_fn=kw_scan_bytes, text_scan_fn=scan_text_content)


def detect_fmt(path):
    with open(path, "rb") as f:
        head = f.read(512)
    if head[:4] == b"PK\x03\x04":
        return "ooxml"
    if head[:8] == OLE_MAGIC:
        return "ole"
    if head[:5] == b"{\\rtf":
        return "rtf"
    if head[:5] == b"%PDF-":
        return "pdf"
    if is_image_magic(head):
        return "image"
    return "text"


def check_file(path, opts):
    rep = Report(path)
    try:
        fmt = detect_fmt(path)
        if fmt == "ooxml":
            try:
                check_ooxml(path, rep, opts)
            except zipfile.BadZipFile:
                rep.add(4, "info", "ZIP 损坏或非 OOXML", "降级为字符串扫描")
                check_textfile(path, rep, opts)
        elif fmt == "ole":
            check_ole(path, rep, opts)
        elif fmt == "rtf":
            check_rtf(path, rep, opts)
        elif fmt == "pdf":
            check_pdf(path, rep, opts)
        elif fmt == "image":
            check_imagefile(path, rep, opts)
        else:
            check_textfile(path, rep, opts)
    except Exception as ex:
        rep.add(4, "info", "检查出错", f"{type(ex).__name__}: {ex}")
    return rep


def collect(paths):
    files = []
    for p in paths:
        p = os.path.expanduser(p)
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for n in sorted(names):
                    if os.path.splitext(n)[1].lower() in DOC_EXT:
                        files.append(os.path.join(root, n))
        elif os.path.isfile(p):
            files.append(p)
        else:
            print(f"[警告] 路径不存在: {p}", file=sys.stderr)
    return files


def render_md(reps, gitreps):
    lines = ["# AI 痕迹检查报告", f"检查时间: {datetime.now().isoformat(timespec='seconds')}", ""]
    grand = 0
    for rep in reps + gitreps:
        fs = sorted(rep.findings, key=lambda f: (SEV_ORDER[f["sev"]], f["cat"]))
        real = [f for f in fs if f["sev"] != "info"]
        grand += len(real)
        lines.append(f"## 文件: {rep.path}")
        lines.append(f"格式: {rep.fmt or 'git 仓库'} | 发现: {len(real)} 条实质问题, {len(fs) - len(real)} 条信息")
        if not fs:
            lines.append("\n未发现任何痕迹。\n")
            continue
        lines.append("")
        lines.append("| 级别 | 类别 | 发现 | 详情 | 位置 |")
        lines.append("|---|---|---|---|---|")
        for f in fs:
            det = str(f["detail"]).replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {SEV_CN[f['sev']]} | {f['cat']}.{CATS[f['cat']]} | {f['title']} | {det} | {f['loc']} |")
        if rep.images:
            lines.append(f"\n已提取 {len(rep.images)} 张图片到: {os.path.dirname(rep.images[0])} （请目视复核可见水印）")
        lines.append("")
    lines.append(
        f"---\n**合计实质发现: {grand} 条**（高={sum(1 for r in reps + gitreps for f in r.findings if f['sev'] == 'high')}, "
        f"中={sum(1 for r in reps + gitreps for f in r.findings if f['sev'] == 'medium')}, "
        f"低={sum(1 for r in reps + gitreps for f in r.findings if f['sev'] == 'low')}）"
    )
    lines.append("注意: 关键词命中需结合语境人工判断；'AI生成'标识可能是法定要求，勿建议去除。")
    return "\n".join(lines)


def _configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main():
    _configure_stdio()
    ap = argparse.ArgumentParser(description="Word/WPS/Office 文档与图片 AI 痕迹检查（只读）")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--images-out", default=None, help="提取内嵌图片到此目录")
    ap.add_argument("--max-images", type=int, default=50)
    ap.add_argument("--git", action="store_true", help="同时扫描目标所在 git 仓库的提交历史")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default=None, help="报告写入文件")
    opts = ap.parse_args()

    files = collect(opts.paths)
    if not files:
        print("未找到可检查的文件", file=sys.stderr)
        sys.exit(2)

    reps = []
    for f in files:
        print(f"[扫描] {f}", file=sys.stderr)
        reps.append(check_file(f, opts))

    gitreps = []
    if opts.git:
        roots = set()
        for target in opts.paths:
            tp = os.path.abspath(os.path.expanduser(target))
            d = os.path.dirname(tp) if os.path.isfile(tp) else tp
            if not os.path.isdir(d):
                continue
            p = subprocess.run(
                ["git", "-C", d, "rev-parse", "--show-toplevel"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if p.returncode == 0 and p.stdout.strip():
                roots.add(p.stdout.strip())
        for r in sorted(roots):
            gr = Report(r)
            gr.fmt = "git 仓库"
            check_git(r, gr)
            gitreps.append(gr)

    if opts.json:
        out = json.dumps(
            [{"file": r.path, "format": r.fmt, "findings": r.findings, "images": r.images} for r in reps + gitreps],
            ensure_ascii=False, indent=1,
        )
    else:
        out = render_md(reps, gitreps)

    if opts.out:
        with open(os.path.expanduser(opts.out), "w", encoding="utf-8") as fh:
            fh.write(out)
        print(f"[报告已写入] {opts.out}", file=sys.stderr)
    else:
        print(out)

    has = any(f["sev"] in ("high", "medium", "low") for r in reps + gitreps for f in r.findings)
    sys.exit(1 if has else 0)


if __name__ == "__main__":
    main()

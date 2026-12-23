#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RTF / PDF / 纯文本 / Git 历史只读检查模块（纯标准库）。"""
import os
import re
import subprocess
import zlib
from datetime import datetime, timedelta, timezone

from image_ai_check import analyze_xmp, is_image_magic, scan_image_data
from text_ai_check import (
    SCRIPT_APPS, kw_scan_bytes, parse_iso, scan_text_content, scan_url, snippet,
)

MAX_READ_BYTES = 100 * 1024 * 1024

GIT_AI_RES = [
    (r"(?i)co-authored-by:\s*(claude|chatgpt|copilot|cursor|aider|devin|codegen|codeium|tabnine|gpt|github copilot)", "AI 共同署名"),
    (r"(?i)noreply@anthropic\.com", "Anthropic 邮箱"),
    (r"(?i)generated with\s*\[?claude", "Claude Code 标记"),
    (r"\U0001f916", "🤖 标记"),
    (r"(?i)co-authored-by:.*\b(bot|ai)\b", "疑似 AI 署名"),
]


def _decode_pdf_str(raw_bytes):
    """解码 PDF 明文字符串或 <FEFF...> UTF-16BE 十六进制字符串。"""
    s = raw_bytes.strip()
    if s.startswith(b"<") and s.endswith(b">"):
        hex_str = re.sub(rb"\s+", b"", s[1:-1])
        try:
            b = bytes.fromhex(hex_str.decode("ascii"))
            if b.startswith(b"\xfe\xff"):
                return b[2:].decode("utf-16be", "replace")
            return b.decode("utf-8", "replace")
        except Exception:
            return ""
    if s.startswith(b"(") and s.endswith(b")"):
        inner = s[1:-1]
        if inner.startswith(b"\xfe\xff"):
            return inner[2:].decode("utf-16be", "replace")
        return inner.decode("utf-8", "replace")
    return s.decode("utf-8", "replace")


def _parse_pdf_date(s):
    """解析 PDF 日期格式 D:YYYYMMDDHHmmSS[+-HH'mm'|Z]。"""
    m = re.match(r"D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(Z|[+-]\d{2}'?\d{2}'?)?", s or "")
    if not m:
        return None
    yr = int(m.group(1))
    mo = int(m.group(2) or 1)
    dy = int(m.group(3) or 1)
    hr = int(m.group(4) or 0)
    mi = int(m.group(5) or 0)
    sc = int(m.group(6) or 0)
    tz_s = m.group(7) or "Z"
    tz = timezone.utc
    if tz_s and tz_s != "Z":
        sign = 1 if tz_s[0] == "+" else -1
        nums = re.findall(r"\d{2}", tz_s)
        if len(nums) >= 2:
            tz = timezone(timedelta(hours=sign * int(nums[0]), minutes=sign * int(nums[1])))
    try:
        return datetime(yr, mo, dy, hr, mi, sc, tzinfo=tz).astimezone(timezone.utc)
    except Exception:
        return None


def check_rtf(path, rep, opts):
    rep.fmt = "RTF"
    with open(path, "rb") as f:
        raw = f.read(MAX_READ_BYTES).decode("latin1")
    info = {}
    for key in ("author", "operator", "title", "subject", "keywords", "doccomm", "hlinkbase"):
        m = re.search(r"\\" + key + r"\s+([^{}\\]+)", raw)
        if m:
            info[key] = m.group(1).strip()
    for key in ("version", "edmins", "nofpages", "nofwords"):
        m = re.search(r"\\" + key + r"(\d+)", raw)
        if m:
            info[key] = m.group(1)
    for k, v in info.items():
        rep.meta(f"RTF:{k}", snippet(v, 100))
        scan_text_content(v, rep, f"RTF info:{k}")
    if info.get("edmins") == "0":
        rep.add(6, "medium", "RTF 编辑时长 \\edmins=0", "脚本生成常见")
    for tm in ("creatim", "revtim", "printim"):
        m = re.search(r"\\" + tm + r"((?:\\(?:yr|mo|dy|hr|min|sec)\d+)+)", raw)
        if m:
            rep.add(6, "info", f"RTF \\{tm}", m.group(1))
    m_gen = re.search(r"\{\\\*\\generator\s+([^}]+)\}", raw)
    if m_gen:
        rep.add(4, "medium", "RTF generator 标记", m_gen.group(1))
    text = re.sub(r"\\u(-?\d+)\s?\??", lambda m: chr(int(m.group(1)) % 65536), raw)
    text = re.sub(r"\\'[0-9a-fA-F]{2}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d*\s?", " ", text)
    text = text.replace("{", " ").replace("}", " ")
    scan_text_content(text, rep, "RTF 正文")


def check_pdf(path, rep, opts):
    rep.fmt = "PDF"
    with open(path, "rb") as f:
        data = f.read(MAX_READ_BYTES)
    # 1. Info 字典（支持括号串与 <FEFF...> UTF-16BE）
    for key in (b"Producer", b"Creator", b"Author", b"Subject", b"Keywords"):
        for m in re.finditer(rb"/" + key + rb"\s*(\([^)]{0,300}\)|<[0-9A-Fa-f\s]{2,600}>)", data):
            v = _decode_pdf_str(m.group(1)).strip()
            if not v:
                continue
            kname = key.decode()
            rep.meta(f"PDF:{kname}", snippet(v, 120))
            if kname in ("Producer", "Creator") and any(a in v.lower() for a in SCRIPT_APPS):
                rep.add(4, "high", f"PDF {kname} 为脚本/转换工具", v)
            scan_text_content(v, rep, f"PDF:{kname}")

    # 2. 创建与修改时间对比
    dates = {}
    for key in (b"CreationDate", b"ModDate"):
        m = re.search(rb"/" + key + rb"\s*\((D:[^)]{0,40})\)", data)
        if m:
            raw_d = m.group(1).decode("latin1")
            rep.add(6, "info", f"PDF:{key.decode()}", raw_d)
            dates[key.decode()] = _parse_pdf_date(raw_d)
    c_dt, m_dt = dates.get("CreationDate"), dates.get("ModDate")
    if c_dt and m_dt:
        if c_dt == m_dt:
            rep.add(6, "medium", "PDF 创建时间 == 修改时间", "一次性导出/脚本生成或未二次编辑", "PDF Info")
        if m_dt < c_dt:
            rep.add(6, "medium", "PDF 修改时间早于创建时间", "时钟异常或元数据被改写", "PDF Info")
        now = datetime.now(timezone.utc)
        if c_dt > now or m_dt > now:
            rep.add(6, "medium", "PDF 时间戳晚于当前时间", "未来时间，疑似伪造", "PDF Info")

    # 3. XMP 元数据
    xmp = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", data, re.S)
    if xmp:
        x = xmp.group(0).decode("utf-8", "replace")
        analyze_xmp(x, rep, "PDF XMP")
        scan_text_content(x, rep, "PDF XMP")

    # 4. 超链接 /URI 与 批注 /Annot
    for m in re.finditer(rb"/URI\s*\(([^)]{4,400})\)", data):
        scan_url(m.group(1).decode("utf-8", "replace"), rep, "PDF /URI")
    annots = re.findall(rb"/Subtype\s*/(Text|Highlight|FreeText|StrikeOut|Underline)\b", data)
    if annots:
        rep.add(6, "low", f"PDF 含批注/高亮 ×{len(annots)}", "交付前建议确认是否清理批注", "PDF /Annot")

    # 5. 流扫描（正文 + 内嵌 JPEG/PNG 图片）
    kw_scan_bytes(data[:50_000_000], rep, "PDF 原始字节")
    n_text, n_img = 0, 0
    outdir = None
    if opts.images_out:
        outdir = os.path.join(opts.images_out, re.sub(r"[^\w.-]", "_", os.path.basename(path)) + "_images")
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", data, re.S):
        blob = m.group(1)
        # 直接嵌入的 JPEG / PNG 图片流（如 /DCTDecode）
        img_fmt = is_image_magic(blob[:16])
        if img_fmt in ("jpeg", "png", "webp"):
            if n_img < opts.max_images:
                n_img += 1
                img_name = f"pdf_img_{n_img}.{img_fmt}"
                scan_image_data(img_name, blob, rep, kw_scan_fn=kw_scan_bytes, text_scan_fn=scan_text_content)
                if outdir:
                    os.makedirs(outdir, exist_ok=True)
                    fn = os.path.join(outdir, img_name)
                    with open(fn, "wb") as fh:
                        fh.write(blob)
                    rep.images.append(fn)
            continue
        if n_text >= 200:
            continue
        try:
            dec = zlib.decompress(blob)
        except Exception:
            continue
        n_text += 1
        ascii_parts = [p.decode("latin1", "replace") for p in re.findall(rb"\(([^)]{2,})\)", dec)]
        utf16_parts = [_decode_pdf_str(b"<" + h + b">") for h in re.findall(rb"<(FEFF[0-9A-Fa-f]{4,})>", dec, re.I)]
        joined = " ".join(ascii_parts + utf16_parts)
        if joined.strip():
            scan_text_content(joined, rep, f"PDF 流#{n_text}")
        kw_scan_bytes(dec, rep, f"PDF 流#{n_text}")
    if n_img:
        rep.meta("PDF 提取内嵌图片数", str(n_img))
    rep.add(4, "info", "PDF 检查为尽力而为", "自定义 CID 字体编码可能导致部分正文关键词漏检")


def check_textfile(path, rep, opts):
    ext = os.path.splitext(path)[1].lower()
    is_md = ext in (".md", ".markdown")
    rep.fmt = "Markdown 文本" if is_md else "纯文本"
    with open(path, "rb") as f:
        data = f.read(MAX_READ_BYTES)
    text = data.decode("utf-8", "replace")
    for enc in ("utf-8", "gb18030", "utf-16"):
        try:
            text = data.decode(enc)
            break
        except Exception:
            continue
    scan_text_content(text, rep, os.path.basename(path), allow_markdown=is_md)


def check_git(repo, rep):
    try:
        subprocess.run(
            ["git", "-C", repo, "rev-parse", "--git-dir"],
            capture_output=True, check=True, encoding="utf-8", errors="replace",
        )
    except Exception:
        return
    fmt = "%H%x1f%an%x1f%ae%x1f%aI%x1f%cn%x1f%ce%x1f%cI%x1f%B%x1e"
    p = subprocess.run(
        ["git", "-C", repo, "log", "--all", "--format=" + fmt],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if p.returncode != 0:
        return
    total, flagged, diverged = 0, [], 0
    for rec in p.stdout.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        f = rec.split("\x1f")
        if len(f) < 8:
            continue
        total += 1
        h, an, ae, aI, cn, ce, cI, msg = f[:8]
        hits = []
        for pat, name in GIT_AI_RES:
            if re.search(pat, msg) or re.search(pat, an) or re.search(pat, cn) or re.search(pat, ae) or re.search(pat, ce):
                hits.append(name)
        if ae.endswith("noreply@anthropic.com") or "copilot" in ae.lower() or "cursoragent" in ae.lower():
            hits.append("AI 作者邮箱")
        if hits:
            flagged.append((h[:10], aI[:10], snippet(msg.splitlines()[0] if msg else "", 60), sorted(set(hits))))
        try:
            a_dt, c_dt = parse_iso(aI), parse_iso(cI)
            if a_dt and c_dt and abs((a_dt - c_dt).total_seconds()) > 60:
                diverged += 1
        except Exception:
            pass
    rep.meta("git 提交总数(--all)", str(total))
    if flagged:
        rep.add(
            5, "high", f"git 历史含 AI 署名提交 ×{len(flagged)}/{total}",
            "; ".join(f"{h} {d} {s} [{','.join(t)}]" for h, d, s, t in flagged[:10]) + ("…" if len(flagged) > 10 else ""),
            f"git repo {repo}",
        )
    if total and diverged / total > 0.3:
        rep.add(
            6, "low", f"作者时间≠提交者时间的提交占 {diverged}/{total}",
            "疑似 rebase/历史重写（如 filter-branch 改署名会留下此特征）", f"git repo {repo}",
        )

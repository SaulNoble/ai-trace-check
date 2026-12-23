#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 生图痕迹专项检查模块（纯标准库，只读）。
支持 OpenAI (ChatGPT/GPT-4o/gpt-image-1/DALL·E)、Google (Gemini/Imagen)、
Adobe Firefly、Midjourney、Microsoft Designer、Meta AI、FLUX、xAI Grok、
Stable Diffusion / ComfyUI / NovelAI，以及国产 AIGC（GB/T 45225 隐式标识）。
"""
import json
import re
import struct
import zlib

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".avif", ".heic", ".heif", ".svg"}

AI_IMAGE_DIMS = {
    (1024, 1024), (512, 512), (768, 768), (2048, 2048),
    (1024, 1536), (1536, 1024),  # OpenAI gpt-image-1 / GPT-4o
    (1024, 1792), (1792, 1024),  # OpenAI DALL-E 3
    (1344, 768), (768, 1344), (1152, 896), (896, 1152),
    (1216, 832), (832, 1216), (1408, 768), (768, 1408),
}

# (展示名称, 匹配正则) — 按优先级排列，用于识别具体生图平台/模型
AI_IMAGE_PROVIDERS = [
    ("OpenAI (ChatGPT / GPT Image / DALL·E)",
     re.compile(r"(?i)\b(openai|chatgpt|gpt-4o|gpt-image(?:-\d+)?|dall[·\- ]?e(?:\s*[23])?|sora)\b")),
    ("Google AI (Gemini / Imagen)",
     re.compile(r"(?i)(made with google ai|\bimagen(?:\s*[234])?\b|\bgemini\b|\bsynthid\b|google\s+c2pa)")),
    ("Adobe Firefly",
     re.compile(r"(?i)\badobe\s+firefly\b")),
    ("Midjourney",
     re.compile(r"(?i)\bmidjourney\b")),
    ("Microsoft Designer / Bing",
     re.compile(r"(?i)(microsoft\s+designer|bing\s+image\s+creator|microsoft\s+bing)")),
    ("Meta AI",
     re.compile(r"(?i)(\bmeta\s+ai\b|imagine\s+with\s+meta)")),
    ("Black Forest Labs (FLUX)",
     re.compile(r"(?i)(black\s+forest\s+labs|\bbfl\.ai\b|\bflux[\.\-](?:1|pro|dev|schnell|kontext)\b)")),
    ("xAI (Grok / Aurora)",
     re.compile(r"(?i)(\bxai\b|\bgrok\b|\bxai\s+aurora\b)")),
    ("Stable Diffusion / ComfyUI / WebUI",
     re.compile(r"(?i)(stable\s*diffusion|\bcomfyui\b|\bautomatic1111\b|\bnovelai\b|\binvokeai\b|\bfooocus\b|\bswarmui\b|\bsdxl\b|\bcivitai\b)")),
    ("Ideogram / Recraft / Leonardo",
     re.compile(r"(?i)\b(ideogram|recraft|leonardo\.ai|runway|pika|deepai|nightcafe|craiyon|getimg)\b")),
    ("国产 AI 生图 (即梦/豆包/可灵/万相/元宝/一格/智谱)",
     re.compile(r"(?i)(即梦|dreamina|jimeng|seedream|豆包|doubao|可灵|\bkling\b|kolors|通义万相|wanxiang|qwen-image|文心一格|ernie-vilg|混元|hunyuan|腾讯元宝|智谱|cogview|海螺\s*ai|hailuo\s*ai|liblib)")),
]

AI_SOURCE_TYPES = {
    "trainedalgorithmicmedia": "完全由训练算法/AI 模型生成 (trainedAlgorithmicMedia)",
    "compositewithtrainedalgorithmicmedia": "包含 AI 算法生成合成内容 (compositeWithTrainedAlgorithmicMedia)",
    "algorithmicmedia": "算法生成内容 (algorithmicMedia)",
    "compositewithalgorithmicmedia": "包含算法生成内容 (compositeWithAlgorithmicMedia)",
}


def _snip(s, n=140):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s[:n] + ("…" if len(s) > n else "")


def detect_providers(text):
    """从文本/元数据中识别具体 AI 生图平台名称列表。"""
    if not text:
        return []
    found = []
    for label, pat in AI_IMAGE_PROVIDERS:
        if pat.search(text):
            found.append(label)
    return found


def is_image_magic(head):
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:2] == b"\xff\xd8":
        return "jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] in (b"II\x2a\x00", b"MM\x00\x2a"):
        return "tiff"
    if len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in (
        b"avif", b"avis", b"heic", b"heix", b"hevc", b"mif1", b"msf1"
    ):
        return "bmff"
    stripped = head.lstrip()
    if stripped.startswith(b"<svg") or (stripped.startswith(b"<?xml") and b"<svg" in head[:512].lower()):
        return "svg"
    return None


# ---------- 二进制容器解析 ----------
def png_chunks(data):
    pos = 8
    while pos + 8 <= len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        yield typ, data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IEND" or ln > len(data):
            break


def parse_png_itxt(chunk):
    """正确解析 PNG iTXt（支持未压缩与 zlib 压缩的 UTF-8 文本，如 XMP/AIGC）。"""
    k, rest = chunk.split(b"\x00", 1)
    if len(rest) < 2:
        return k.decode("latin1"), ""
    comp_flag, _comp_method = rest[0], rest[1]
    body = rest[2:]
    parts = body.split(b"\x00", 2)
    text_bytes = parts[2] if len(parts) == 3 else parts[-1]
    if comp_flag == 1:
        text_bytes = zlib.decompress(text_bytes)
    return k.decode("latin1"), text_bytes.decode("utf-8", "replace")


def jpeg_segments(data):
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xDA:
            break
        ln = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        if ln < 2:
            break
        yield marker, data[pos + 4:pos + 2 + ln]
        pos += 2 + ln


def webp_chunks(data):
    """解析 RIFF WEBP 容器的各个 chunk 及图像尺寸。"""
    pos = 12
    dims = None
    chunks = []
    while pos + 8 <= len(data):
        fourcc = data[pos:pos + 4]
        sz = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        payload = data[pos + 8:pos + 8 + sz]
        chunks.append((fourcc, payload))
        if fourcc == b"VP8X" and len(payload) >= 10:
            w = 1 + int.from_bytes(payload[4:7], "little")
            h = 1 + int.from_bytes(payload[7:10], "little")
            dims = (w, h)
        elif fourcc == b"VP8 " and dims is None and len(payload) >= 10 and payload[3:6] == b"\x9d\x01\x2a":
            w = struct.unpack("<H", payload[6:8])[0] & 0x3FFF
            h = struct.unpack("<H", payload[8:10])[0] & 0x3FFF
            dims = (w, h)
        elif fourcc == b"VP8L" and dims is None and len(payload) >= 5 and payload[0] == 0x2F:
            bits = struct.unpack("<I", payload[1:5])[0]
            dims = ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
        pos += 8 + sz + (sz & 1)
    return dims, chunks


def _decode_user_comment(raw):
    if raw.startswith(b"ASCII\x00\x00\x00"):
        return raw[8:].decode("utf-8", "replace").strip("\x00")
    if raw.startswith(b"UNICODE\x00"):
        body = raw[8:]
        # 判断 UTF-16BE / UTF-16LE
        be_zeros = sum(1 for i in range(0, min(len(body), 32), 2) if body[i] == 0)
        le_zeros = sum(1 for i in range(1, min(len(body), 32), 2) if body[i] == 0)
        enc = "utf-16be" if be_zeros >= le_zeros else "utf-16le"
        return body.decode(enc, "replace").strip("\x00")
    return raw.decode("utf-8", "replace").strip("\x00")


def exif_parse(data):
    """解析 EXIF IFD0 常用字段及 ExifIFD 中的 UserComment (0x9286)。"""
    out = {}
    try:
        if data[:2] == b"II":
            endian = "<"
        elif data[:2] == b"MM":
            endian = ">"
        else:
            return out
        ifd0 = struct.unpack(endian + "I", data[4:8])[0]
        ifd0_names = {
            0x010E: "ImageDescription", 0x010F: "Make", 0x0110: "Model",
            0x0131: "Software", 0x013B: "Artist", 0x8298: "Copyright",
            0x9C9C: "XPComment", 0x9C9D: "XPAuthor",
        }
        exif_ifd_off = None
        n = struct.unpack(endian + "H", data[ifd0:ifd0 + 2])[0]
        for i in range(min(n, 64)):
            e = ifd0 + 2 + i * 12
            if e + 12 > len(data):
                break
            tag, typ, cnt = struct.unpack(endian + "HHI", data[e:e + 8])
            if tag == 0x8769:
                exif_ifd_off = struct.unpack(endian + "I", data[e + 8:e + 12])[0]
            elif tag == 0x8825:
                out["_HasGPS"] = "true"
            elif tag in ifd0_names:
                vo = struct.unpack(endian + "I", data[e + 8:e + 12])[0] if cnt > 4 else e + 8
                raw = data[vo:vo + cnt]
                if typ == 2:
                    out[ifd0_names[tag]] = raw.split(b"\x00")[0].decode("utf-8", "replace")
                elif typ == 1 and tag in (0x9C9C, 0x9C9D):
                    out[ifd0_names[tag]] = raw.decode("utf-16le", "replace").rstrip("\x00")
        if exif_ifd_off and exif_ifd_off + 2 <= len(data):
            en = struct.unpack(endian + "H", data[exif_ifd_off:exif_ifd_off + 2])[0]
            for i in range(min(en, 64)):
                e = exif_ifd_off + 2 + i * 12
                if e + 12 > len(data):
                    break
                tag, typ, cnt = struct.unpack(endian + "HHI", data[e:e + 8])
                if tag == 0x9286 and cnt > 0:
                    vo = struct.unpack(endian + "I", data[e + 8:e + 12])[0] if cnt > 4 else e + 8
                    val = _decode_user_comment(data[vo:vo + cnt])
                    if val:
                        out["UserComment"] = val
    except Exception:
        pass
    return out


# ---------- 结构化 AI 生图取证 ----------
def analyze_c2pa(raw_bytes, rep, loc, container_label):
    """深度解析 C2PA / JUMBF 来源清单（覆盖 OpenAI/ChatGPT/DALL·E、Google、Firefly、Bing 等）。"""
    text = raw_bytes.decode("utf-8", "replace")
    ascii_tokens = re.findall(r"[A-Za-z0-9_.:/\-\u00b7 ]{4,120}", text)
    joined = " ".join(ascii_tokens)
    providers = detect_providers(joined)

    # 提取 claim_generator / softwareAgent / issuer 等关键字段
    details = []
    if providers:
        details.append("识别平台: " + ", ".join(providers))
    is_truepic = bool(re.search(r"(?i)truepic", joined))
    if is_truepic:
        details.append("签发机构含 Truepic（OpenAI 等平台常用 C2PA 签名服务）")

    # 匹配 IPTC digitalSourceType
    low = joined.lower()
    src_hits = [desc for key, desc in AI_SOURCE_TYPES.items() if key in low]
    if src_hits:
        details.append("来源声明: " + "; ".join(dict.fromkeys(src_hits)))
    is_camera_capture = ("digitalcapture" in low) and not src_hits

    # 提取 c2pa.actions / claim_generator 片段
    m_gen = re.search(r"claim_generator[^\x00-\x1f]{0,12}([A-Za-z0-9_./\-\u00b7 ]{3,80})", text)
    if m_gen:
        details.append("claim_generator: " + _snip(m_gen.group(1), 80))
    m_agent = re.search(r"softwareAgent[^\x00-\x1f]{0,12}([A-Za-z0-9_./\-\u00b7 ]{3,80})", text)
    if m_agent:
        details.append("softwareAgent: " + _snip(m_agent.group(1), 80))
    if "c2pa.created" in low:
        details.append("动作: c2pa.created")

    is_ai_confirmed = bool(providers or src_hits or is_truepic)
    sev = "high" if is_ai_confirmed else "info"
    title = f"{container_label} 含 C2PA 内容凭证"
    if providers:
        title += f" — {providers[0]}"
    elif is_camera_capture:
        title += "（相机实拍/非 AI 声明）"
    rep.add(
        2, sev, title,
        " | ".join(details) if details else "内容凭证 manifest（未检出 AI 生成声明，可能为相机或修图软件签名）",
        loc,
    )
    return is_ai_confirmed


def analyze_xmp(xmp_text, rep, loc):
    """解析 XMP 中的 IPTC digitalSourceType、CreatorTool、Credit、AIGC 等 AI 生图字段。"""
    if not xmp_text:
        return []
    extra_meta = []
    low = xmp_text.lower()
    src_hits = [desc for key, desc in AI_SOURCE_TYPES.items() if key in low]
    providers = detect_providers(xmp_text)
    if src_hits:
        detail = "; ".join(dict.fromkeys(src_hits))
        if providers:
            detail += " | 平台: " + ", ".join(providers)
        rep.add(2, "high", "XMP 标注 AI 算法生成来源 (digitalSourceType)", detail, loc)
    elif "digitalsourcetype" in low:
        idx = low.find("digitalsourcetype")
        rep.add(2, "medium", "XMP 含 digitalSourceType 字段", _snip(xmp_text[max(0, idx - 30):idx + 160]), loc)

    patterns = [
        ("XMP:CreatorTool", r"(?:<xmp:CreatorTool[^>]*>([^<]+)</xmp:CreatorTool>|xmp:CreatorTool=\"([^\"]+)\")"),
        ("XMP:Software", r"(?:<tiff:Software[^>]*>([^<]+)</tiff:Software>|tiff:Software=\"([^\"]+)\")"),
        ("XMP:Credit", r"(?:<photoshop:Credit[^>]*>([^<]+)</photoshop:Credit>|photoshop:Credit=\"([^\"]+)\")"),
        ("XMP:Description", r"<dc:description>.*?<rdf:li[^>]*>([^<]+)</rdf:li>.*?</dc:description>"),
        ("XMP:Creator", r"<dc:creator>.*?<rdf:li[^>]*>([^<]+)</rdf:li>.*?</dc:creator>"),
    ]
    for label, pat in patterns:
        m = re.search(pat, xmp_text, re.S)
        if m:
            val = next((g for g in m.groups() if g), "").strip()
            if val:
                extra_meta.append((label, val))
    analyze_aigc_json(xmp_text, rep, loc, source="XMP")
    return extra_meta


def analyze_aigc_json(text, rep, loc, source="元数据"):
    """检测国标 GB/T 45225 /《人工智能生成合成内容标识办法》隐式 AIGC JSON 标识。"""
    if not text or not any(k in text for k in ("ContentProducer", "ProduceID", "ContentPropagator", '"aigc_info"')):
        return False
    m = re.search(r"\{[^{}]*(?:ContentProducer|ProduceID|aigc_info)[^{}]*\}", text, re.S)
    frag = m.group(0) if m else text
    info = _snip(frag, 180)
    try:
        obj = json.loads(frag)
        keys = [f"{k}={obj[k]}" for k in ("Label", "ContentProducer", "ProduceID", "ContentPropagator") if k in obj]
        if keys:
            info = ", ".join(keys)
    except Exception:
        pass
    rep.add(
        2, "high",
        f"检测到法定 AIGC 隐式标识 ({source})",
        f"{info}（依据《人工智能生成合成内容标识办法》属法定隐式标识，勿随意去除）",
        loc,
    )
    return True


def analyze_gen_metadata(k, v, rep, loc):
    """识别 SD/ComfyUI/Midjourney/NovelAI/InvokeAI/Fooocus/SwarmUI 及通用 AI 生图元数据。"""
    kl = k.lower()
    vl = (v or "").lower()
    if analyze_aigc_json(v, rep, loc, source=k):
        return True
    if kl == "aigc":
        rep.add(2, "high", f"图片含 AIGC 标识字段 ({k})", _snip(v, 180), loc)
        return True
    # Stable Diffusion A1111 / Forge
    if ("negative prompt:" in vl and "steps:" in vl) or ("cfg scale:" in vl and "sampler:" in vl):
        rep.add(2, "high", f"Stable Diffusion 生成参数 ({k})", _snip(v, 200), loc)
        return True
    # ComfyUI workflow / prompt JSON
    if kl in ("workflow", "prompt") and any(t in vl for t in ("class_type", "ksampler", "cliptextencode", "checkpointloader")):
        rep.add(2, "high", f"ComfyUI 工作流/提示词元数据 ({k})", _snip(v, 200), loc)
        return True
    # InvokeAI / Fooocus / SwarmUI
    if kl in ("invokeai_metadata", "sd-metadata", "fooocus_scheme", "sui_image_params"):
        rep.add(2, "high", f"AI 绘图工具专用元数据 ({k})", _snip(v, 200), loc)
        return True
    # Midjourney Description（常含 --ar / --v / Job ID）
    if kl in ("description", "xmp:description", "exif:imagedescription") and (
        "job id:" in vl or re.search(r"--(?:ar|v|stylize|chaos|iw|niji)\s+\S+", vl)
    ):
        rep.add(2, "high", f"Midjourney 提示词/参数元数据 ({k})", _snip(v, 200), loc)
        return True
    # NovelAI Comment JSON
    if kl == "comment" and all(t in vl for t in ('"steps"', '"scale"', '"uc"')):
        rep.add(2, "high", f"NovelAI 生成参数 ({k})", _snip(v, 200), loc)
        return True
    return False


def scan_svg_data(name, data, rep, text_scan_fn=None):
    """检查 SVG 矢量图中的注释、元数据、AI 工具标识与生成痕迹。"""
    loc = f"SVG 图片 {name}"
    text = data.decode("utf-8", "replace")
    comments = re.findall(r"<!--(.*?)-->", text, re.S)
    if comments:
        joined = " | ".join(_snip(c, 80) for c in comments[:5])
        rep.add(2, "info", f"SVG 含注释 ×{len(comments)}", joined, loc)
    providers = detect_providers(text)
    if providers:
        rep.add(2, "high", "SVG 源码命中 AI 平台标识", ", ".join(providers), loc)
    analyze_aigc_json(text, rep, loc, source="SVG")
    if text_scan_fn:
        text_scan_fn(text, rep, loc)


# ---------- 统一图片入口 ----------
def scan_image_data(name, data, rep, kw_scan_fn=None, text_scan_fn=None):
    """全面扫描单张图片（PNG/JPEG/WebP/TIFF/AVIF/HEIC/SVG）的 AI 生图痕迹。"""
    loc = f"图片 {name}"
    dims = None
    meta_hits = []
    c2pa_buf = []
    c2pa_label = None
    ext_xmp_buf = []
    fmt = is_image_magic(data[:512])
    if fmt == "svg":
        scan_svg_data(name, data, rep, text_scan_fn=text_scan_fn)
        return

    if fmt == "png":
        for typ, chunk in png_chunks(data):
            if typ == b"IHDR" and len(chunk) >= 8:
                dims = struct.unpack(">II", chunk[:8])
            elif typ in (b"tEXt", b"iTXt", b"zTXt"):
                try:
                    if typ == b"tEXt":
                        k, v = chunk.split(b"\x00", 1)
                        k, v = k.decode("latin1"), v.decode("utf-8", "replace")
                    elif typ == b"zTXt":
                        k, rest = chunk.split(b"\x00", 1)
                        k, v = k.decode("latin1"), zlib.decompress(rest[1:]).decode("utf-8", "replace")
                    else:
                        k, v = parse_png_itxt(chunk)
                    if k.lower() == "xml:com.adobe.xmp" or "<x:xmpmeta" in v:
                        meta_hits.extend(analyze_xmp(v, rep, loc))
                    else:
                        meta_hits.append((k, v))
                except Exception:
                    pass
            elif typ == b"caBX":
                c2pa_label = "PNG (caBX)"
                c2pa_buf.append(chunk)
            elif typ == b"eXIf":
                for k, v in exif_parse(chunk).items():
                    meta_hits.append((f"EXIF:{k}", v))

    elif fmt == "jpeg":
        for marker, seg in jpeg_segments(data):
            if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
                for k, v in exif_parse(seg[6:]).items():
                    meta_hits.append((f"EXIF:{k}", v))
            elif marker == 0xE1 and b"ns.adobe.com/xmp/extension/" in seg[:60]:
                ext_xmp_buf.append(seg[75:] if len(seg) > 75 else seg)
            elif marker == 0xE1 and b"ns.adobe.com/xap" in seg[:60]:
                meta_hits.extend(analyze_xmp(seg.decode("utf-8", "replace"), rep, loc))
            elif marker == 0xED and b"Photoshop 3.0" in seg[:20]:
                iptc_txt = " ".join(re.findall(r"[A-Za-z0-9_.:/\- ]{4,120}", seg.decode("utf-8", "replace")))
                if iptc_txt:
                    meta_hits.append(("JPEG:IPTC", iptc_txt))
            elif marker == 0xEB and (
                b"jumb" in seg[:60] or b"c2pa" in seg[:60] or b"JP\x01\x01" in seg[:8] or c2pa_buf
            ):
                c2pa_label = "JPEG (APP11)"
                c2pa_buf.append(seg)
            elif marker == 0xFE:
                meta_hits.append(("JPEG:Comment", seg.decode("utf-8", "replace")))
            elif marker in (0xC0, 0xC1, 0xC2) and len(seg) >= 5:
                dims = (struct.unpack(">H", seg[3:5])[0], struct.unpack(">H", seg[1:3])[0])

    elif fmt == "webp":
        dims, chunks = webp_chunks(data)
        for fourcc, payload in chunks:
            if fourcc == b"EXIF":
                raw_exif = payload[6:] if payload.startswith(b"Exif\x00\x00") else payload
                for k, v in exif_parse(raw_exif).items():
                    meta_hits.append((f"EXIF:{k}", v))
            elif fourcc == b"XMP ":
                meta_hits.extend(analyze_xmp(payload.decode("utf-8", "replace"), rep, loc))
            elif fourcc == b"C2PA":
                c2pa_label = "WebP (C2PA)"
                c2pa_buf.append(payload)

    elif fmt == "tiff":
        for k, v in exif_parse(data).items():
            meta_hits.append((f"TIFF:{k}", v))

    elif fmt == "bmff":
        m_xmp = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", data, re.S)
        if m_xmp:
            meta_hits.extend(analyze_xmp(m_xmp.group(0).decode("utf-8", "replace"), rep, loc))
        if b"c2pa" in data.lower() or b"jumb" in data:
            c2pa_label = "AVIF/HEIC (BMFF)"
            idx = data.find(b"jumb")
            c2pa_buf.append(data[max(0, idx - 8):] if idx >= 0 else data)

    if ext_xmp_buf:
        meta_hits.extend(analyze_xmp(b"".join(ext_xmp_buf).decode("utf-8", "replace"), rep, loc))

    # C2PA 统一深度解析（合并多段 APP11 / caBX）
    structured_ai_hit = False
    if c2pa_buf:
        structured_ai_hit = analyze_c2pa(b"".join(c2pa_buf), rep, loc, c2pa_label or "图片")
    elif b"urn:c2pa" in data or b"c2pa.actions" in data:
        structured_ai_hit = analyze_c2pa(data, rep, loc, "图片原始字节")

    # 逐项元数据判定
    for k, v in meta_hits:
        if k.endswith(":_HasGPS"):
            rep.add(2, "low", "EXIF 含 GPS 定位信息（隐私卫生）", "图片包含地理位置元数据，对外交付前建议核查", loc)
            continue
        if analyze_gen_metadata(k, v, rep, loc):
            structured_ai_hit = True
            continue
        kl = k.lower()
        providers = detect_providers(v)
        if providers:
            structured_ai_hit = True
            rep.add(2, "high", f"图片元数据命中 AI 生图平台 ({k})", f"{', '.join(providers)} | {_snip(v, 180)}", loc)
        elif any(t in kl for t in (
            "software", "creatortool", "artist", "comment", "description",
            "parameters", "workflow", "prompt", "creator", "credit", "source", "usercomment",
        )):
            ai_phrase = re.search(r"(?i)(made with ai|generated by ai|ai[- ]generated|trainedalgorithmicmedia)", v or "")
            if ai_phrase:
                structured_ai_hit = True
            rep.add(2, "high" if ai_phrase else "info", f"图片元数据 {k}", _snip(v, 200), loc)
        else:
            rep.add(2, "info", f"图片元数据 {k}", _snip(v, 120), loc)

    # 兜底字节关键词扫描（未命中结构化高危时捕获非标准嵌入字符串，避免重复告警）
    if kw_scan_fn and not structured_ai_hit:
        kw_scan_fn(data, rep, loc, cat=2)

    if dims:
        rep.add(2, "info", f"图片尺寸 {dims[0]}×{dims[1]}", loc=loc)
        if dims in AI_IMAGE_DIMS:
            rep.add(2, "low", "尺寸为常见 AI 生图输出规格", "OpenAI/SD/Flux 等常见输出尺寸（弱信号，需结合其他证据）", loc)

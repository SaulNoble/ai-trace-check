# ai-trace-check

Word / WPS / Office 文档 **AI 痕迹与文档卫生只读检查工具**（Agent Skill + Python 纯标准库脚本）。

仅做只读扫描并输出结构化报告，**绝不修改被检查的原文件**，无需安装任何第三方 Python 依赖。

## 支持格式

- **Word / WPS 文字**：`.docx` `.doc` `.wps` `.docm` `.dotx` `.dot` `.rtf`
- **Excel / WPS 表格**：`.xlsx` `.xls` `.xlsm` `.et` `.ett` `.csv`
- **PowerPoint / WPS 演示**：`.pptx` `.ppt` `.pptm` `.dps` `.dpt`
- **独立图片**：`.png` `.jpg` `.jpeg` `.webp` `.tif` `.tiff` `.avif` `.heic` `.heif` `.svg`
- **其他**：`.pdf` `.txt` `.md`
- **Git 仓库**：配合 `--git` 扫描提交历史中的 AI 署名与时间异常

## 六大类检查能力

| 类别 | 检查内容 |
|---|---|
| 1. 文本水印 | 零宽字符（ZWSP / ZWNJ / 孤立 ZWJ / WJ / BOM / 软连字符）、特殊空白符（`U+202F` NNBSP 等 LLM 常见输出指纹）、双向控制字符（Bidi）、Unicode 标签字符隐写（支持解码原文）、变体选择符补充区隐写（`U+E0100–E01EF`）、不可见数学运算符、隐藏文字（`w:vanish` / `w:webHidden`）、纯白/近白/与底纹同色文字、极小字号（≤2pt）、页眉页脚水印形状、拉丁与西里尔/希腊同形字符混用 |
| 2. 图片水印与 AI 生图 | 深度解析 OpenAI（ChatGPT / GPT-4o / `gpt-image-1` / DALL·E）、Google（Gemini / Imagen）、Adobe Firefly、Midjourney、Microsoft Designer、Meta AI、FLUX、xAI Grok、Stable Diffusion / ComfyUI / NovelAI 及国产 AI（即梦/豆包/可灵/通义万相/元宝/文心一格等）的生图痕迹：覆盖 C2PA / JUMBF 分级判定（区分 AI 生成与相机实拍）、JPEG `APP13` IPTC 与 `ExtendedXMP`、XMP `digitalSourceType`、EXIF `UserComment` 与 GPS 隐私卫生、PNG 压缩 `iTXt`、WebP、AVIF/HEIC、SVG 矢量图、Word/PPT 图片 `Alt Text` 替代文本、PDF 内嵌图片、国标 GB/T 45225 `AIGC` JSON 隐式标识 |
| 3. 代码痕迹 | 非 Markdown 文档正文残留 Markdown 语法（围栏代码块、`**加粗**`、`## 标题` 等，`.md` 文件不误报）、AI 代码注释口癖、VBA 宏项目及嵌入对象 |
| 4. 脚本生成元数据与文档卫生 | `app.xml` 生成器标识、`core.xml` 作者信息、ZIP 时间戳异常、缺失 `rsid`、PPT 隐藏幻灯片、Excel 隐藏工作表与外部连接、加密 OOXML 识别、本机路径泄露与草稿占位符、WPS `KSO*` 属性 |
| 5. AI 署名与链接追踪 | 正文、元数据、超链接（OOXML `.rels` 与 PDF `/URI`）及 Git 历史中的 `Co-Authored-By: Claude`、`utm_source=chatgpt.com` / `oaiusercontent.com`、`noreply@anthropic.com`、`🤖 Generated with`、ChatGPT / Copilot 等署名（英文工具名采用词边界匹配防误报） |
| 6. 编辑历史时间 | 创建与修改时间一致、修改早于创建、未来时间（OOXML 与 PDF 均支持）、`TotalTime=0` 但字数异常、修订记录、Word/PPT/Excel/PDF 批注与作者、RTF `\edmins`、OLE SummaryInformation / DocumentSummaryInformation |

## 快速开始

### 方式一：直接作为命令行工具运行

需要 Python 3（仅使用标准库，零外部依赖）：

```bash
git clone https://github.com/SaulNoble/ai-trace-check.git
cd ai-trace-check

# 扫描单个文件或整个目录
python3 scripts/check_ai_traces.py /path/to/doc.docx

# 导出内嵌图片供目视复核，并扫描 Git 提交历史
python3 scripts/check_ai_traces.py /path/to/dir \
  --images-out /tmp/ai_trace_images \
  --git

# 输出 JSON 或将 Markdown 报告写入文件
python3 scripts/check_ai_traces.py /path/to/doc.docx --json
python3 scripts/check_ai_traces.py /path/to/doc.docx --out report.md
```

**常用参数说明**：

- `paths`：待扫描的文件或目录路径（支持多个，目录会递归扫描）
- `--images-out DIR`：提取文档内嵌图片到指定目录，用于目视检查角落/边缘可见水印
- `--max-images N`：最多提取的图片数量（默认 `50`）
- `--git`：若目标位于 Git 仓库内，同时扫描提交历史中的 AI 署名
- `--json`：以 JSON 格式输出结果（便于集成到自动化流程）
- `--out FILE`：将报告保存到指定文件

**退出码**：`0` = 无实质发现，`1` = 有实质发现，`2` = 执行出错或未找到可检查文件。

### 方式二：作为 Agent Skill 安装（Claude Code 等）

将本仓库克隆或复制到对应工具的 `skills` 目录即可，例如 Claude Code：

```bash
git clone https://github.com/SaulNoble/ai-trace-check.git ~/.claude/skills/ai-trace-check
```

配置完成后，直接在对话中要求“检查这份文档的 AI 痕迹 / 水印 / 元数据”或执行交付前自查即可触发 [SKILL.md](SKILL.md)。

## 项目结构

```text
ai-trace-check/
├── SKILL.md                  # Agent Skill 规范与执行指引
├── scripts/
│   ├── check_ai_traces.py    # CLI 主入口与报告渲染（纯标准库）
│   ├── text_ai_check.py      # 文本水印、AI 署名、链接追踪与文档卫生
│   ├── image_ai_check.py     # OpenAI / 多平台 AI 生图与 SVG 取证
│   ├── ooxml_ole_check.py    # OOXML (Word/Excel/PPT) 与 OLE 解析
│   └── doc_extra_check.py    # RTF / PDF / 纯文本 / Git 历史检查
├── tests/
│   └── test_ai_trace_check.py # 纯标准库 unittest 单元测试
├── README.md
└── LICENSE
```

## 运行单元测试

```bash
python3 -m unittest discover -s tests -v
```

## 合规边界与局限性

- **只查不改**：本工具仅做只读检测与报告，不自动修改任何文档或 Git 历史。
- **合规提示**：依据《人工智能生成合成内容标识办法》，AI 生成合成内容应保留法定显式与隐式标识；本工具仅用于自查与核验，不应用于去除法定标识以冒充人工创作。
- **能力边界**：不做文风统计学鉴定，仅检测客观技术痕迹；图片可见水印需配合 `--images-out` 人工目视复核；老式 OLE 二进制格式（`.doc`/`.wps` 等）为尽力解析，加密文档无法读取；关键词命中需结合上下文判断，避免误报。

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。

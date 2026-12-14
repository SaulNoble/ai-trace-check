---
name: ai-trace-check
description: 检查 Word/WPS/Office 文档与独立图片中的 AI 痕迹与文档卫生问题（只读，不改文件）。支持 .docx/.doc/.wps/.xlsx/.et/.pptx/.dps/.rtf/.pdf/.txt/.md 及 .png/.jpg/.webp/.tiff/.avif/.heic。六类检查：①文本水印（零宽字符/隐藏文字/白字/水印形状）②图片水印与 AI 生图取证（OpenAI ChatGPT/GPT-4o/DALL·E、Google Gemini/Imagen、Firefly、Midjourney、FLUX、SD/ComfyUI 及国标 AIGC 隐式标识，覆盖 C2PA/EXIF UserComment/XMP/PNG iTXt/WebP）③代码痕迹（Markdown残留/AI注释/VBA宏）④脚本生成元数据（python-docx等生成器/ZIP取证/rsid缺失）⑤AI署名（Co-Authored-By Claude 等，含 git 历史）⑥编辑历史时间（创建修改时间/TotalTime/修订/批注）。当用户要求"检查文档AI痕迹/水印/元数据"、"检查图片是不是AI生成的"、"交付前自查"、"去AI署名前检查"时使用。
argument-hint: <文件或目录路径> [--git]
---

# AI 痕迹检查（Word / WPS / Office）

只读扫描，按六大类输出报告。**绝不修改被检查文件**；任何清理动作需用户逐项确认（见末尾边界）。

## 执行步骤

1. **确定目标**：用户给的文件或目录。目录会递归扫描支持的扩展名。
2. **运行脚本**（纯标准库，无需安装依赖）：
   ```bash
   python3 ~/.claude/skills/ai-trace-check/scripts/check_ai_traces.py <路径...> \
     --images-out /tmp/ai_trace_images --git
   ```
   - `--images-out DIR`：提取文档内嵌图片到该目录，供下一步目视复核
   - `--git`：若目标在 git 仓库内，同时扫描提交历史中的 AI 署名
   - `--json`：输出 JSON（需要程序化处理时）
   - 退出码：0=无实质发现，1=有发现，2=出错
3. **图片目视复核**：脚本只能读图片元数据，无法 OCR。用 Read 工具逐张查看 `--images-out` 提取的图片（多于 15 张时挑代表性的），重点看：
   - 角落/边缘的可见水印："AI生成"、"即梦"、"可灵"、"Midjourney"、"DALL·E"、图库水印（视觉中国/Getty/Shutterstock）等
   - 画面内容是否与文档主题一致（AI 配图常有手指/文字畸变）
4. **语境判断**：脚本对 "Claude"、"ChatGPT"、"综上所述" 等词一律报出，但**命中≠AI生成**。结合上下文判断：一篇讨论 AI 的文档出现这些词是正常的。报告中要区分"确证痕迹"（零宽水印、Co-Authored-By、C2PA、python-docx 元数据）与"弱信号/需人工判断"。
5. **二进制格式降级**：老式 .doc/.wps/.xls/.ppt（OLE 格式）脚本会尽力解析元数据+字符串扫描；若提示解析不全，建议用户用 WPS/Word 另存为 .docx 后复查（macOS 可用 `textutil -convert docx 文件.doc`，但会丢失部分原始元数据，仅作内容检查用）。
6. **输出中文汇总**：按六类组织，每条给出 位置 + 证据片段 + 风险级别（高/中/低/信息）+ 处理建议。最后给整体结论：确证 AI 生成 / 强烈疑似 / 仅弱信号 / 未发现。

## 六类检查对照

| 类别 | 检查内容 |
|---|---|
| 1 文本水印 | 零宽字符(U+200B/200C/2060/FEFF/00AD)、Unicode 标签字符(U+E0000-E007F，可解码出隐藏水印原文)、不可见数学运算符(U+2061-2064)、隐藏文字(w:vanish)、白色文字、≤2pt 极小字号、页眉页脚水印形状(PowerPlusWaterMarkObject/v:textpath)、同形异义字符混用 |
| 2 图片水印 | 深度解析 OpenAI (ChatGPT/GPT-4o/gpt-image-1/DALL·E)、Google (Gemini/Imagen)、Adobe Firefly、Midjourney、Microsoft Designer、Meta AI、FLUX、xAI Grok、SD/ComfyUI/NovelAI/InvokeAI/Fooocus 与国产 AI（即梦/豆包/可灵/通义万相/元宝/文心一格等）生图痕迹：PNG `tEXt/iTXt/zTXt/caBX`、JPEG 多段 `APP11` C2PA / `EXIF UserComment` / `XMP`、WebP `EXIF/XMP/C2PA`、AVIF/HEIC、国标 GB/T 45225 `AIGC` JSON 隐式标识、常见 AI 尺寸；可见水印靠第 3 步目视 |
| 3 代码痕迹 | Word 正文残留 Markdown（``` 围栏、**加粗**、## 标题、[链接](url)、表格竖线）、AI 代码注释口癖（"Here's the code"、"I've added"、placeholder）、VBA 宏项目及其中的 AI 关键词、嵌入对象 |
| 4 脚本生成元数据 | app.xml Application（python-docx/Aspose/Pandoc/LibreOffice 等）、core.xml creator/lastModifiedBy、ZIP 条目时间全为 1980-01-01、无 rsid 修订标识、无 thumbnail、custom.xml 自定义属性、WPS 的 KSO* 属性（正常痕迹，非 AI） |
| 5 AI 署名 | 全文/元数据中的 Co-Authored-By: Claude、noreply@anthropic.com、🤖 Generated with、ChatGPT/Copilot 等署名；--git 时扫描全部提交的 message/author/committer，并检测作者时间≠提交者时间（历史重写信号） |
| 6 编辑历史时间 | created==modified、修改早于创建、未来时间、TotalTime=0 但字数上千、revision≤1、修订记录(w:ins/w:del)及作者、批注及作者/日期、people.xml、RTF \edmins、OLE SummaryInformation 的编辑时长/创建保存时间 |

## 清理边界（重要）

- 本 skill **只检查、只报告**。用户要求清理时，先列出将要修改的具体内容，获得明确确认后再动手，且优先在副本上操作。
- **法定标识不可建议去除**：按《人工智能生成合成内容标识办法》，AI 生成合成内容需保留显式标识（如"AI生成"角标）和隐式标识（元数据）。发现这类标识时应报告其存在并说明合规要求，不得帮助用户去除法定标识以冒充人工创作。
- 常规文档卫生清理（作者名、编辑时长、批注、修订记录、内部元数据）属正常隐私处理，可协助，但需确认。
- **git 历史重写**（去 Co-Authored-By 等）会改变 commit hash、需 force-push、影响协作者，属破坏性操作：必须先备份、明确告知后果、用户确认后才执行。

## 局限性

- 不做文风统计学鉴定（无法判断"文字像不像 AI 写的"），只查客观痕迹。
- 图片可见水印依赖目视复核；深度像素级隐写（如 SynthID 等专有不可见像素水印）不在离线元数据检测范围内。
- OLE 二进制格式解析为尽力而为；加密/受保护文档无法读取内容。
- 关键词命中需人工语境判断，避免误报。

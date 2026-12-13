---
name: etsy-tony-full-gigab2b-photos
description: "从 GigaB2B 商品链接、编号或 SKU 制作 Etsy 商品图，默认 15 张。支持按张验收、断点续做、缺图补做和指定图重做。"
---

# Etsy-Tony：GigaB2B 图片生产

按指定 URL、SKU 或已授权的收藏清单出图。默认 15 张独立图片，用户指定数量优先。一次处理一个镜头，连续做完要求的数量，不按批次停下来等用户说“继续”。只问进度或只取素材时不出图。

## 先查任务

在用户项目根目录执行。Q 指本文件旁的 `scripts/photo_queue.py`，RUN 可填任务目录、商品编号或 SKU。使用 Python 3.10+，校验图片用 Pillow。含空格的路径加引号。

- 收到链接、编号或“继续”先运行 `python Q RUN status`，核对商品编号、SKU、目标张数和用户最新意见。默认查找 `etsy-output` 及其 `gigab2b-photo-runs` 子目录。多份匹配时按实际目录选择，不混用。
- 未找到任务才按 [素材与新计划](references/setup.md) 准备。已有原图时只验未确认或变更的原图。新计划按需查 [镜头组合](references/shot-mix.md) 和 [摄影引擎](../etsy-tony-full-photo-engine/SKILL.md) 对应品类。已有计划不重采、不重写。
- 只读查看下一张用 `python Q RUN next`。真实出图直接执行 start，不再预读 next。完整计划、网页源码、API 返回、全部提示词和验收历史留在磁盘，让本地脚本提取必要字段。不要回显长日志、原图编码、整套图片或重复加载其他技能全文。

## 每张依次执行

1. `ready` 时运行 `python Q RUN start`。仅当返回 `generate` 才发起一次图片请求。脚本会先登记图号和目标路径，过程被中断时再次启动不会重复发图。信息都相对 RUN，按该镜头的 prompt、references、check 执行。
2. 用内置 `image_gen`，除非用户另有明确要求。原图在当前上下文首次使用前按平台要求打开，之后复用。主图用 1–2 张，后续一般 2 张，复杂结构最多 4 张。使用原始清晰度，排除仅供比对的图。一次一张，直接展示原生结果。可用原始文件立即存到 target，保留旧版。
3. 打开候选图，按摄影引擎「6. Validate and iterate」核验结构、数量、材质、颜色、细节、比例、构图和氛围。尺寸数字和线条只按已核实的商品尺寸确定性排版。只把实图通过的镜头计为完成。执行 `python Q RUN pass N FILE "画面证据"` 或 `python Q RUN reject N FILE "失败原因"`，N 为图号，FILE 为该候选文件。接着处理返回的下一步。
4. `review` 优先复核已有图片。`check_interruption` 必须先核对原始生成记录及目标文件，无法核实就保留进度，禁止盲目重发。参考图待验、重做、网络失败、异常或需详细证据时只查 [续做命令](references/resume.md) 的相应段落。
5. `finish` 时先复核整套差异和尺寸，再运行 `python Q RUN finish`，以验收记录和交付清单为准。`complete` 直接复用。简报实际完成数、输出位置、尺寸核验与缺失或重做图号，交付能打开的结果。只制图，不下单、不发布、不修改账号、不联系他人。教程和文件结构见 [素材与新计划](references/setup.md)。

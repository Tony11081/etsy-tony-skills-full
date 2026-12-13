# Etsy-Tony Skills 完整版

**把选品、产品开发、商品图、英文文案和草稿流程串起来。完整版公开提供 28 项 Skills。**

作者：**Etsy-Tony** · 抖音号：**93440780745**  
想看怎么跟做，或安装后不知道从哪开始：抖音搜索这个号码，私信 **「Skills」**，说明你正在做的商品和卡住的步骤。无需提供账号密码或 API Key。

## 一条命令安装

需要 Node.js 22.20+、npm、Git，以及支持 Skills 的 AI 客户端。在终端运行：

```bash
npx -y skills add Tony11081/etsy-tony-skills-full -g --all
```

该命令向 Skills CLI 支持的客户端全局安装整包。只装到 Codex：

```bash
npx -y skills add Tony11081/etsy-tony-skills-full -g -a codex --skill '*' -y
```

使用 Gemini CLI 时，在要使用技能的项目目录执行下面的命令。

```bash
npx -y skills add Tony11081/etsy-tony-skills-full -a gemini-cli --skill '*' -y
```

Gemini CLI 安装后用 `/skills list` 确认 `etsy-tony-full` 已被发现，再按技能名交办任务。Antigravity CLI 可把命令中的 `gemini-cli` 换成 `antigravity-cli`，安装后用 `/skills` 检查。[Skills CLI 支持的客户端](https://github.com/vercel-labs/skills/blob/main/docs/agents.md)

安装后新开一次对话。在 Codex 中可以直接输入下面的指令。

```text
$etsy-tony-full 我是新手，请根据我现有的商品资料，带我完成一项实际工作。
```

也可以对支持安装 Skill 的助手说：

```text
请从 https://github.com/Tony11081/etsy-tony-skills-full 安装全部 Skills，然后教我使用 $etsy-tony-full。
```

更新时重新执行安装命令；已安装目录内的个人修改请先备份。整包安装保证内部依赖齐全。本包使用独立的 `etsy-tony-full-*` 名称，可与旧版、[入门版](https://github.com/Tony11081/etsy-tony-skills) 共存。

## 直接复制这些用法

```text
$etsy-tony-full-title 根据这些已确认事实，写一个自然的英文 Etsy 标题，只给标题。

$etsy-tony-full-photo-15 根据我的真实产品图，制作 15 张独立场景图，保持产品和刻字不变。

$etsy-tony-full-gigab2b-photos 为这个 GigaB2B 商品制作 15 张图，已有进度就接着做。

$etsy-tony-full-gigab2b-photos 继续商品 <商品编号或 SKU>，先核对上次生成结果，只补未完成的图。

$etsy-tony-full-original-product 参考这些公开竞品的买家需求，给我 3 个原创产品方向，先让我选款。

$etsy-tony-full-design-skus 先做 6 张独立概念图供我选择，再开发我选中的款式。

$etsy-tony-full-listing 这是商品事实和竞品链接，请做完整英文 Listing 草稿及 13 个标签，标明证据与未知项。

$etsy-tony-full-listing-auditor 审查这个 Etsy 商品链接，给出有证据的修改建议和英文草稿。

$etsy-tony-full-from-reference 按参考图改款，保留我自己的产品结构，保存产品视觉档案。

$etsy-tony-full-gigab2b-draft 为这个 GigaB2B 商品准备完整 Etsy 草稿。先交付本地资料，我指定店铺并授权后再保存后台。
```

## 贴一个 GigaB2B 商品链接就能出图

选择 **Etsy-Tony · GigaB2B 图片生产**，粘贴商品详情页链接并发送。默认生成 15 张独立图片，无需手填 SKU 或执行命令。同一项目中再发该链接会先查已有结果，恢复中断的镜头。遇到网站要求登录时，先在自己的浏览器完成登录。

## GigaB2B 图片中断后怎么继续

从 1.8.0 起，图片任务可以按商品编号、SKU 或任务目录查进度。新开聊天后，在原项目里用上面的“继续商品”指令即可，不需要再粘贴旧对话或整份计划。图片已生成但还没通过验收时，先检查现有文件。同款有多个任务时请指明目录。

默认仍做 15 张独立图片。每次只给出当前镜头的提示词和选中的原图路径，完整资料留在本地。跨电脑续做请复制完整任务目录。详见[逐张保存和恢复](docs/setup.md#逐张保存和恢复)。

## 完整能力

| 工作 | 可以交付什么 |
| --- | --- |
| 标题与 Listing | 单标题、标签、描述、个性化字段、客户回复草稿、商品页审查与 Stats 漏斗诊断 |
| 市场与证据 | 竞品 DNA 拆解、eRank 公开/会员导出研究、关键词组合与确定性验证 |
| 产品开发 | 买家动机、原创方向、设计理论、工艺审查、系列、SKU、定制选项、打样与 QC 记录 |
| 可视化选款 | 独立概念图、选中款的详细开发、可编辑概念稿与文件验收 |
| 商品摄影 | 先读懂产品和买家再定画面的美术指导、分品类场景库、完整 15 图流程、视角、色彩与审美验收、竞品场景学习、图片诊断和失败续作 |
| 婚礼产品 | 刀铲雕刻设计、雕刻母版到场景图、桌号与名字牌设计 |
| 定价 | 合作定价模型、利润与广告上限、GigaB2B 草稿公式计算 |
| 供应链到草稿 | GigaB2B 主商品素材提取、图片生产、本地/外部队列、已授权的后台草稿保存与回读 |
| 卖家知识 | 开店资格、账户归属、收款、真实发货地和生产伙伴的证据核查 |

完整版保留工作方法、参考资料、模板、示例、执行脚本和 eRank CLI 源码。具体任务只加载需要的能力，不会因为“完整版”就每次跑完整套流程。

## 使用前知道这几件事

- **Skills 免费，不代表模型、图片生成或会员服务免费。** 文案与分析可用宿主当前模型；出图默认用 Codex 的内置图片工具；商品图也可以配置自己的 OpenRouter 密钥，改走 GPT 图片接口（按张计费）。其他客户端须有对应工具，安装成功不能证明出图能力可用。
- eRank 会员研究使用自己的已登录账号或真实导出；基础写作不要求 eRank。Clawlist Gemini 仅在明确选用对应流程时需要自己的配置。见 [工具与配置](docs/setup.md)。
- 商品、成本、库存、尺寸、材质、交期和账号均来自使用者自己的已确认资料。没有附带作者的私人商品原图、店铺数据、登录状态或密钥。
- 默认研究、制作和草稿。进入店铺保存必须已有明确授权；发布、采购、支付、删除和账号变更不会因安装而获准。
- 模型图不是实物样品；历史知识库不是当前政策。当前平台规则要在执行时核对官方来源，未知事实保持未知。

## 教程与反馈

先看 [新手跟做](docs/quickstart.md)，技术问题也可在 [GitHub Issues](https://github.com/Tony11081/etsy-tony-skills-full/issues) 提交不含隐私的复现说明。

需要人工讲解时：**抖音搜索 93440780745（Etsy-Tony），私信「Skills」**。最好带上“使用哪项能力、期待什么结果、实际卡在哪一步”，不要发送密码、Token、客户订单或未脱敏后台截图。

品牌入口只用于新手说明和用户主动求助；不插入英文商品成品、不加图片水印、不强制关注、不隐去步骤、不收集使用数据。不会承诺排名、流量、销量或账号安全。

## 项目说明

- 版本 `1.6.0`
- 主入口：`etsy-tony-full`
- [全部能力目录](docs/catalog.md) · [配置说明](docs/setup.md) · [来源与许可](NOTICE.md)
- 采用 MIT License；Etsy、eRank、GigaB2B 等名称属于各自权利人，本项目与这些平台无官方隶属关系。

结构参考 DBS 的总入口、专用能力与按需参考资料方式；业务流程来自 Etsy-Tony 的 Etsy 工作实践，没有复制 DBS 的业务内容或品牌。

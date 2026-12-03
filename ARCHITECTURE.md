# 项目架构与业务流程说明

## 1. 项目定位

这是一个基于本地 CSV 知识库的《崩坏：星穹铁道》网页版智能客服，目标不是“通用聊天机器人”，而是具备企业服务流程的垂直客服系统：

- 回答必须尽量基于知识库，降低幻觉；
- 回答可溯源，用户能看到本次使用的知识原文；
- 知识库未命中时有转人工兜底；
- 用户可以对回答点赞/点踩，点踩原因沉淀为 Bad Case；
- 支持多轮对话和引导式快捷提问。

## 2. 完整业务流

```text
用户
 ├─ 点击欢迎语下的快捷按钮 ─┐
 └─ 在底部 chat_input 输入 ──┤
                            ▼
              pending_question（session_state）
                            ▼
                  st.rerun() 统一触发
                            ▼
                handle_user_question()
                            ▼
   load_knowledge() → build_knowledge_text()
                            ▼
               build_system_prompt()
                            ▼
          build_chat_messages() + 历史对话
                            ▼
              OpenAI SDK → 智谱 GLM API
                            ▼
        回答展示 → 来源折叠面板 / 转人工 / 反馈
```

### 步骤说明

1. **用户输入**
   - 首次进入时，主聊天区显示 assistant 欢迎语和三个横向快捷按钮；
   - 用户也可以直接在底部 `st.chat_input` 输入问题。

2. **快捷按钮预处理**
   - 快捷按钮不直接调用模型，而是把问题写入 `st.session_state.pending_question`；
   - 手动输入也一样写入 `pending_question`，随后 `st.rerun()`；
   - 下一次脚本运行由 `handle_user_question()` 统一消费，避免两套逻辑。

3. **知识库加载与“检索”**
   - `load_knowledge()` 用 pandas 读取 CSV，编码为 `utf-8-sig`，自动处理 BOM；
   - 只保留「中文标题」「中文正文」，空值转为空字符串；
   - 当前版本采用**全量知识注入**：把所有知识拼成文本放进 System Prompt，不是向量检索；
   - 每条 assistant 消息都会保存本次使用的知识条目，供“知识溯源”展示。

4. **Prompt 组装**
   - `build_system_prompt()` 写入严格规则：仅依据知识库、禁止先验知识扩充、未命中返回固定文案；
   - `build_chat_messages()` 负责把 System Prompt 和历史消息拼成 OpenAI 格式；
   - 只传 `role/content`，不把 `id`、`sources` 等前端字段传给模型。

5. **大模型调用与输出**
   - 通过 OpenAI Python SDK 调用智谱 GLM 的 OpenAI 兼容接口；
   - 当前模型：`glm-4-flash`；
   - `temperature=0.1`，降低随机性；
   - **当前为一次性返回（非流式）**，前端使用 `st.spinner("正在思考...")` 提示；
   - 如需流式输出，可将调用改为 `stream=True`，并用 `st.write_stream()` 逐块渲染。此项为后续优化，不是当前已实现能力。

6. **兜底转人工**
   - 如果回答包含固定文案「抱歉，知识库中未找到相关信息」，视为知识库未命中；
   - 回答下方显示红色“⚠️ 转接人工客服”按钮；
   - 按钮使用 `mailto:` 打开邮件客户端，收件人为配置的客服邮箱，并自动带入用户问题。

7. **记录 Bad Case**
   - 每条正常回答下方有 `st.feedback("thumbs")` 点赞/点踩；
   - 点踩后显示原因下拉框（答非所问、信息错误、回答太长、回答太短、其他）；
   - 提交后追加写入 `feedback_log.csv`，字段为：时间、用户问题、点踩原因；
   - 后续可基于该文件做问题聚类和知识库补全。

## 3. 技术栈清单

| 层级 | 技术 / 组件 | 说明 |
|---|---|---|
| 前端框架 | Streamlit | `st.chat_message`、`st.chat_input`、`st.columns`、`st.expander`、`st.feedback` |
| 大模型 | 智谱 GLM-4-Flash | 通过 OpenAI 兼容接口调用 |
| 模型 SDK | openai | 官方 Python 客户端，替换 `base_url` 即可接入智谱 |
| 数据处理 | pandas | 读取 CSV、处理空值、追加反馈记录 |
| 配置管理 | python-dotenv | 从 `.env` 读取 API Key、Base URL、模型名 |
| 自动化测试 | pytest | 覆盖 CSV BOM、Prompt 拼接、兜底判断 |
| 运行环境 | Python 3.12 + venv | 本地虚拟环境 |
| 部署方式 | Streamlit 服务 | 当前本地运行于 8502 端口；线上平台以实际部署为准 |
| 版本控制 | Git + GitHub | 代码托管，`.env` 等敏感文件不入库 |
| 反馈存储 | CSV | `feedback_log.csv`，便于 Excel 分析 |
| 转人工通道 | mailto 邮件链接 | 无需额外后端服务即可演示兜底流程 |

## 4. 代码模块职责

| 模块 / 函数 | 职责 |
|---|---|
| `load_knowledge()` | 读取 CSV，处理 BOM、空值和缺失列 |
| `build_knowledge_text()` | 把结构化知识拼成 System Prompt 文本 |
| `build_system_prompt()` | 生成严格客服规则和知识库上下文 |
| `build_chat_messages()` | 组装 System Prompt + 历史消息，过滤前端字段 |
| `get_client()` | 创建并缓存 OpenAI 兼容客户端 |
| `handle_user_question()` | 统一处理快捷按钮和手动输入，调用模型并渲染回答 |
| `render_welcome()` | 首次进入时的欢迎语和横向快捷按钮 |
| `render_sources()` | 知识溯源折叠面板 |
| `render_handoff()` | 未命中时的转人工提示和邮件按钮 |
| `render_feedback()` | 点赞/点踩、点踩原因和反馈入库 |
| `is_knowledge_miss()` | 判断回答是否触发知识库未命中兜底 |

## 5. 关键设计取舍

### 5.1 为什么当前不做向量检索？

当前知识库规模很小，全量注入实现简单、可解释、链路短，适合先验证业务闭环。后续知识条目变多时，再升级为关键词召回或向量检索，避免一次性引入向量数据库和额外运维成本。

### 5.2 为什么 temperature 设为 0.1？

客服场景更重视稳定性和可追溯性，不需要创作型输出。低温度可以减少模型自由发挥，但仍需配合严格 System Prompt，单靠温度无法根治幻觉。

### 5.3 为什么快捷按钮要走 `pending_question`？

`st.chat_input` 不支持程序化填入内容，而 Streamlit 每次交互都会重跑脚本。把“用户想发送的问题”暂存在 `session_state.pending_question`，再通过 `st.rerun()` 统一消费，可以让快捷按钮和手动输入复用同一个处理函数，避免状态分叉。

### 5.4 为什么反馈写 CSV 而不是数据库？

当前是单机演示和面试复盘场景，CSV 成本最低、可直接用 Excel 做痛点分析。生产环境应替换为数据库或埋点平台，并考虑并发写入、去重和隐私脱敏。

## 6. 当前限制与后续规划

- **流式输出**：当前为非流式一次性返回；后续可改为 `stream=True` + `st.write_stream()`。
- **知识检索**：当前为全量注入；知识量增大后升级为关键词/向量召回。
- **反馈存储**：CSV 适合演示，生产建议使用数据库并增加用户标识、会话 ID。
- **权限与审计**：当前没有登录和角色权限；企业场景需要补统一认证、访问日志和敏感信息脱敏。
- **可观测性**：当前只有页面提示；后续可接入日志、调用耗时、Token 消耗和失败率监控。
- **部署**：当前代码未绑定特定云平台，按 Streamlit 服务方式部署即可；线上域名和平台以实际部署为准。

## 7. 面试可讲的技术亮点

1. **RAG 的轻量落地**：先用“全量知识注入 + 严格 Prompt”验证业务闭环，再逐步升级检索方案。
2. **幻觉治理**：低 temperature、严格 System Prompt、固定拒答文案、知识来源展示四层配合。
3. **服务闭环**：未命中转人工、点踩反馈入库，形成“回答 → 反馈 → 知识库补全”的 Bad Case 闭环。
4. **Streamlit 状态管理**：用 `session_state` 管理多轮历史和待处理问题，统一快捷按钮与手动输入。
5. **可测试性**：把 Prompt 拼接和兜底判断抽成纯函数，用 pytest 在不调用真实模型的情况下覆盖核心逻辑。
6. **安全意识**：API Key 和 GitHub Token 放在 `.env`，通过 `.gitignore` 排除，避免凭证入库。

## 8. 工程与版本控制规范

### 8.1 代码统一性

本项目（包含所有核心代码、测试脚本、开发日志、CSV 知识库等）统一托管在单一主仓库：

- 仓库：`Tristan189/honkai-ai-assistant`
- 地址：https://github.com/Tristan189/honkai-ai-assistant
- 不在仓库外单独存放项目附属文件

### 8.2 分支管理

- 主分支：`main`
- 本地 `main` 跟踪 `origin/main`
- 所有提交默认进入 `main`，保持单一主干
- `origin` 已绑定上述仓库；push 使用 `https://github.com:443/...` 直连，绕过全局 Git 镜像地址重写

### 8.3 AI 协作规范

- 后续所有通过 AI 生成的新文件或修改，默认直接 `commit` 并 `push` 到该已有仓库；
- 不再新建仓库，也不把文件单独存放到其他目录；
- 默认流程：修改代码 → 涉及核心逻辑先跑 `pytest` → 在 `DEV_LOG.md` 顶部追加当天日志 → `commit` → `push` 到 `origin/main`；
- 不再询问“推送到哪里”。

### 8.4 安全规范

- 严禁将 `.env` 等包含敏感密钥的文件推送到公共仓库；
- `.env`、`.venv/`、`__pycache__/`、`feedback_log.csv` 已加入 `.gitignore`；
- 仓库只保留代码、文档、测试、CSV 知识库等可公开内容；
- 推送凭证不写入 remote URL，运行时从 `.env` 读取并通过临时 askpass 使用。

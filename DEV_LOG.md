# 开发日志 DEV_LOG

> 记录每次代码修改的业务背景、技术方案和踩坑经验，方便面试复盘和后续维护。
> **维护约定：每次修改代码后，必须在“历史记录”最上方追加一条当天的日志。**

## 日志模板

### YYYY-MM-DD｜模块名称

- **修改模块**：
- **业务痛点**：
- **技术实现方案**：
- **遇到的坑及解决方式**：

---

## 2026-12-03｜确立 Git 版本控制与 AI 协作规范

- **修改模块**：`ARCHITECTURE.md`、`DEV_LOG.md`。
- **业务痛点**：
  - Git 绑定、分支和 AI 协作方式只存在于对话里，缺少项目内的正式规范；
  - 后续新增文件或修改容易再次出现“放哪里、推哪里”的不确定性；
  - 敏感文件如果误提交，会造成密钥泄露风险。
- **技术实现方案**：
  - 在 `ARCHITECTURE.md` 新增“工程与版本控制规范”章节，明确代码统一性、分支管理、AI 协作规范和安全规范；
  - 固定主仓库为 `Tristan189/honkai-ai-assistant`，主分支为 `main`；
  - 后续 AI 生成的新文件或修改默认直接 commit + push，不再新建仓库或单独存放；
  - `.env` 等敏感文件继续由 `.gitignore` 排除。
- **遇到的坑及解决方式**：
  - 文档类修改不涉及核心逻辑，但仍运行 `pytest` 做回归确认，结果 `6 passed`；
  - 规范只写进聊天记录容易丢失，因此同时写入架构文档、开发日志和项目记忆。

---

## 2026-12-03｜Git 仓库绑定与自动推送规范

- **修改模块**：Git remote 配置、`DEV_LOG.md`、`ARCHITECTURE.md`。
- **业务痛点**：
  - 本地目录一开始不是 Git 仓库，提交和推送目标不明确；
  - 全局 Git 配置把 GitHub 地址重写到了 `ghfast.top` 镜像，推送路径不稳定；
  - 每次完成任务都要询问“推送到哪里”，影响连续开发效率。
- **技术实现方案**：
  - 将 `origin` 固定为 `https://github.com/Tristan189/honkai-ai-assistant.git`；
  - 本地 `main` 跟踪 `origin/main`；
  - 单独设置 `remote.origin.pushurl` 为 `https://github.com:443/...`，绕过全局 `insteadOf` 对 push 地址的重写；
  - 后续所有代码、文档、测试文件默认直接 commit 并 push 到该仓库，不再询问推送目标。
- **遇到的坑及解决方式**：
  - 全局 `url.https://ghfast.top/https://github.com/.insteadOf` 同时影响 fetch 和 push，导致 `git remote -v` 显示镜像地址；
  - 使用带 `:443` 端口的直连 pushurl 可以绕过前缀匹配；
  - 推送凭证不写入 remote URL，每次从 `.env` 读取 Token 并通过临时 askpass 使用，避免令牌出现在命令或仓库配置中。

---

## 2026-12-03｜工程化规范与自动化测试

- **修改模块**：
  - `app.py`：抽出 `build_chat_messages()` 和 `is_knowledge_miss()` 两个纯函数；
  - 新增 `test_app.py`、`DEV_LOG.md`、`ARCHITECTURE.md`、`.gitignore`；
  - `requirements.txt` 增加 `pytest`。
- **业务痛点**：
  - Prompt 拼接和“知识库未命中”判断原本散落在 Streamlit UI 流程里，无法单独测试；
  - 项目缺少开发记录和架构说明，面试复盘时需要重新翻代码；
  - 项目要推送到 GitHub，但 `.env`、`.venv`、反馈日志不能被提交。
- **技术实现方案**：
  - 把“System Prompt + 历史消息”的组装逻辑抽成 `build_chat_messages()`；
  - 把兜底文案判断抽成 `is_knowledge_miss()`，UI 只负责渲染转人工按钮；
  - 用 pytest 覆盖 CSV BOM 读取、Prompt 拼接、严格规则文案、兜底判断；
  - 新建 `.gitignore`，排除 `.env`、`.venv/`、`__pycache__/`、`feedback_log.csv` 等敏感或生成文件。
- **遇到的坑及解决方式**：
  - Streamlit 是“脚本式执行”，直接 import `app.py` 会触发页面代码。测试中提前设置假的 `LLM_API_KEY` 等环境变量，并在 bare mode 下导入，避免依赖真实 Key；
  - `st.cache_data` 会按参数缓存。BOM 测试使用 pytest 的临时 CSV 路径，避免缓存污染；
  - `pytest` 未安装，先执行 `pip install -r requirements.txt`，最终测试结果：`6 passed`。

---

## 2026-12-02｜布局重构与引导式快捷提问

- **修改模块**：`app.py` 主页面、`st.sidebar`、聊天输入区、聊天处理流程。
- **业务痛点**：
  - 上一版把快捷提问放在侧边栏，交互路径长，用户还要再点一次“发送”；
  - 页面改版后聊天框不明显，布局显得零散；
  - 快捷按钮和手动输入各自一套逻辑，容易出现状态不同步。
- **技术实现方案**：
  - 侧边栏只保留“知识库状态”“显示知识库检索详情”“清空对话”；
  - 没有历史记录时，以 assistant 身份显示欢迎语，并用 `st.columns(3)` 横向排列快捷提问；
  - 快捷按钮点击后写入 `st.session_state.pending_question` 并 `st.rerun()`，实现一键提问；
  - 底部恢复 `st.chat_input`，同样写入 `pending_question`；
  - 两条入口最终都调用同一个 `handle_user_question()`，保证会话状态一致。
- **遇到的坑及解决方式**：
  - `st.chat_input` 不支持程序化填入内容，所以不能直接把快捷问题塞进输入框；
  - 改用“待处理问题队列”模式：按钮只负责写入 `pending_question`，真正的模型调用在 rerun 后统一执行；
  - 用 `st.session_state.pop("pending_question", None)` 取走并清空，避免页面刷新时重复调用大模型。

---

## 2026-12-02｜企业级服务流程：知识溯源、转人工、Bad Case 收集

- **修改模块**：`app.py` 的回答渲染区、侧边栏、反馈逻辑；新增 `feedback_log.csv`。
- **业务痛点**：
  - 用户不知道回答依据是什么，信任度不足；
  - 知识库未命中时没有兜底路径，用户只能自己离开；
  - 用户不满意时没有结构化反馈，无法做痛点分析。
- **技术实现方案**：
  - 侧边栏增加“显示知识库检索详情”开关，回答下方用 `st.expander` 展示本次使用的 CSV 原文；
  - 识别固定兜底文案「抱歉，知识库中未找到相关信息」，回答下方显示红色“转接人工客服”按钮，通过 `mailto:` 打开邮件并自动带上用户问题；
  - 每条正常回答下方使用 `st.feedback("thumbs")` 收集点赞/点踩；
  - 点踩后显示原因下拉框，提交后把“时间、用户问题、点踩原因”追加到 `feedback_log.csv`。
- **遇到的坑及解决方式**：
  - `st.feedback` 返回值是 `1=点赞、0=点踩`，需要按索引判断；
  - 点踩表单在 rerun 后可能重复提交，使用 `feedback_submitted` 标记避免重复写入；
  - 追加 CSV 时如果每次都用 `utf-8-sig`，会在文件中间重复写入 BOM。解决方式：首次创建用 `utf-8-sig`，后续追加用 `utf-8`。

---

## 2026-12-02｜回答准确性治理：Temperature 与严格 System Prompt

- **修改模块**：`app.py` 的 `build_system_prompt()` 和大模型调用参数。
- **业务痛点**：
  - 模型开始脱离 CSV 知识库，自行补充游戏背景、版本、链接等内容；
  - 回答随机性偏高，同一问题多次回答不稳定；
  - 知识库未命中时没有统一拒答话术。
- **技术实现方案**：
  - 把 `temperature` 从 `0.3` 降到 `0.1`；
  - System Prompt 改为“最高优先级规则”，明确要求：
    - 必须严格且仅根据知识库回答；
    - 未命中时直接返回固定文案「抱歉，知识库中未找到相关信息，建议您联系人工客服。」；
    - 严禁利用先验知识扩充和杜撰；
  - 用“知识库内问题 + 知识库外问题”做验证，确认知识库外问题会返回固定拒答文案。
- **遇到的坑及解决方式**：
  - 只降低 temperature 不足以完全约束模型，必须同时收紧 System Prompt；
  - 模型可能改写拒答话术，因此把固定文案作为字符串常量 `NOT_FOUND_MARKER`，用于后续转人工判断；
  - 验证时发现模型会尝试补充“iOS 游戏内入口”等错误信息，严格 Prompt 后改为引导到官方兑换网站。

---

## 2026-12-02｜模型切换与稳定性：DeepSeek → 智谱 GLM

- **修改模块**：`.env`、`app.py` 的客户端初始化与模型配置。
- **业务痛点**：
  - 最初使用 DeepSeek，接口调用报错，项目无法稳定回答；
  - 需要在不改业务代码的前提下切换模型供应商；
  - 免费模型存在限流和响应速度问题。
- **技术实现方案**：
  - 利用智谱 GLM 的 OpenAI 兼容接口，只替换 `base_url`、`api_key`、`model`；
  - 配置统一放入 `.env`，代码通过 `python-dotenv` 读取，避免把 Key 写死在 `app.py`；
  - 对比 `glm-4-flash`、`glm-4.7-flash` 的速度和稳定性，最终回到 `glm-4-flash`。
- **遇到的坑及解决方式**：
  - `glm-4.7-flash` 属于推理型模型，响应明显更慢，且高峰期容易 429 限流；
  - 免费 Flash 模型在访问量大时会返回限流错误，页面增加中文提示，引导用户稍后重试；
  - 模型名称必须与平台实际可用模型一致，切换后要实际调用一次验证，而不是只看文档。

---

## 2026-12-02｜项目初始化：CSV 知识库 + Streamlit + 多轮对话

- **修改模块**：`app.py`、`requirements.txt`、`.env`、CSV 知识库。
- **业务痛点**：
  - 需要一个网页版《星穹铁道》智能客服；
  - 知识库是 CSV，存在 BOM 头，直接读取容易出现列名异常；
  - 需要支持多轮对话，而不是每次独立问答。
- **技术实现方案**：
  - 使用 `pandas.read_csv(..., encoding="utf-8-sig")` 读取 CSV，自动去掉 BOM；
  - 只提取「中文标题」「中文正文」，拼接成纯文本放入 System Prompt；
  - 使用 OpenAI 官方 Python SDK 调用兼容接口；
  - 用 `st.session_state.messages` 保存历史消息，每次请求携带完整上下文；
  - 对文件不存在、编码错误、列缺失、API Key 无效、限流、网络错误做中文提示。
- **遇到的坑及解决方式**：
  - BOM 会让第一列列名变成 `\ufeff序号`，导致按列名取数失败；`utf-8-sig` 可以解决；
  - CSV 中的空值会被 pandas 读成 `NaN`，拼接前先 `fillna("")`；
  - 直接把带 `id`、`sources` 等前端字段的消息传给 OpenAI SDK 会报参数错误，后来统一用 `build_chat_messages()` 只保留 `role/content`。

"""
《崩坏：星穹铁道》智能客服（Streamlit 版）

整体流程：
1. 从 .env 读取智谱 GLM 的 API Key、Base URL 和模型名称；
2. 用 pandas 读取本地 CSV 知识库，把「中文标题 + 中文正文」拼成一段纯文本；
3. 把这段文本放进 System Prompt，作为大模型回答时的知识依据；
4. 用户在网页输入问题，程序带上历史对话调用智谱 GLM，实现多轮问答；
5. 企业级服务流程：知识可溯源、引导式快捷提问、转人工兜底、用户点踩反馈收集。

运行方式：streamlit run app.py
"""

import os
import uuid
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from openai import APIConnectionError, APIError, AuthenticationError, OpenAI, RateLimitError

# ---------------------------------------------------------------------------
# 1. 读取 .env 中的配置
# ---------------------------------------------------------------------------
# load_dotenv() 会读取当前目录下的 .env 文件，并把里面的键值对写入环境变量。
# 这样 API Key 不会出现在代码里，避免泄露。
load_dotenv()

API_KEY = os.getenv("LLM_API_KEY")
BASE_URL = os.getenv("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4")
MODEL_NAME = os.getenv("LLM_MODEL", "glm-4-flash")

# CSV 知识库的文件名（与 app.py 放在同一目录）
CSV_PATH = "honkai-star-rail-help-center-71.csv"

# 用户点踩反馈的保存路径
FEEDBACK_LOG_PATH = "feedback_log.csv"

# 大模型在“知识库找不到答案”时必须返回的固定文案（用于判断是否转人工）
NOT_FOUND_MARKER = "抱歉，知识库中未找到相关信息"

# 转人工客服的邮箱
CONTACT_EMAIL = "songtao.94@outlook.com"

# 点踩原因下拉菜单的选项
FEEDBACK_REASONS = ["答非所问", "信息错误", "回答太长", "回答太短", "其他"]

# 首次进入聊天区时展示的欢迎语
WELCOME_TEXT = "您好，我是星穹铁道客服。您可以直接输入问题，或者点击下方您想了解的内容："

# 欢迎语下方横向排列的快捷提问
QUICK_QUESTIONS = ["兑换码怎么用？", "iOS怎么兑换？", "Android怎么兑换？"]

# 网页的基础设置：标题、图标、页面宽度
st.set_page_config(page_title="星穹铁道智能客服", page_icon="🚂", layout="centered")
st.title("🚂 《崩坏：星穹铁道》智能客服")
st.caption("基于本地帮助中心知识库 + 智谱 GLM-4-Flash 大模型，回答游戏相关问题。")


# ---------------------------------------------------------------------------
# 2. 读取 CSV，返回结构化的知识列表
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_knowledge(csv_path: str) -> list[dict]:
    """
    读取 CSV 知识库，返回结构化的知识列表。

    参数:
        csv_path: CSV 文件路径。

    返回:
        [{"title": "兑换码怎么用？", "body": "**情况一：Android 设备** ..."}, ...]

    关键点说明：
    - encoding="utf-8-sig"：
      这份 CSV 带有 BOM 头（文件开头的不可见字符 \ufeff）。
      如果直接用 "utf-8" 读取，第一列列名会变成 "\ufeff序号"，
      导致后续按列名取数据时找不到列。utf-8-sig 会自动去掉 BOM。
    - 使用 pandas 读取后，只保留「中文标题」「中文正文」两列。
    - 正文里可能有空值（NaN），先 fillna("") 转成空字符串，避免拼接出 "nan"。
    - 返回列表而不是一段字符串，是为了后面能在页面上逐条展示“知识来源”。
    """
    # 用 pandas 读取 CSV；sep 默认为逗号，这里无需额外指定
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # 检查必需的两列是否存在，缺失时给出明确的中文错误
    required_columns = ["中文标题", "中文正文"]
    missing_columns = [col for col in required_columns if col not in df.columns]
    if missing_columns:
        raise ValueError("CSV 缺少必需的列：" + "、".join(missing_columns))

    # 只保留需要的中文标题和中文正文两列
    df = df[required_columns]

    # 把空值填充为空字符串，并统一转成字符串类型
    df = df.fillna("").astype(str)

    # 逐行整理成结构化数据，方便后面展示来源和拼接 System Prompt
    entries = []
    for _, row in df.iterrows():
        title = row["中文标题"].strip()
        body = row["中文正文"].strip()

        # 标题和正文都为空的记录直接跳过
        if not title and not body:
            continue

        entries.append({"title": title, "body": body})

    return entries


def build_knowledge_text(entries: list[dict]) -> str:
    """
    把结构化的知识列表重新拼成一段纯文本，供 System Prompt 使用。
    """
    return "\n\n".join(f"## {item['title']}\n{item['body']}" for item in entries)


# ---------------------------------------------------------------------------
# 3. 构造 System Prompt
# ---------------------------------------------------------------------------
def build_system_prompt(knowledge: str) -> str:
    """
    把知识库文本包进 System Prompt，告诉模型它的身份和回答规则。
    """
    return f"""你是一个严谨的客服助手，必须严格且仅根据提供的知识库内容来回答。

【最高优先级规则，必须严格遵守】
1. 你是一个严谨的客服助手，必须严格且仅根据提供的知识库内容来回答。
2. 如果知识库中没有包含用户问题的答案，请直接回答：『抱歉，知识库中未找到相关信息，建议您联系人工客服。』
3. 严禁利用你自己的先验知识进行任何扩充和杜撰。
4. 不要补充知识库以外的背景、版本、链接、步骤或猜测。
5. 回答使用简体中文，语气友好、简洁，步骤类问题请分点说明。

【知识库】
{knowledge}
【知识库结束】"""


def build_chat_messages(knowledge_text: str, history: list[dict]) -> list[dict]:
    """
    组装真正发给大模型的消息列表：
    - 第一条是包含知识库的 System Prompt；
    - 后面是历史消息，只保留 role/content，去掉 id、sources 等前端字段。

    单独抽成纯函数，便于 pytest 验证“用户问题 + 知识库内容”是否都被正确放入。
    """
    return [
        {"role": "system", "content": build_system_prompt(knowledge_text)},
        *[
            {"role": item["role"], "content": item["content"]}
            for item in history
        ],
    ]


# ---------------------------------------------------------------------------
# 4. 创建智谱 GLM 客户端
# ---------------------------------------------------------------------------
@st.cache_resource
def get_client(api_key: str, base_url: str) -> OpenAI:
    """
    智谱 GLM 兼容 OpenAI 接口，所以直接用 openai 官方库，
    只需把 base_url 指向智谱开放平台即可。
    使用 cache_resource 缓存客户端，避免每次页面刷新都重新创建。
    """
    return OpenAI(api_key=api_key, base_url=base_url)


# ---------------------------------------------------------------------------
# 5. 业务辅助函数（知识来源、转人工、用户反馈）
# ---------------------------------------------------------------------------
def render_sources(entries: list[dict]) -> None:
    """
    在回答下方用折叠面板展示本次作为背景知识使用的 CSV 原文。
    """
    with st.expander("📚 知识库检索详情（CSV 原文）"):
        st.caption(f"本次向模型提供了 {len(entries)} 条知识。")
        for index, item in enumerate(entries, start=1):
            st.markdown(f"**{index}. {item['title'] or '未命名知识'}**")
            st.markdown(item["body"] or "（正文为空）")
            if index < len(entries):
                st.divider()


def render_handoff(question: str) -> None:
    """
    知识库未命中时，展示红色的“转接人工客服”按钮。
    按钮使用 mailto 协议，点击后会打开本机邮件客户端并自动带上用户问题。
    """
    st.error("知识库中未找到相关信息，建议转接人工客服。")

    subject = quote("《星穹铁道》智能客服转人工请求", safe="")
    body = quote(
        f"用户问题：{question}\n\n知识库未找到答案，请人工协助处理。",
        safe="",
    )
    st.link_button(
        "⚠️ 转接人工客服",
        f"mailto:{CONTACT_EMAIL}?subject={subject}&body={body}",
        type="primary",  # primary 在 Streamlit 默认主题下是红色按钮
        use_container_width=True,
    )


def append_feedback_to_csv(question: str, reason: str) -> None:
    """
    把一条点踩反馈追加写入 feedback_log.csv。

    编码说明：
    - 第一次创建文件时使用 utf-8-sig，让 Excel 能正确识别中文；
    - 后续追加使用 utf-8，避免每次追加都在文件中间写入 BOM。
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    record = pd.DataFrame(
        [
            {
                "时间": now,
                "用户问题": question,
                "点踩原因": reason,
            }
        ]
    )

    file_has_content = (
        os.path.exists(FEEDBACK_LOG_PATH) and os.path.getsize(FEEDBACK_LOG_PATH) > 0
    )
    record.to_csv(
        FEEDBACK_LOG_PATH,
        mode="a",
        header=not file_has_content,
        index=False,
        encoding="utf-8" if file_has_content else "utf-8-sig",
    )


def render_feedback(message: dict) -> None:
    """
    在每条 AI 回答下方渲染点赞/点踩。
    用户点踩后出现原因下拉框，提交后把“用户问题 + 点踩原因”写入 CSV。
    """
    message_id = message["id"]
    value = st.feedback("thumbs", key=f"feedback_{message_id}")

    # 还没评价
    if value is None:
        return

    # st.feedback 的返回值：1 = 点赞，0 = 点踩
    if value == 1:
        st.caption("感谢你的认可！")
        return

    # 已经提交过点踩反馈，避免重复写入
    if message.get("feedback_submitted"):
        st.caption(f"已记录反馈：{message.get('feedback_reason', '')}")
        return

    # 点踩后弹出原因下拉菜单
    with st.form(key=f"feedback_form_{message_id}"):
        reason = st.selectbox(
            "请选择点踩原因",
            FEEDBACK_REASONS,
            index=None,
            placeholder="请选择原因",
            key=f"feedback_reason_{message_id}",
        )
        submitted = st.form_submit_button("提交反馈")

    if submitted:
        if not reason:
            st.warning("请先选择点踩原因。")
            return

        try:
            append_feedback_to_csv(message.get("question", ""), reason)
        except Exception as exc:
            st.error(f"反馈保存失败：{exc}")
            return

        # 标记已提交，避免同一条回答被重复记录
        message["feedback_submitted"] = True
        message["feedback_reason"] = reason
        st.rerun()


def is_knowledge_miss(answer: str) -> bool:
    """
    判断模型回答是否触发了“知识库未命中”的兜底文案。
    抽成纯函数后，pytest 不需要调用真实大模型就能验证转人工逻辑。
    """
    return NOT_FOUND_MARKER in answer


def render_answer_extras(message: dict, show_sources: bool) -> None:
    """
    统一渲染 AI 回答下方的业务组件：
    1. 未命中知识库 -> 转人工按钮；
    2. 开启开关 -> 知识来源折叠面板；
    3. 正常回答 -> 点赞/点踩反馈。
    """
    if is_knowledge_miss(message["content"]):
        render_handoff(message.get("question", ""))

    if show_sources and message.get("sources"):
        render_sources(message["sources"])

    if not message.get("is_error"):
        render_feedback(message)


# ---------------------------------------------------------------------------
# 6. 统一的提问处理函数
# ---------------------------------------------------------------------------
def handle_user_question(
    prompt: str,
    knowledge_text: str,
    knowledge_entries: list[dict],
    show_sources: bool,
) -> None:
    """
    无论是点击快捷提问，还是手动在 chat_input 输入，最终都调用这个函数。

    处理步骤：
    1. 把用户问题加入历史并显示；
    2. 组装 System Prompt + 历史消息，调用智谱 GLM；
    3. 把回答加入历史，并渲染来源、转人工、反馈等业务组件。
    """
    prompt = prompt.strip()
    if not prompt:
        return

    # 1) 用户消息
    st.session_state.messages.append(
        {"role": "user", "content": prompt, "id": uuid.uuid4().hex}
    )
    with st.chat_message("user"):
        st.markdown(prompt)

    # 2) 调用大模型
    with st.chat_message("assistant"):
        is_error = False
        with st.spinner("正在思考..."):
            try:
                client = get_client(API_KEY, BASE_URL)

                # 统一由纯函数组装 System Prompt + 历史消息
                response = client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=build_chat_messages(
                        knowledge_text,
                        st.session_state.messages,
                    ),
                    temperature=0.1,  # 客服场景大幅降低随机性，避免模型发散或自行补充知识
                )
                answer = (
                    response.choices[0].message.content
                    or "抱歉，模型没有返回内容，请换个问法再试一次。"
                )

            except AuthenticationError:
                is_error = True
                answer = "抱歉，API Key 无效或已失效，请检查 .env 中的 LLM_API_KEY 是否正确。"
            except RateLimitError:
                is_error = True
                answer = "抱歉，模型当前访问量较大（请求被限流），请稍等几秒再试一次。"
            except APIConnectionError:
                is_error = True
                answer = "抱歉，无法连接到智谱 GLM 服务，请检查网络后重试。"
            except APIError as exc:
                is_error = True
                answer = f"抱歉，AI 服务返回了错误：{exc}"
            except Exception as exc:
                is_error = True
                answer = f"抱歉，发生了未知错误：{exc}"

            # 3) 保存回答及本次使用的知识，供来源展示和反馈使用
            answer_message = {
                "role": "assistant",
                "content": answer,
                "id": uuid.uuid4().hex,
                "question": prompt,
                "sources": knowledge_entries,
                "is_error": is_error,
            }
            st.session_state.messages.append(answer_message)

            # 4) 显示回答，并渲染回答下方的业务组件
            st.markdown(answer)
            render_answer_extras(answer_message, show_sources)


def render_welcome() -> None:
    """
    没有历史记录时，以 assistant 的身份展示欢迎语和横向快捷提问。
    点击快捷按钮 -> 写入 pending_question -> rerun -> 走统一处理函数。
    """
    with st.chat_message("assistant"):
        st.markdown(WELCOME_TEXT)

        # 用 st.columns 让快捷提问按钮横向排列
        columns = st.columns(len(QUICK_QUESTIONS))
        for index, quick_question in enumerate(QUICK_QUESTIONS):
            with columns[index]:
                if st.button(
                    quick_question,
                    key=f"welcome_quick_{index}",
                    use_container_width=True,
                ):
                    # 不直接调用模型，而是交给下一次 rerun 统一处理
                    st.session_state.pending_question = quick_question
                    st.rerun()


# ---------------------------------------------------------------------------
# 7. 校验配置并加载知识库
# ---------------------------------------------------------------------------
if not API_KEY:
    st.error("未检测到 API Key，请检查项目目录下是否存在 .env 文件，并确认其中已填写 LLM_API_KEY。")
    st.stop()

try:
    knowledge_entries = load_knowledge(CSV_PATH)
except FileNotFoundError:
    st.error(f"找不到知识库文件：{CSV_PATH}。请确认它和 app.py 放在同一个文件夹下。")
    st.stop()
except UnicodeDecodeError:
    st.error("知识库文件编码无法识别，请确认 CSV 文件为 UTF-8 编码后重试。")
    st.stop()
except ValueError as exc:
    st.error(f"知识库内容格式有误：{exc}")
    st.stop()
except Exception as exc:  # 兜底，避免直接把 Python 报错堆栈展示给用户
    st.error(f"读取知识库时出现未知错误：{exc}")
    st.stop()

if not knowledge_entries:
    st.warning("知识库为空，暂时无法回答游戏问题，请先补充 CSV 内容。")
    st.stop()

# 拼成 System Prompt 使用的纯文本
knowledge_text = build_knowledge_text(knowledge_entries)


# ---------------------------------------------------------------------------
# 8. 侧边栏（只保留知识库状态、来源开关、清空对话）
# ---------------------------------------------------------------------------
# Streamlit 每次交互都会重新执行整个脚本，因此需要用 session_state 保存历史消息。
if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.header("知识库状态")
    st.success(f"已加载 {len(knowledge_entries)} 条知识")

    # 知识可溯源开关
    show_sources = st.toggle(
        "显示知识库检索详情",
        value=False,
        help="开启后，每条 AI 回答下方都会展示本次作为背景知识使用的 CSV 原文。",
    )

    st.divider()
    if st.button("清空对话", use_container_width=True):
        st.session_state.messages = []
        st.session_state.pending_question = None
        st.rerun()


# ---------------------------------------------------------------------------
# 9. 主聊天区
# ---------------------------------------------------------------------------
# 取出待处理问题：快捷按钮和 chat_input 都通过这个变量触发统一处理。
# 用 pop 取走后立即清空，避免页面刷新时重复调用大模型。
pending_question = st.session_state.pop("pending_question", None)

# 没有历史记录、也没有待处理问题时，展示欢迎语和快捷提问
if not st.session_state.messages and not pending_question:
    render_welcome()

# 渲染历史消息
for index, message in enumerate(st.session_state.messages):
    # 兼容旧消息：确保每条消息都有唯一 id，供反馈组件使用
    message.setdefault("id", f"legacy_{index}")

    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        # 只有 AI 回答才需要展示来源、转人工和反馈
        if message["role"] == "assistant":
            render_answer_extras(message, show_sources)

# 如果有待处理问题，统一调用处理函数（点击快捷按钮或手动输入都会走到这里）
if pending_question:
    handle_user_question(
        pending_question,
        knowledge_text,
        knowledge_entries,
        show_sources,
    )

# 底部手动输入框：用户按回车后，也写入 pending_question 并 rerun，
# 从而和快捷按钮复用同一个处理函数。
prompt = st.chat_input("请输入你的问题，例如：兑换码怎么用？")
if prompt and prompt.strip():
    st.session_state.pending_question = prompt.strip()
    st.rerun()

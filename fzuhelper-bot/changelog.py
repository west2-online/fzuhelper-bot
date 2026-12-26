import re

import httpx
import nonebot
from nonebot import get_plugin_config

from .config import Config

config = get_plugin_config(Config)


def format_git_log(release_body: str) -> str:
    git_log = "\n".join(release_body.strip().splitlines()[:-1]).strip()

    commits = [commit.strip() for commit in git_log.split("\n\n") if commit.strip()]

    return "\n\n".join(commits)


CHANGELOG_PROMPT = """
你是一个版本发布日志（Changelog）生成助手。将用户提供的 Git 提交历史严格按以下规则转换为中文更新日志，只输出更新日志本身，不要输出任何解释或多余内容。

【规则一：过滤无效信息】

删除以下内容：
- CI/CD 标记（如 [skip ci]、[build]、[no ci] 等）
- 所有 URL 链接及其附带说明文字
- Conventional Commits 前缀（如 feat:、fix:、build(deps):、chore: 等）

【规则二：翻译与统一格式】

- 将英文内容准确翻译为简练自然的中文；已是清晰中文的保留原意，仅做必要润色
- 严格基于原文，不要添加、推断或捏造未提及的信息
- 平台专属改动在句首加对应前缀（如 `Android：`、`iOS：`、`Harmony：`），通用改动不加前缀
- 必须原样保留 PR 编号（如 `(#520)`、`(#382)`），保持英文圆括号格式，不要删除、不要改成中文括号，也不要省略括号
- 所有版本号（包括依赖升级、SDK 升级等）统一使用 `v版本号` 格式（如 `v4.17.21`、`v57`、`v7.2.9`）；升级依赖或 SDK 时不写旧版本，统一写作 `升级 <包名> 至 v新版本`（不要改动 `#` 开头的 PR 编号）

【规则三：输出格式】

- 条目数量与输入完全一致，不得增加、合并或删减
- 按原始顺序输出
- 每条使用"数字. "开头（数字后跟英文句点和一个空格）
- 条目之间空一行

【示例】

输入：
1. add dark mode support (#382)
2. fix(android): resolve crash on startup https://github.com/xxx/xxx/issues/123
3. build(deps): bump lodash from 4.17.20 to 4.17.21 [skip ci]
4. chore: 优化构建速度 (#520)
5. feat(ios): support live activities
6. feat(harmony): 支持锁屏小组件
7. 升级到 Expo SDK 57 (#525)

输出：
1. 添加深色模式支持 (#382)

2. Android：修复启动时崩溃的问题

3. 升级 lodash 至 v4.17.21

4. 优化构建速度 (#520)

5. iOS：支持实时活动

6. Harmony：支持锁屏小组件

7. 升级 Expo SDK 至 v57 (#525)
"""


async def call_model_process_changelog(prompt):
    headers = {
        "Authorization": f"Bearer {config.ai_api_key}",
        "Content-Type": "application/json",
    }

    data = {
        "model": config.ai_model,
        "messages": [
            {"role": "system", "content": CHANGELOG_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
    }

    try:
        nonebot.logger.debug(
            f"AI 请求参数: model={config.ai_model}, url={config.ai_api_url}"
        )
        async with httpx.AsyncClient() as client:
            response = await client.post(
                config.ai_api_url, headers=headers, json=data, timeout=60.0
            )
            response.raise_for_status()

            result = response.json()
            content: str = result["choices"][0]["message"]["content"]
            return content.strip()
    except httpx.HTTPStatusError as e:
        nonebot.logger.error(
            f"AI 请求HTTP错误: {e.response.status_code}, {e.response.text[:300]}"
        )
        raise
    except Exception as e:
        nonebot.logger.error(f"AI 请求异常: {type(e).__name__}: {e!s}")
        raise


async def process_changelog(changelog: str) -> str:
    formatted = format_git_log(changelog)

    if not all([config.ai_api_url, config.ai_model, config.ai_api_key]):
        nonebot.logger.warning("AI 模型配置不完整，跳过AI处理更新日志!")
        return formatted

    nonebot.logger.info("开始调用 AI 模型处理更新日志...")
    try:
        formatted = await call_model_process_changelog(formatted)
        nonebot.logger.success("AI 处理成功")
    except Exception as e:  # noqa: BLE001
        nonebot.logger.error(
            f"调用 AI 模型失败，退回原始更新日志: {type(e).__name__}: {e}"
        )

    return re.sub(
        r"\(#(\d+)\)",
        f"([#\\1](https://github.com/{config.app_repo}/pull/\\1))",
        formatted,
    )

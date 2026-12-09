# S6 · 云端多用户自带 API Key（BYOK）与体验兜底改造计划

> **状态**：已存档待实施（当前云端先以管理员共享 Key + 2 个邀请名额小范围测试）  
> **目标**：让普通成员可在各自设置页安全配置自己的 DeepSeek / Tavily API Key，既能避免全站消耗管理员个人余额，又能按需为华为 ICT 评委或新用户保留低额度零门槛体验。

---

## 一、核心策略（双模式可切换）

管理员可在后台「云端后台管理」或 `.env` 中自由切换以下两种运营模式：

1. **模式 1：体验兜底 + 自带 Key（推荐比赛与内测期间使用）**
   - 成员**配置了自己的 Key**：请求优先走成员个人 Key，直接计费到对方账户，**不受全站每日次数上限限制**。
   - 成员**未配置自己的 Key**：自动回落到管理员配置的共享 Key，并受较低的每日体验额度约束（例如 `MEMBER_DAILY_CHAT_LIMIT=10`、`MEMBER_DAILY_WEB_LIMIT=5`）；超额后引导用户填入自己的 DeepSeek Key 即可继续畅用。
2. **模式 2：严格自带 Key（零成本运营）**
   - 关闭公用兜底开关（`ALLOW_SHARED_LLM_FALLBACK=false`）。
   - 普通成员必须先在「设置 → 我的模型与密钥」填入自己的 Key 才能发起 AI 对话与联网检索，彻底不消耗管理员余额。

---

## 二、数据层与加密存储设计

1. **新增用户密钥表 `AuthUserSecret`**（位于 `backend/app/models/auth_models.py`，由 `app.db` 启动时自动建表，支持平滑升级）：
   - `user_id`（主键，关联账号）
   - `deepseek_api_key_enc`（密文存储）
   - `deepseek_base_url`（可选，默认 `https://api.deepseek.com`）
   - `deepseek_model`（可选，默认 `deepseek-chat`）
   - `tavily_api_key_enc`（密文存储，可选）
   - `updated_at`
2. **对称加密与脱敏**：
   - 使用 `AUTH_SECRET_KEY` 派生的对称密钥（Fernet / AES-GCM）加密落库，**绝不明文存盘**；
   - 所有读取接口一律只返回 `mask_secret` 脱敏结果（如 `sk-****1234`）及 `configured: bool`。
3. **账号清理联动**：
   - 在 `backend/app/services/platform/auth_admin.py` 的 `delete_user()` 中同步删除对应 `AuthUserSecret` 记录。

---

## 三、后端密钥解析与配额隔离

1. **统一凭据解析器**：
   - 结合 `current_user_id()`（`backend/app/services/platform/auth_context.py`），在 `backend/app/llm.py`（`LLMClient` 及相关模型调用入口）与 Tavily 联网检索入口按顺序解析生效凭据：
     1. 当前登录用户自有密钥（若已配置）；
     2. 管理员全站共享密钥（仅当开启共享兜底或当前用户为 `admin` 时允许）。
   - 若两者均未配置，抛出清晰友好的中文提示（`请先在「设置 -> 我的模型与密钥」配置自己的 API Key`）。
2. **配额计费隔离**：
   - 在每日配额校验与扣减逻辑中判断本次请求是否命中**用户自有 Key**：
     - 命中自有 Key → **跳过公用每日限额拦截**（可单独统计为 `own_key_chat` 供展示，不限流）；
     - 命中共享兜底 Key → 正常计入每日限额。

---

## 四、API 接口与前端设置页改造

1. **后端路由拆分**（`backend/app/routers/system/system.py`）：
   - 保留管理员专属全站配置接口（`require_admin()`）：管理全站共享 Key 与 `ALLOW_SHARED_LLM_FALLBACK` 开关。
   - 新增成员个人密钥接口：
     - `GET /api/system/my-llm-config`：查看个人 Key 脱敏状态及当前生效来源（`personal` / `shared` / `none`）。
     - `PUT /api/system/my-llm-config`：保存/更新个人 DeepSeek Key、Base URL、模型名及可选 Tavily Key。
     - `DELETE /api/system/my-llm-config`：清空个人密钥，恢复按站点策略运行。
     - `POST /api/system/my-llm-config/test`：连通性测试（快速验证 Key 是否有效）。
2. **前端页面更新**（`SettingsPage`）：
   - 普通成员登录「设置」页后展示 **「我的模型与密钥」** 卡片：
     - 顶部状态徽章清晰标明当前生效模式：**「当前使用：个人密钥（不限次）」** 或 **「当前使用：站点体验额度（今日剩余 X/Y 次）」**；
     - 支持独立填写、一键测试连通性、清空个人 Key，不干扰管理员后台页签。

---

## 五、本地验证与云端热更新上线步骤

1. **本地测试与门禁**：
   - 补充单测覆盖：密钥加密往返、个人 Key 优先于共享 Key、关闭兜底拦截无 Key 成员、多用户间严格隔离、删除用户同步清理密钥；
   - 运行 `scripts/quality_gate.py --fast` 与前端 `npx tsc --noEmit && npm run build`。
2. **打包并热更新到云服务器（`8.153.183.57`）**：
   - 本地执行 `python scripts/pack_cloud_release.py` 生成新的 `dist/cloud-release/MindNook-cloud-src.tar.gz`；
   - 通过阿里云 Workbench 将新包上传覆盖至 `/opt/mindnook/MindNook-cloud-src.tar.gz`；
   - 服务器执行一行热更新（先自动备份，再解压重构，已有用户数据与 `.env` 零丢失）：
     ```bash
     cd /opt/mindnook && ./scripts/backup_cloud.sh && tar -xzf MindNook-cloud-src.tar.gz -C /opt/mindnook/ && docker compose up -d --build
     ```

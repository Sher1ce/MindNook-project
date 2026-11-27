# MindNook 云端部署与运维指南

> **目标环境**：阿里云 ECS（`ecs.e-c1m1.large` / 2C2G + 4 GiB Swap / Ubuntu 22.04 / Docker + Caddy）
> **正式域名**：`https://mindnook.cn`

---

## 一、本地就绪检查

1. 确认已构建纯净桌面端安装包：`dist/downloads/MindNook-Windows-Desktop.zip`
2. 确认本地单机测试版仍可用：`dist/AI-learner-本地测试版/AI-learner.exe --smoke-test`

---

## 二、首次上传部署到阿里云 ECS（备案完成后）

在本地开发机执行一键打包（自动排除 `.venv`、`node_modules`、`data`、`.env`、`dist`）：

```bash
python scripts/pack_cloud_release.py
```

随后将 `dist/cloud-release/MindNook-cloud-src.tar.gz` 与 `dist/downloads/MindNook-Windows-Desktop.zip` 上传至服务器 `/opt/mindnook`：

```bash
# 服务器初始化（注意 /opt/mindnook/data 需归属 UID 1000，供容器内非 root 用户 mindnook 读写）
mkdir -p /opt/mindnook/downloads /opt/mindnook/data /opt/mindnook/backups
chown -R 1000:1000 /opt/mindnook/data
```

1. 解压源码包至 `/opt/mindnook/`：`tar -xzf MindNook-cloud-src.tar.gz -C /opt/mindnook/`
2. 将 `MindNook-Windows-Desktop.zip` 放到 `/opt/mindnook/downloads/MindNook-Windows-Desktop.zip`
3. 在 `/opt/mindnook/` 下基于模板创建正式配置并设置强口令。后端会拦截未替换的 `CHANGE_ME_*` 占位值。Compose 通过 `env_file` 将 `.env` 加载为进程环境变量。后台保存的模型与密钥配置写入 `/app/data/runtime.env`，重启后其中受管理的配置项优先于进程环境变量。
   ```bash
   cp .env.cloud.example .env
   chmod 600 .env
   ```
   填写 `.env` 中的 `AUTH_SECRET_KEY`、`TASK_TOKEN_SECRET`、`ADMIN_PASSWORD`、`DEEPSEEK_API_KEY`（也可以先留空后在管理后台填）。
   - `INITIAL_INVITE_CODE` 默认留空。需要初始邀请码时可手动填写，或登录管理后台创建邀请码。
   - 若域名备案尚在审核、仅临时用 IP 测试 HTTP，可暂时设置 `SITE_ADDRESS=:80` 与 `AUTH_COOKIE_SECURE=false`；
   - **正式上线（强烈推荐）**：域名备案通过并 A 解析指向服务器 IP 后，设 `SITE_ADDRESS=mindnook.cn` 与 `AUTH_COOKIE_SECURE=true`，Caddy 会自动申请并续期 Let's Encrypt HTTPS 证书。
4. 构建并启动服务：
   ```bash
   cd /opt/mindnook
   docker compose up -d --build
   docker compose logs -f caddy app
   ```
5. 配置每日凌晨 4:00 自动热备份（写入服务器 crontab）：
   ```bash
   chmod +x /opt/mindnook/scripts/backup_cloud.sh
   (crontab -l 2>/dev/null; echo "0 4 * * * /opt/mindnook/scripts/backup_cloud.sh >> /opt/mindnook/backups/cron.log 2>&1") | crontab -
   ```

---

## 三、老师 / 同学使用方式

- **网页端**：直接访问 `https://mindnook.cn`，点击「邀请码注册」输入管理员发放的邀请码即可注册，账号数据、上传资料、学习工作区与对话历史各自完全隔离。
- **纯净桌面端**：在登录页点击「下载桌面端」（或访问 `https://mindnook.cn/downloads/MindNook-Windows-Desktop.zip`），下载解压后双击 `MindNook.exe` 即可直连云端服务器；安装包不含任何个人资料、数据库或 API 密钥。
- **后台运维**：管理员登录后进入「设置 -> 云端后台管理」，可查看系统资源统计、签发/停用邀请码、调整成员每日额度、重置成员密码、停用/删除账号以及导出整库备份。应急命令行可执行：
  ```bash
  docker compose exec app python scripts/manage_cloud_users.py list-users
  docker compose exec app python scripts/manage_cloud_users.py create-invite --label "内测批" --max-uses 10
  ```

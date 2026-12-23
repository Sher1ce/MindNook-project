import type { AdminTab } from "../AdminCloudPanel";

export type PersonalTab =
  | "account"
  | "security"
  | "quota"
  | "appearance"
  | "quotes"
  | "llm"
  | "vision"
  | "learning"
  | "assistant"
  | "data"
  | "status";

export type SettingsTab = PersonalTab | AdminTab;

export type SettingsGroupId = "account" | "experience" | "models" | "learning" | "admin";

export interface SettingsSectionItem {
  id: SettingsTab;
  label: string;
  desc: string;
  keywords: string;
  group: SettingsGroupId;
  groupLabel: string;
}

export function isAdminTab(tab: SettingsTab): tab is AdminTab {
  return tab === "overview" || tab === "members" || tab === "invites" || tab === "feedback";
}

export function buildSettingsSections({
  authEnabled,
  isAdmin,
}: {
  authEnabled: boolean;
  isAdmin: boolean;
}): SettingsSectionItem[] {
  const canManageSite = authEnabled && isAdmin;
  const list: SettingsSectionItem[] = [];

  if (authEnabled) {
    list.push(
      {
        id: "account",
        label: "账号与头像",
        desc: "头像、昵称与登录身份",
        keywords: "avatar profile 头像 账号 昵称 退出登录",
        group: "account",
        groupLabel: "个人账号",
      },
      {
        id: "security",
        label: "安全与密码",
        desc: "修改当前账号登录密码",
        keywords: "password security 密码 安全",
        group: "account",
        groupLabel: "个人账号",
      },
      {
        id: "quota",
        label: "用量与配额",
        desc: "今日 AI 对话与联网额度",
        keywords: "quota usage 配额 用量 额度",
        group: "account",
        groupLabel: "个人账号",
      },
    );
  }

  list.push(
    {
      id: "appearance",
      label: "外观皮肤",
      desc: "纸墨 / 夜幕主题与启动偏好",
      keywords: "theme skin dark light startup resume 皮肤 外观 主题 夜幕 纸墨 启动 续接",
      group: "experience",
      groupLabel: "外观与体验",
    },
    {
      id: "quotes",
      label: "每日名言",
      desc: "首页问候区名言与偏好",
      keywords: "quote 名言 每日 首页",
      group: "experience",
      groupLabel: "外观与体验",
    },
    {
      id: "llm",
      label: "语言模型",
      desc: "API Key、接口与模型选择",
      keywords: "llm model api key deepseek openai 模型 密钥",
      group: "models",
      groupLabel: "模型与能力",
    },
    {
      id: "vision",
      label: "识图与联网",
      desc: "多模态识图与 Tavily 搜索",
      keywords: "vision ocr tavily search 识图 联网 搜索",
      group: "models",
      groupLabel: "模型与能力",
    },
    {
      id: "learning",
      label: "学习档案",
      desc: "目标、水平与讲解偏好",
      keywords: "learning profile 学习 档案 目标 偏好",
      group: "learning",
      groupLabel: "学习与数据",
    },
    {
      id: "assistant",
      label: "AI 主动提醒",
      desc: "首页学习提醒与待处理卡片",
      keywords: "assistant hints 提醒 主动",
      group: "learning",
      groupLabel: "学习与数据",
    },
  );

  if (!authEnabled || isAdmin) {
    list.push({
      id: "data",
      label: "备份与恢复",
      desc: "全站数据导出与备份恢复",
      keywords: "backup export import data 备份 导出 恢复 数据",
      group: "learning",
      groupLabel: "学习与数据",
    });
  }

  list.push({
    id: "status",
    label: "服务状态",
    desc: "模型、检索与后端运行状态",
    keywords: "health status 服务 状态 检索 版本",
    group: "learning",
    groupLabel: "学习与数据",
  });

  if (canManageSite) {
    list.push(
      {
        id: "overview",
        label: "概览",
        desc: "账号、邀请与资源摘要",
        keywords: "admin overview 概览 站点",
        group: "admin",
        groupLabel: "站点管理",
      },
      {
        id: "members",
        label: "成员",
        desc: "配额、角色与账号状态",
        keywords: "members users 成员 用户",
        group: "admin",
        groupLabel: "站点管理",
      },
      {
        id: "invites",
        label: "邀请码",
        desc: "查看、签发与停用",
        keywords: "invites 邀请码",
        group: "admin",
        groupLabel: "站点管理",
      },
      {
        id: "feedback",
        label: "反馈",
        desc: "用户反馈与处理状态",
        keywords: "feedback 反馈",
        group: "admin",
        groupLabel: "站点管理",
      },
    );
  }

  return list;
}

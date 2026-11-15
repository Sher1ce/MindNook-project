# 无资料课程启动流程（A+C）规格

## 目标
没有电子教材的课程（如"结构化程序设计"），从**目录照片/教学 PPT** 起步，逐步建立本地教材。

## 流程
1. 新建课程（可无资料）→ 上传目录照片或 PPT（复用 OCR/导入管线）
2. 生成**章节树**：章节 → 小节（走现有分类/课程结构），每章状态标 `outline_only`（待补资料）
3. 每章可生成**AI 草稿讲义**（`source=generated`）：
   - 明确标注"未基于原教材，供校对"
   - 含学习目标 / 关键概念 / 典型题型 / 自测题
4. 用户确认/编辑草稿 → **入库为正式资料**（`source=confirmed`），之后讲解/出题基于它
5. 掌握度：
   - 基于 `generated` 内容的作答 → 证据标 `draft_source`，**不计入六档正式档位**
   - 基于 `confirmed` 内容的作答 → 正常计证据

## API（草稿）
- `POST /api/courses/outline`（上传目录图/PPT → 章节树）
- `POST /api/courses/{id}/lessons/{lesson_id}/draft`（生成草稿讲义）
- `POST /api/courses/{id}/lessons/{lesson_id}/confirm`（确认入库）
- `GET  /api/courses/{id}/outline`（状态：outline_only / drafted / confirmed）

## 验收
1) 上传目录照片 → 生成章节树且标注待补资料
2) 任一章节可生成草稿讲义（标注 generated）
3) 草稿确认后进入资料库并可讲解/出题
4) 草稿内容作答不影响正式掌握度档位
5) 门禁 PASS

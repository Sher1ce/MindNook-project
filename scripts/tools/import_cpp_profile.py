"""导入《结构化程序设计（C++）》学情档案（用户提供，真实数据）。

幂等：文档按标题跳过、知识点按名称跳过；状态用直接更新（API 尚未开放手动设置）。
用法：.venv/Scripts/python.exe scripts/tools/import_cpp_profile.py
"""
from __future__ import annotations

import sys

import httpx

BASE = "http://127.0.0.1:8000/api"
SUBJECT_NAME = "结构化程序设计"

PROFILE = """# 结构化程序设计（C++）· 学情档案

## 学习概况
- 课程：学校《结构化程序设计（C++）》；觉得网课效率低，主要靠题库 + 写代码 + AI 问答
- 环境：VS Code、Dev-C++（TDM-GCC 4.9.2）、w64devkit（GCC 16.2.0）、机房 MSVC；曾遇火绒拦截 exe
- 已学：基础语法（类型/进制/运算符/流程控制/iomanip）、数组与 string、函数（重载/默认参数/值传递/引用传递）、指针（数组退化/多级指针）、new/delete、vector、class 初步（访问权限/构造/初始化列表/析构）
- 目标：期末满绩点保研（电子科技大学）；已暂停 C++ OOP，下学期转 Python OOP
- 每周可用时间：未体现

## 知识点掌握（自评五级）
详见下方知识点清单；未接触项：拷贝构造与赋值、继承、虚函数与多态、模板、迭代器、文件 IO、异常。

## 卡点与典型错误
1. 未初始化变量：`int maxVal;` 直接比较，输出垃圾值；`sum` 未初始化导致结果巨大
2. 数组越界：习惯写 `i <= size`，访问 `arr[size]`
3. 死循环与手误：`i++` 写成 `n++`；`while(...);` 多加分号
4. I/O 格式化混乱：`setprecision`（有效数字 vs 小数位）、`setw` 只生效一次、`setfill`/`setiosflags` 状态复位不熟
5. 赋值与比较混淆：读代码时分不清 `=` 与 `==`
6. 拼写与格式：漏 `main` 结束大括号、忘 `using namespace std;` 分号、`scanf` 拼成 `scanfs`

## 学习偏好（本学科）
- 先给代码/错题 → 再分析底层原理；喜欢找 Bug、推演结果
- 极度喜欢类比（水桶、钟表、复印件、门牌号）、内存图逐行解释、先给错误代码再修正
- 反感长篇理论；喜欢先自己写再对照答案（明确要求"不要直接给我答案"）
- 喜欢高效直接沟通；遇到题库/编译器玄学问题喜欢一起吐槽

## 教这个学生的可执行结论
1. 少讲理论多上代码：先给有陷阱的片段让他推演/找 Bug，再讲原理
2. 多用类比：门牌号、复印件、起外号、钟表溢出
3. 坚持先错后对：可故意给有 Bug 的代码让他挑错
4. 强调防御性编程：检查变量初始化与循环边界
5. 底层概念拆到二进制/内存层面讲（补码、溢出、格式化控制符）
6. 尊重先写后评：给骨架与提示，不给标准答案
7. 当前阶段侧重应试：总结口诀、抓出题人陷阱
8. 暂避 OOP 进阶：集中巩固指针/函数/数组/底层
9. 语言简练、直击痛点
10. 保持互动：遇到题库/编译器问题一起吐槽
"""

TERMS = """# C++ 易混术语表

| 术语 A | 术语 B | 区别一句话 |
|---|---|---|
| 指针 | 引用 | 指针是存地址的变量（可变为空）；引用是别名（必须初始化、不可改绑） |
| ++a（前置） | a++（后置） | 前置返回变量本身（左值）；后置返回临时副本（右值） |
| 值传递 | 引用传递 | 值传递传复印件（改不到外面）；引用传外号（直接改原变量） |
| struct | class | 默认访问权限不同：struct 默认 public，class 默认 private |
| float | double | float 4 字节约 6~7 位有效；double 8 字节约 15~16 位 |
| 栈 Stack | 堆 Heap | 栈自动分配释放（局部变量）；堆手动 new/delete |
| setprecision | fixed + setprecision | 单独用控制总有效数字；配合 fixed 控制小数位数 |
| = | == | 赋值 vs 相等比较；条件里写错是经典 bug |
| new/delete | malloc/free | new 构造对象并返回类型指针；malloc 只分配原始内存 |
"""

SAMPLES = """# C++ 用户认可的讲解样例

## 样例一：左值与右值
问题：++a = 0 可以执行，为什么 a++ = 0 会报错？
回答：++a（前置）返回 a 本人（本尊），可以赋值；a++（后置）返回一张临时照片（替身），对照片喊"变成 0"，编译器拒绝。
为什么好：本尊/替身类比讲透左值（可取地址可修改）与右值（临时不可改）。

## 样例二：引用传参
问题：minMax 里的 minVal/maxVal 怎么把值带回 main？
回答：值传递 int a 是复印件，改不到外面；引用传递 int &a 是给外面变量起外号，改外号本人跟着变。
为什么好：复印件/外号类比化解指针与引用的逻辑断层。

## 样例三：无符号数与补码
问题：为什么 -1 赋给 unsigned short 变成 65535？
回答：想象容量 65536 的钟表，-1 是退一步，落在 65535 刻度；内存全是 1，只是你看它的"眼神（类型）"变了。
为什么好：钟表/水桶物理模型把模运算、溢出、补码变具象。
"""

KNOWLEDGE = [
    ("变量与类型", "熟练掌握", 5, "彻底搞懂原补码与有符号/无符号溢出截断（-1 与 65535 同为 ffff）"),
    ("运算符", "熟练掌握", 5, "理解自增自减左值/右值、&& 与 || 短路求值"),
    ("流程控制", "熟练掌握", 4, "能推演嵌套 if-else、switch 穿透、避免死循环"),
    ("数组与字符串", "基本掌握", 4, "下标从 0；踩过越界；会用 string 的 find/substr"),
    ("函数与参数传递", "基本掌握", 4, "会引用传参；理解形参数组退化为指针"),
    ("指针", "基本掌握", 5, "理解门牌号概念；能指针传参、遍历数组、多级指针"),
    ("引用", "基本掌握", 4, "理解引用传参、绑定不可更改（r=b 是赋值给原变量）"),
    ("结构体", "初步理解", 3, "知道 struct 与 class 仅默认访问权限不同"),
    ("类与对象", "初步理解", 3, "能写基础 class（public+成员函数），了解封装"),
    ("构造/析构", "初步理解", 3, "会构造函数与初始化列表，知道析构作用；近期未复习"),
    ("拷贝构造与赋值", "未接触", 4, "记录中未体现"),
    ("继承", "未接触", 4, "计划下学期转 Python OOP，暂不深入"),
    ("虚函数与多态", "未接触", 4, "暂不深入"),
    ("模板", "未接触", 3, "记录中未体现"),
    ("STL 容器", "初步理解", 4, "仅用 vector 替代动态数组，未深入"),
    ("迭代器", "未接触", 3, "记录中未体现"),
    ("文件 IO", "未接触", 3, "记录中未体现"),
    ("异常", "未接触", 3, "记录中未体现"),
    ("内存管理", "基本掌握", 5, "会 new int[n] 配 delete[]；踩过内存泄漏与野指针；知道栈/堆区别"),
]


def main() -> int:
    c = httpx.Client(timeout=120)
    subjects = c.get(f"{BASE}/subjects").json()
    subject = next((s for s in subjects if s["name"] == SUBJECT_NAME), None)
    if subject is None:
        subject = c.post(f"{BASE}/subjects", json={"name": SUBJECT_NAME, "description": "结构化程序设计（C++）"}).json()
        print("创建学科:", SUBJECT_NAME)
    sid = subject["id"]
    print("学科:", subject["name"], sid[:8])

    docs = {d["title"]: d for d in c.get(f"{BASE}/documents").json()}
    for title, text, tags in (
        ("C++·学情档案", PROFILE, ["学情档案", "C++", "结构化程序设计"]),
        ("C++·易混术语表", TERMS, ["术语表", "C++"]),
        ("C++·黄金讲解样例", SAMPLES, ["黄金样例", "C++"]),
    ):
        if title in docs:
            print("跳过文档:", title)
            continue
        r = c.post(f"{BASE}/documents/text", json={"title": title, "text": text,
                                                   "subject_id": sid, "tags": tags})
        print("文档:", title, r.status_code, r.json().get("status") if r.status_code == 200 else r.text[:100])

    kps = {k["name"]: k for k in c.get(f"{BASE}/knowledge-points").json()}
    created, updated = 0, 0
    # 直接写库设置自评状态（API 尚未开放手动设置）
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "backend"))
    from app.db import SessionLocal
    from app.models import KnowledgePoint
    from sqlalchemy import select

    db = SessionLocal()
    try:
        for name, status, importance, evidence in KNOWLEDGE:
            if name not in kps:
                r = c.post(f"{BASE}/knowledge-points", json={"name": name,
                                                             "summary": f"{status}：{evidence}",
                                                             "detail": evidence, "importance": importance,
                                                             "subject_id": sid})
                if r.status_code == 200:
                    created += 1
            kp = db.scalar(select(KnowledgePoint).where(KnowledgePoint.name == name,
                                                        KnowledgePoint.subject_id == sid))
            if kp is not None:
                kp.understanding_status = status
                kp.summary = f"{status}：{evidence}"
                updated += 1
        db.commit()
    finally:
        db.close()
    print(f"新增知识点 {created}，更新状态 {updated}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

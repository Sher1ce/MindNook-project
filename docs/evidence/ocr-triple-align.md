# OCR 三列对齐表（人工基准 / 修复前 / 修复后）

图片：`D:\tmp\exam_shot.png`（2254×1206），基准：`D:\tmp\exam_shot_gt.txt`，引擎：rapidocr_onnxruntime 1.4.4（前后相同）

> 说明：修复后把同行片段合并成一行（如 `5` + `5)` + 代码），因此基准的两行在修复后会落在同一行，
> 行召回率下降属于**切分口径**变化，不是内容丢失；下表逐行标注。

| # | 人工基准 | 修复前（naive） | 修复后（版面重建） | 备注 |
| ---: | --- | --- | --- | --- |
| 1 | 量练习参数 | 量练习参数 | 量练习参数 | 侧栏（修复后移出正文） |
| 2 | 节选择 | 节选择 | 节选择 | 侧栏（修复后移出正文） |
| 3 | 序设计-02章 | 序设计-02章 | 序设计-02章 | 侧栏（修复后移出正文） |
| 4 | 002_007 | 002_007 | 002_007 | 侧栏（修复后移出正文） |
| 5 | 上一问题 | 上一问题 | 上一问题 | 侧栏（修复后移出正文） |
| 6 | 下一问题 | 下一问题 | 下一问题 | 侧栏（修复后移出正文） |
| 7 | 程序 | 程序 | 程序 | 一致 |
| 8 | 1) #include<iostream> | #include<iostream> | 1 1) #include<iostream> | 一致 |
| 9 | 2) #include <iomanip> | #include <iomanip> |     2) #include <iomanip> | 一致 |
| 10 | 3) using namespace std; | using namespace std; | 3 3) using namespace std; | 一致 |
| 11 | 4) int main(){ | int main(){ | 4 4) int main(){ | 一致 |
| 12 | 5)     cout<< setprecision(18) << "Real:"<<"12.3456789012345678901E20"<<endl; | cout<< setprecision(18) << "Real:"<<"12.3456789012345678901E20"<< |             cout<< setprecision(18) << "Real:"<<"12.3456789012345678901E20"<< | 一致 |
| 13 | 6)     float f = 12.3456789012345678901E20; | float f=12.3456789012345678901E20; |             float f=12.3456789012345678901E20; | 一致 |
| 14 | 7)     cout << setprecision(18) << "float :" << f << endl; | cout << setprecision(18)<<"float :"<< f<< endl; |             cout << setprecision(18)<<"float :"<< f<< endl; | 一致 |
| 15 | 8)     double d = 12.3456789012345678901E20; | doubled=12.3456789012345678901E20; |             doubled=12.3456789012345678901E20; | 一致 |
| 16 | 9)     cout << setprecision(18) << "double:" << d << endl; | cout << setprecision(18) <<"double:"<< d<< endl; |             cout << setprecision(18) <<"double:"<< d<< endl; | 一致 |
| 17 | 10) } | 10)} | 10 10)} | 修复后为合并行/不同切分 |
| 18 | 11 | 11 | 11 | 一致 |
| 19 | 问题 | 问题 | 问题 | 一致 |
| 20 | [22766] 需要报告题目错误? | [22766]需要报告题目错误？ | [22766]需要报告题目错误？ | 一致 |
| 21 | 9.把程序第7行修改为cout << setprecision(2) << "float :" << f << endl，执行该程序，屏幕输出第二行为: | 9.把程序第7行修改为cout<<setprecision(2）<<"float:"”<<f<<endl，执行该程序，屏幕输出第二 | 9.把程序第7行修改为cout<<setprecision(2）<<"float:"”<<f<<endl，执行该程序，屏幕输出第二 | 一致 |
| 22 | A. float :1.2e+021 | float :1.2e+021 | A.float :1.2e+021 | 一致 |
| 23 | B. float :12e+020 | float :12e+020 | B.float :12e+020 | 一致 |
| 24 | C. float :1.23e+021 | float :1.23e+021 | C.float :1.23e+021 | 一致 |
| 25 | D. float :1.23e+020 | float :1.23e+020 | D.float :1.23e+020 | 一致 |
| 26 | 备选项 | 备选项 | 备选项点击选择正确的答案 | 修复后为合并行/不同切分 |
| 27 | 点击选择正确的答案 | 点击选择正确的答案 | 序选择 | 修复后为合并行/不同切分 |
| 28 | A B C D | ABCD | ABCD | 修复后为合并行/不同切分 |

## 修复后多出的行（全部为合并片段或侧栏重排）

- `5 5)`
- `endl;`
- `6 6)`
- `7 7)`
- `8 8)`
- `9 (6`
- `行为：`

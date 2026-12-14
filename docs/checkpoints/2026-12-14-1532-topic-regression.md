# 主题建课回归

在 study-agent 根目录按本批文件清单运行 scripts/verify_gate.py。重点复查 tests/test_course_outline_coverage.py 和 tests/test_course_v4_generation.py 的临时 HTTP 服务用例。
测试使用隔离库和模拟模型。未提交、未部署。若模型忽略超时或写入被阻塞，总期限仍会返回 504，应以原请求编号重试。

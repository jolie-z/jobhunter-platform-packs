## 变更说明

<!-- 改了什么平台包 / 契约 / lint / 文档 -->

## 自检清单

- [ ] `python3 scripts/lint_packs.py --check-index` 通过
- [ ] `python3 -m unittest discover -s tests -v` 通过
- [ ] 包内无账号 / 昵称 / 手机号 / 邮箱 / Cookie 值 / Token / 密钥 / 岗位原文
- [ ] 未引导破解验证码、滑块打码、逆向签名、伪造 Cookie 或绕过登录墙
- [ ] 仅访问 `target_domains` 声明的域名；helper 无越界文件读写
- [ ] 遵守 3~8s / 10~30s 节律与熔断口径
- [ ] 更新了 `version` 与 `last_verified_at`（改版/更新时）
- [ ] 至少一次真实跑通验证（说明平台、日期、结果）

## 验证记录

<!-- 例如：2026-12-28 鱼泡直聘 skill+helper 实跑：list 15 / details 6 / helper kept 6 / ingest 新增 3 拒绝 0 -->

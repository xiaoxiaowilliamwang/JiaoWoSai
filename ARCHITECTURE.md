# 架构

## 运行关系

React + TypeScript + Vite 提供浏览器界面与路由。FastAPI 提供带 Bearer 身份认证的 JSON API；SQLAlchemy 2 管理 SQLite 或 PostgreSQL。APScheduler 单进程调度报名提醒和启用来源的采集。浏览器不持有数据库或外部模型凭证。

```mermaid
flowchart LR
  UI[Web 工作台] --> API[FastAPI]
  API --> AUTH[身份与权限]
  API --> DB[(SQL 数据库)]
  API --> RECO[推荐与队友匹配]
  RECO --> DB
  RECO --> MODEL[可选模型服务]
  SCHED[定时任务] --> INGEST[数据采集]
  INGEST --> RAW[原始内容与提取]
  RAW --> REVIEW[人工审核]
  REVIEW --> DB
  API --> RAW
  API --> MODEL
```

## 源码分层

- frontend/src/main.tsx 负责路由、会话和工作台。登录页为 /login，竞赛助手为 /assistant。
- frontend/src/Bulletin.tsx 提供首页 / 和收藏页 /saved，负责本地筛选、排序、原文跳转和游客收藏。进入页面、恢复标签页可见性及可见状态下每五分钟从站内数据库读取公告，不触发付费采集。
- frontend/src/SourceManager.tsx 提供管理员数据源表单、手动同步、自动开关和各来源最近一次任务结果。
- frontend/src/style.css：设计 tokens、组件、响应式布局、浅深主题。
- backend/app/db.py：关系模型和会话。
- backend/app/security.py：scrypt 密码散列、签名有时效的访问令牌、管理员权限。
- backend/app/main.py：服务和业务流程，管理端路由与调度。
- backend/app/ai.py：模型提供方、信息提取、数据源适配、规则与可选向量推荐。
- backend/app/wechat.py：次幂数据鉴权、公众号身份查询、文章列表与正文读取、原文链接规范化。正文接口要求转换长链接时，通过次幂数据短链转换接口后重试。
- backend/app/bulletin.py 实现 GET /api/wechat/competitions 的公开数据投影。只展示已发布、非演示、具有合法微信原文链接的赛事。按比赛去重，兼容主链接为校方网站的合并记录，按发文日期选择默认原文。原始资料、来源配置、用户行为、失败详情不在公开响应内。GET /api/me/saved-competitions 只返回当前登录账号的收藏 ID。
- backend/app/seed.py：演示数据及经核验的历史公告。
- backend/tests/test_workflows.py、test_bulletin.py 和 test_collection.py 覆盖业务流程、公开接口、采集调度、审核权限、日期和异常数据。

## 主要数据模型

| 领域 | 表 |
| --- | --- |
| 身份 | users, user_profiles（技能、兴趣和经历以 JSON 保存）, user_blocks, contact_shares |
| 赛事 | competitions, competition_sources, competition_updates, favorites, follows, calendar_events |
| 采集 | data_sources, ingestion_jobs, raw_documents（提取结果、证据、状态） |
| 组队 | teams（招募内容）, team_members, team_applications（申请及邀请） |
| 沟通 | messages（双向参与者）, notifications |
| 推荐 | user_behaviors, recommendation_logs, match_records |
| 运营 | audit_logs, reports |

竞赛与队伍主键是数值 ID。队伍成员、申请/邀请、收藏与关注由数据库唯一约束保护。接受组队时 SQLite 使用立即写事务，PostgreSQL 获取目标队伍行锁；人数校验和插入成员在同一事务内完成。所有读写使用服务端身份；学生不能修改他人名片、关闭他人队伍或处理无权限请求。

## 推荐方式

赛事大厅的自然语言检索独立于聊天助手，解析类别、人数、报名状态和截止时间，先与显式筛选条件共同限制真实赛事，再依据命中主题、标签和可选语义向量排序。未配置外部模型时使用本地理解模式，结果保留匹配理由与演示标记。

赛事先过滤已截止、缺少截止日期和明确学校资格不符合的记录。标签匹配和行为权重计算分数；浏览、收藏、日历、申请、明确不感兴趣影响后续打分。可配置向量提供方支持计算文本语义相似度，未配置则使用标签反馈路径。分数并非官方评价。

队伍先按公开寻队、成员排除、学校限制以及屏蔽关系筛选，以技能 30%、互补 25%、目标 15%、时间 15%、兴趣 10%、经验 5% 估算。

## 数据治理与安全

- 真实来源与演示数据独立标识，无法验证的字段置空。公众号采集单进程互斥，按来源独立提交，单个来源异常时回滚并记录不含凭据的错误。使用一个调度实例，避免多进程重复调用。
- 只有允许的结构化字段可以来自模型。合并需要管理员显式选择或验证原始文档归属的重新提取记录。未审核更新不覆盖现有公告。
- 原始采集内容作为非可信数据，仅进入结构化解析，不执行其中指令；管理员必须确认后才发布。
- 网页采集仅访问白名单内的公开 HTTPS 主机，遵守 robots.txt。公众号通过次幂数据 API 获取公开文章，凭证保留在后端。按来源限制定时采集频次，原文链接用于抓取前去重和审核溯源。
- API 权限检查、请求输入限制、带盐密码散列、参数化查询、React 文本转义。私信只返回参与者记录；联系信息在双方同意前不公开。
- 生产需使用 HTTPS、强 APP_SECRET、独立生产库、反向代理限流、访问日志脱敏、数据保留审计、部署密钥管理。默认开发服务器只监听回环地址。
- 第一版没有数据库迁移框架或 Supabase RLS；生产直连数据库需隔离浏览器访问并经过审计。JSON 字段后续可按查询负载规范化及建立 pgvector 索引。

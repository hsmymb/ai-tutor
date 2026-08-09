# AI智控安全边界加固设计

日期：2026-08-09  
状态：书面规格已批准，等待实施

目标版本：v1.1

实施前安全自审勘误：AES 无 `MsgId` 消息的去重载荷采用 `msg_signature` 实际绑定的 `Encrypt` 文本，避免仅修改外层 XML 即绕过去重；见 6.2。

## 1. 背景

LangGraph Agent Core 重构已经统一了 FastAPI、微信公众号和微信小程序的问答链路，但安全审计发现三条边界尚未真正建立：

1. 管理员登录和小程序登录签发的 JWT 都只有 `sub`，资料、审核、分析和导出接口只校验“存在有效 JWT”。正常学生 token 因而可以调用教师接口。
2. 微信公众号只有 GET 接入校验签名，POST 明文消息未校验 `signature`，AES 消息也未校验 `msg_signature`。攻击者可以伪造 OpenID、触发模型调用或读取待取答案。
3. LangGraph checkpoint 和会话摘要只按客户端提供的 `thread_id` 建索引。不同用户提交相同 thread ID 时会共享对话状态。

审计还发现两个关联问题：带错误 Bearer Token 的问答请求会静默退化成匿名请求；应用级异常处理会把 `str(exc)` 原样返回客户端。

本设计集中修复身份、渠道和会话三条安全边界。容器部署、CI、客户端契约和语义引用核验进入后续独立里程碑，避免把当前安全修复扩成不可审查的大改动。

## 2. 目标

- 学生、管理员和匿名主体具有明确、不可混淆的身份类型。
- 教师管理能力只允许 `admin` 角色访问。
- 学生只能修改属于自己的问题反馈。
- 微信 POST 消息必须先通过签名和时间新鲜度校验，才允许解析业务身份或产生副作用。
- 已认证微信消息的重放不能再次触发 Agent、反馈或待取答案消费。
- 对外 thread ID 保持兼容，内部 checkpoint、摘要和 telemetry 线程键必须按用户隔离。
- 无效认证信息不得静默降级；未知异常不得向客户端泄漏内部路径、密钥、供应商响应或堆栈信息。
- 保留无外部 API Key 的本地演示模式和现有主要 JSON/XML 响应字段。

## 3. 非目标

- 本里程碑不修复 Docker/Compose/Nginx 部署链，也不新增 GitHub Actions。
- 本里程碑不实现引用语义蕴含评测、模型 token 预算或可中断异步模型调用。
- 本里程碑不引入 OAuth 服务、外部身份平台、Redis 或新的数据库。
- 本里程碑不承诺跨 Gunicorn worker 的同线程请求全局串行化；它只保证不同用户绝不共享同一内部线程命名空间。分布式并发控制单独设计。
- 本里程碑不移除请求体中的旧 `user_id` 字段；该字段仅失去作为安全身份来源的作用。

## 4. 安全不变量

实现完成后，下列规则必须始终成立：

1. 只有 `role=admin` 且 `token_use=access` 的 JWT 可以调用教师管理接口。
2. `role=student`、`role=legacy`、`role=anonymous` 或缺少角色的 token 均不能获得管理员权限。
3. 请求携带任何 Bearer Token 时，该 token 必须验证成功；失败返回 401，不能回退到匿名身份。
4. 未携带 Bearer Token 的 `/api/v1/ask` 请求由服务端签名匿名会话确定主体，不能信任请求体 `user_id`。
5. 微信消息在签名校验前不能解析 `FromUserName`、查询待取答案、更新反馈、写去重表或启动 Agent。
6. LangGraph 的内部 thread key 同时绑定渠道、用户哈希和公开 thread ID。
7. 对外 5xx 响应只能包含稳定的通用错误，不得包含原始异常文本。

## 5. 身份与令牌模型

### 5.1 Access Token

新签发的访问 JWT 具有以下声明：

```json
{
  "sub": "主体标识",
  "role": "admin | student",
  "token_use": "access",
  "iat": 0,
  "exp": 0,
  "jti": "随机 UUID"
}
```

- `/api/auth/login` 和 `/api/v1/auth/login` 在管理员密码验证成功后签发 `role=admin`。
- `/api/v1/miniprogram/auth` 在微信 `code2session` 成功后签发 `role=student`。
- `verify_access_token` 只接受 HS256，并校验 `exp` 和非空 `sub`。新 token 必须包含 `token_use=access`；任何显式声明为其他用途的 token 都拒绝作为 access token。
- 为兼容重构前签发且尚未过期的 token，只有同时缺少 `role` 和 `token_use` 的 token 才规范化为 `role=legacy, token_use=access`。它可以继续访问普通学生接口，但不能访问任何管理接口。
- 旧管理员 token 不再具有管理权限；管理员重新登录即可获得新 token。这是有意的安全迁移，而不是兼容缺陷。

### 5.2 Principal 依赖

认证层提供边界清晰的依赖，而不是让各路由自行解释 claims：

- `get_current_principal`：要求有效 access token，返回规范化后的主体。
- `require_admin`：在 `get_current_principal` 之后检查 `role == "admin"`，否则返回 403。
- `resolve_ask_principal`：问答专用。存在 Bearer Token 时必须走 access token 校验；不存在时解析或创建匿名会话。

管理端点统一使用 `require_admin`：

- `/api/user/info`
- `/api/v1/materials` 及其上传、分块、删除端点
- `/api/v1/review/*`
- `/api/v1/dashboard/*`
- `/api/v1/export/*`

历史、统计、建议和学生反馈等学生端点继续使用 `get_current_principal`，并接受 `student`、`legacy` 或 `admin`。匿名主体只允许访问 `/api/v1/ask`。

### 5.3 学生资源所有权

`POST /api/v1/feedback` 不再只按 `question_id` 更新。Repository 新增所有权感知操作，更新条件必须同时匹配：

```text
questions.id = question_id AND questions.user_id_hash = current_user_hash
```

不属于当前学生或不存在的问题统一返回 404，避免通过状态差异枚举他人问题。教师审核接口继续可以操作全局问题。

### 5.4 匿名会话

匿名问答使用 HttpOnly 签名 Cookie `ai_tutor_anon`：

- token 声明为 `role=anonymous`、`token_use=anonymous_session`、随机 `sub`，有效期 30 天；
- 签名密钥由 `JWT_SECRET` 通过固定用途标签派生，不能与 access token 互换；
- Cookie 使用 `HttpOnly`、`SameSite=Lax`，生产环境启用 `Secure`；
- Cookie 缺失、过期或无效时生成新匿名主体并通过 `Set-Cookie` 返回；
- 请求体 `user_id` 仍被 Pydantic 接受，但不参与认证、checkpoint、memory、telemetry 或限流身份计算。

问答限流同时检查主体桶和客户端来源桶。主体桶阻止单一会话高频请求；来源桶降低通过清除 Cookie 轮换匿名身份的效果。来源只用于哈希限流键，不写入问答、记忆或 telemetry。默认使用 `request.client.host`。只有 `TRUST_PROXY_HEADERS=true` 且直接连接地址命中 `TRUSTED_PROXY_IPS` 时，才使用规范化后的 `X-Forwarded-For` 首个地址；默认配置不信任转发头。

## 6. 微信渠道认证与防重放

### 6.1 校验顺序

POST `/wechat/callback` 必须严格按以下顺序执行：

1. 读取原始字节并施加 `WECHAT_MAX_BODY_BYTES` 上限，默认 262144 字节；超限在 XML 解析前返回 413。
2. 校验 `timestamp` 是整数，且与服务器时间差不超过 `WECHAT_MESSAGE_MAX_AGE_SECONDS`，默认 300 秒。
3. 判断消息模式，但不读取业务身份：
   - AES XML：只提取顶层 `Encrypt`，要求已配置 `WeChatCrypto`，并使用 `token + timestamp + nonce + Encrypt` 校验 `msg_signature`；
   - 明文 XML：使用 `token + timestamp + nonce` 校验查询参数 `signature`。
4. 签名有效后才解密 AES 消息并解析完整 XML。
5. 生成去重键并原子写入 `wechat_seen`。
6. 仅首次消息进入订阅、帮助、继续、反馈、限流和 Agent 逻辑。

所有签名比较使用恒定时间比较。缺参数、错误签名、过期时间、未配置的 AES 模式和解密失败均在业务副作用前终止。

### 6.2 去重键

- 有 `MsgId` 的普通消息使用 `msg:<MsgId>`。
- 没有 `MsgId` 的事件使用模式、timestamp、nonce 和已认证载荷的 SHA-256 指纹：明文模式使用原始消息体；AES 模式使用 `msg_signature` 实际绑定的 `Encrypt` 文本，而不是可被无损重包装的外层 XML。
- `wechat_seen` 现有主键和 24 小时清理策略可直接复用，无需新表。

重复文本消息返回一条不触发业务的确认 XML，提示用户稍后发送“继续”；重复事件返回纯文本 `success`。任何重复消息都不能再次调用 Agent、消费 pending answer 或记录反馈。

### 6.3 错误状态

| 场景 | 状态码 | 对外信息 |
| --- | ---: | --- |
| 缺少或错误签名 | 403 | `invalid wechat signature` |
| timestamp 非法或过期 | 403 | `stale wechat message` |
| AES 未配置或解密失败 | 400 | `invalid message` |
| 已认证重放 | 200 | 安全确认，不产生副作用 |

日志只记录错误类型和请求模式，不记录原始 OpenID、完整 XML、密钥或解密正文。

## 7. LangGraph 会话隔离

### 7.1 公开与内部线程标识

`AgentApplication.answer` 将线程拆成两个概念：

- `public_thread_id`：客户端提交或服务端生成，对外响应保持原值；
- `internal_thread_id`：只供 checkpointer、summary 和 telemetry 使用。

内部值采用 HMAC-SHA256 派生：

```text
internal_thread_id = "lg:" + HMAC(
  namespace_secret,
  channel + NUL + user_id_hash + NUL + public_thread_id
)
```

`namespace_secret` 从 `JWT_SECRET` 派生固定用途密钥，不引入新的必填密钥。即使两个用户提交相同的公开 thread ID，内部 key 也不同。原始 user ID、OpenID 和公开 thread ID 不写入 checkpoint key。

### 7.2 数据流

```text
HTTP / WeChat
  -> Principal(user_id, role, channel)
  -> public_thread_id
  -> derive_internal_thread_id(...)
  -> RuntimeContext(thread_id=internal_thread_id)
  -> LangGraph configurable.thread_id=internal_thread_id
  -> summary / telemetry thread hash=internal_thread_id
  -> AnswerResult.thread_id=public_thread_id
```

已有 API、小程序和微信调用方无需改变 thread ID 的保存方式。部署后旧 checkpoint 不会自动映射到新命名空间，第一次请求会开始一条安全的新内部会话；业务问题、资料、反馈和统计数据不受影响。

## 8. 安全错误处理

应用级异常处理器执行两件事：

1. 使用 `logger.exception` 在服务端记录 method、path 和请求 ID；
2. 向客户端返回固定 `{"detail": "internal server error"}` 和 500。

已知客户端错误继续使用 400/401/403/404/413/429。上游微信、小程序和模型异常只返回稳定的 502/503 友好信息，供应商原始异常留在脱敏日志中。API v1 的正常与已处理响应继续由包装中间件保留 `{code,msg,data}` 外层；未处理异常位于用户中间件之外，由全局异常处理器直接构造同一外层，且不得把异常字符串重新注入响应。

进入 `AgentState`、`ToolMessage` 或 LangGraph checkpoint 的失败信息只保留稳定类别和异常类型；原始工具、模型、数据库异常文本不得进入可持久化状态。

## 9. 兼容与迁移

- 现有登录、问答、历史、反馈、资料和分析 JSON 字段保持不变；匿名问答只新增 `Set-Cookie` 响应头。
- `AskRequest.user_id` 保留一个版本并标记弃用，服务端不再把它当成身份。
- 旧无角色 JWT 可以访问学生接口，不能访问管理接口；管理员需重新登录。
- 公开 thread ID 和 `AnswerResult.thread_id` 保持不变；旧 checkpoint 会自然留存但不再被新命名空间读取。
- `wechat_seen` 继续复用，已有 `MsgId` 记录与增加前缀的新键不会冲突。
- 本地无 Key 模式不依赖微信 AppID、DeepSeek 或 DashScope；安全测试使用确定性密钥和本地加解密。

## 10. 测试设计

所有行为变更遵循 red-green-refactor。先增加失败测试并确认失败原因，再写最小实现。

### 10.1 JWT 与授权矩阵

- 管理员登录 token 包含 `role=admin, token_use=access`。
- 小程序 token 包含 `role=student, token_use=access`。
- 学生 token 调用历史、统计和自己的反馈成功。
- 学生 token 调用资料、审核、分析和导出端点均为 403，且无数据库或文件副作用。
- 管理员 token 对管理端点保持成功。
- 旧无角色 token 可访问学生端点，但管理端点为 403。
- 错误、过期或 anonymous-session token 作为 Bearer 时返回 401。
- 学生不能反馈他人的 question ID，且响应不泄漏该 ID 是否存在。

### 10.2 匿名问答

- 首次匿名问答返回安全 Cookie，Agent 收到服务端生成的匿名 subject。
- 后续携带 Cookie 的请求恢复同一匿名主体。
- 修改请求体 `user_id` 不改变主体、内部 thread key 或主体限流桶。
- 清除 Cookie 后仍命中客户端来源限流桶。
- 有无效 Authorization 头时返回 401，不创建匿名 Cookie、不调用 Agent。

### 10.3 微信

- 明文消息缺失/错误 signature、过期 timestamp 均为 403，Agent、反馈、pending answer 和去重表无变化。
- AES 消息在正确 `msg_signature` 下解密成功；错误或缺失签名在解密前拒绝。
- 已认证消息首次处理，第二次重放不再次调用 Agent 或消费 pending answer。
- 无 MsgId 的订阅事件同样可去重。
- 测试日志和响应不包含原始 OpenID、AES key 或原始 XML。

### 10.4 会话隔离与隐私

- 用户 A、B 使用相同公开 thread ID 时，模型输入、checkpoint 和摘要互不包含对方内容。
- 同一用户和公开 thread ID 可以正常恢复上下文。
- 对外响应仍返回公开 thread ID。
- 业务库、checkpoint 字节、telemetry 和导出继续通过原始 OpenID 扫描。

### 10.5 回归验证

- 后端全量 `unittest`。
- 无 Key Uvicorn 冒烟：health、ready、admin、登录、ask、资料、微信 GET/POST。
- Vue 生产构建与类型检查。
- 微信小程序生产构建。

## 11. 发布与回滚

1. 发布前备份业务库和 checkpoint 库。
2. 先部署后端，再要求管理员重新登录；学生旧 token 可自然过期。
3. 观察 401/403、微信 stale/signature 拒绝数和 Agent 调用量，确认没有合法流量异常上升。
4. 回滚代码不会破坏业务库；新增的 `wechat_seen` 前缀键会被旧版本忽略并按原策略清理。
5. 回滚后新角色 token 仍是合法 HS256 token，旧代码只读取 `sub`，因此学生和管理员基本登录兼容；安全回滚只应用于紧急情况。

## 12. 验收标准

本里程碑只有在以下证据全部成立时完成：

- 授权矩阵自动化测试证明学生不能访问任何教师管理能力。
- 微信明文和 AES 回调在签名、时间和重放测试中 fail closed。
- 跨用户相同公开 thread ID 的集成测试证明 checkpoint 和摘要隔离。
- 无效 Bearer 不再匿名降级，匿名身份不再由请求体控制。
- 5xx 响应和隐私扫描均无原始异常、OpenID、JWT 或密钥泄漏。
- 后端全量测试、Vue 构建、小程序构建和无 Key 冒烟全部通过。
- 规格、实施计划、运维文档和现有 GitHub PR 同步更新。

## 13. 后续里程碑

安全边界完成后，下一优先级是“发布链修复”：修正 Dockerfile、Compose/Nginx 上游、生产小程序配置、历史分页和 CSV 下载契约，并建立后端、Vue、小程序和容器冒烟 CI。Agent 语义引用核验与真正可中断的模型超时作为随后独立里程碑。

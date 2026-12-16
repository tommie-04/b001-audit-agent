# PostgreSQL 业务表

数据库版本 `0003_portal`。以下 15 张业务表不含 Alembic 迁移记录。图片保存在 RustFS，Qdrant 存检索索引，Redis Streams 传递运行 ID。

| 表 | 每行代表什么 | 关键字段 |
| --- | --- | --- |
| users | 登录账号 | id、username、password_hash、role、active |
| merchants | 商家店铺，当前一个商家账号关联一家店 | id、user_id、shop_name、market |
| cases | 一次商品申报 | id、merchant_id、declaration、review_date、parent_run_id、source |
| materials | 申报材料的一页 | case_id、material_id、page_index、role、object_key、sha256 |
| policy_artifacts | 冻结的规则版本内容 | sha256、version、body |
| audit_runs | 某申报按一个规则版本的一次执行 | id、case_id、version、policy_sha256、idem_key、attempt、lease_until、state、result |
| outbox | 与运行同事务创建的待投递记录 | run_id、published |
| run_events | 一条机器执行事件，按运行内序号回放 | run_id、seq、event、data |
| evidence | 一次工具调用产生的一项证据 | id、run_id、attempt、tool_call_id、item_no、body、facts |
| manual_reviews | 一次待处理或已完成的人工复核 | run_id 唯一、origin、appeal、reviewer_id、decision、reason、decided_at |
| support_tickets | 一张人工工单，可不关联申报 | id、merchant_id、case_id、subject、category、status |
| conversations | 一段规则问答或人工对话 | id、merchant_id、scope、ticket_id、run_id、title、updated_at |
| messages | 一条商家、客服或助手消息 | id、conversation_id、user_id、sender、body、detail，助手回答附引用 |
| notifications | 一个账号的一条通知 | id、user_id、kind、target_id、content、read_at |
| operation_logs | 一次人工业务操作 | operator_id、action、target_id、detail、created_at |

## 关联与更新

同一申报可以分别按 3.0 和 3.1 创建运行。机器判断为 ambiguous 时自动进入人工队列，机器驳回后商家可以申诉。每次运行最多一条复核记录，提交决定时仅更新未处理的行。展示时优先看人工决定，机器结果保留。补件和修改重报新建案件，用 parent_run_id 关联原运行。异常重试为相同案件和规则快照创建新运行，使用原运行 ID 派生幂等键。

人工咨询通过 ticket_id 对应一个会话。商家发消息进入 open，管理员回复进入 answered，商家追问回到 open，管理员结单进入 closed。保存消息、更新工单、记录操作和通知在同一事务内完成。消息通过 HTTP POST 写入，SSE 只通知客户端刷新，断线后按通知 ID 续读。机器执行的 SSE 使用独立的运行内序号。

旧案件没有店铺归属，仅管理员可见。工作台使用 audit.portal.runs 队列，旧的无归属任务不会自动重放。管理员主动重试的错误任务可以再次投递。浏览器里原有的演示工单没有账号归属，保留在原浏览器中。

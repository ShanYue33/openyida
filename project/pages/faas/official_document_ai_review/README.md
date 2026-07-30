# official_document_ai_review

企业 CHFAAS/Appwrite 云函数，用于接管“新网公文智能审查”的 AI 调用、结果解析、AI 审查记录创建、正式流程回写和流程推进。

当前代码版本为 `v95-long-document-chunking`：保留 v94 的 F2/F5/K6 硬规则，新增 9,000 字符硬上限、长公文语义分片、跨片全局复核、本地权威合并，以及技术异常转下一人工审核节点。

当前正式流程的流程连接器应同步触发 CHFAAS，但只等待“AI 审查状态初始化完成并启动后台审查”。CHFAAS 会先写入 `AI审查状态=审查中`；仅当本轮 `AI审查次数 > 1` 时，才清空上一轮 `AI审查结论/风险摘要/审查明细/记录ID`，再返回 `accepted` 并在后台调用 DEAP 企业 AI 助理、写回最新结果、调用 `executeTask/restartInstance` 推进流程。AI 超限、超时或解析失败时不再退回拟稿人，而是写入失败诊断并通过 `executeTask/AGREE` 转下一人工审核节点。

> 注意：Appwrite 外层仍传 `async:false`，但请求体使用 `runMode=background`。Appwrite 同步执行超过 30 秒会 408，正式流程不能再等待完整 AI 审查结果。
> 试审工作台传 `runMode=background`，但 Appwrite 外层仍保持 `async:false`，只同步等待 FaaS 创建/复用 `审查中`记录并返回 accepted 回执；页面随后按 Request ID 查询 AI 审查记录表。

## 部署信息

- CHFAAS 地址：`http://faas.neo-net.com:40080`
- 函数名：`official_document_ai_review`
- 函数 ID：`6a13f72e0013391ac978`
- 项目 ID：`6a13c121001b879bade1`
- 当前已完成最终验证的生产 deployment ID：`6a6ae82e389d875cfc30`
- 生产核心链路验证日期：`2026-07-30`
- 当前生产包 `fn.tar.gz` 与 `official_document_ai_review_v95_long_document_chunking.tar.gz` SHA-256：`62EEF0CF037B8361BB9650493BD73CFF3197F01F49746F4242F906011115A8F1`
- 最终包已修正 `manual_review` 在 `executeTask` 备注和嵌套诊断中的审计语义，并完成生产复核。
- 入口文件：`main.py`
- Runtime：Python 3.14
- 调用方式：`POST /v1/functions/{functionId}/executions`

### 2026-07-30 生产验证结果

- 最终健康检查：`requestId=min-ai-1785391094550`，`deploymentId=6a6ae82e389d875cfc30`，返回 `official-document-ai-review-2026-07-30-v95-long-document-chunking`。
- 最终短文：`requestId=min-ai-1785391521858`，审查记录 `CH-SC-00862`，单次审查链路完成，结论“通过”，红黄蓝 `0/0/0`。
- 最终 15,700 字长文：`requestId=min-ai-1785391568958`，审查记录 `CH-SC-00863`，输出 4 条红色风险；全局复核识别跨章节金额、日期和主体冲突，尾部 F5 结束语和 K6 术语问题均保留。
- 最终 51,000 字正式异常复核：流程实例 `f691959c-a7a4-4c4a-a4b3-82ba76411079`，审查记录 `CH-SC-00861`。
- 异常写回：`审查失败/待确认`、红黄蓝 `0/0/0`、`AI审查次数=1`、`AI退回修改次数=0`。
- 异常流转：操作记录显示数字员工以 `executeTask/AGREE` 完成“AI助理审查”，备注为 `AI技术异常，转下一人工审核节点处理，routeDecision=manual_review`，当前待办进入下一“审核”人工节点。
- 异常诊断：顶层 `routeDecision` 与 `executeTask.latest.routeDecision` 均为 `manual_review`，`restartInstance` 调用次数为 `0`。
- 自动化测试：`276 tests OK, skipped=4`。

## 环境变量

DEAP AI 必填：

- `DEAP_AI_ENDPOINT=https://api-deap.dingtalk.com/v1/assistant/responses`
- `DEAP_AI_API_KEY`
- `DEAP_AI_ASSISTANT_ID=1b7dbd35-d964-46bf-9600-1522df55e02a`（部署时须与“公文智鉴”直接测试使用的 DEAP 助理 ID 核对一致）
- `DEAP_AI_UNION_ID`
- `DEAP_AI_ASSISTANT_CAPABILITY=问答`（只作审计标识；DEAP responses API 通过 `assistant_id` 选择能力，不支持另传未定义的 `skill` 字段）
- `DEAP_AI_TIMEOUT_SECONDS=120`
- `DEAP_AI_RETRY_ATTEMPTS=3`
- `DEAP_AI_PARSE_ATTEMPTS=2`（JSON 语法损坏、根节点错误、`details` 缺失/类型错误或未知 `schemaVersion` 时的总调用次数；默认首次失败后纠正格式并重试 1 次）
- `DEAP_AI_MAX_INPUT_CHARS=9000`（代码硬上限也是 9,000；环境变量设置得更大不会突破）
- `DEAP_AI_MAX_DOCUMENT_CHARS=50000`（支持的正文总长度上限）
- `DEAP_AI_MAX_CHUNKS=8`（长文最大片段数）
- `DEAP_AI_CHUNK_OVERLAP_CHARS=600`（相邻片段共享的上下文字符数）

决策事项识别 AI 配置（默认启用；失败时仅降级决策事项识别，不影响原公文审查链路）：

- `DECISION_ITEM_AI_ENABLED=true`
- `DEAP_DECISION_AI_ASSISTANT_ID=64c5fe31-adef-4585-a333-71fcfd033db7`
- 复用 `DEAP_AI_API_KEY`、`DEAP_AI_UNION_ID`、`DEAP_AI_ENDPOINT`、`DEAP_AI_TIMEOUT_SECONDS`、`DEAP_AI_RETRY_ATTEMPTS`、`DEAP_AI_MAX_INPUT_CHARS`
- 决策事项分类从 AI 返回的 `categoryNames` 取值，为空时回退 `decisionCategories[].name`；只接受 12 类新枚举：党的建设、法人治理、战略与规划、投资与资产管理、财务与资金、人力资源与薪酬、数智化转型、市场与销售、供应链与交付、安全与环保、合规与风控、综合行政与后勤
- 事项决策级别从 AI 返回的 `decisionLevel.name` 取值，只接受 `核心决策`、`日常事务`
- 来源表“决策事项/决策事项分类”字段当前默认 `YIDA_DECISION_ITEMS_FIELD_ID=selectField_m5upboso`；如果字段是单选，写入主分类，如果配置为多选字段则写入最多 3 个分类
- 来源表“事项决策级别”字段必须通过 `YIDA_DECISION_LEVEL_FIELD_ID`、`YIDA_REQUEST_DECISION_LEVEL_FIELD_ID`、`YIDA_NOTICE_DECISION_LEVEL_FIELD_ID` 或请求入参 `decisionLevelFieldId` 显式配置；当前请示表为 `YIDA_REQUEST_DECISION_LEVEL_FIELD_ID=selectField_us3a1yh9h`，通知表为 `YIDA_NOTICE_DECISION_LEVEL_FIELD_ID=selectField_0is8159ks`；未配置时不会写入其他字段
- 独立 AI 审查表字段默认已配置为 `multiSelectField_1sd11gcba`、`selectField_18v51oabl`、`textareaField_1sd32szjr`、`textareaField_1sd33u783`、`selectField_1sd34qxwt`、`textareaField_1sd353pjy`，也可通过 `REVIEW_RECORD_DECISION_*_FIELD_ID` 环境变量覆盖；`REVIEW_RECORD_DECISION_LEVEL_FIELD_ID=selectField_18v51oabl` 用于单独保存事项决策级别
- 仅保留 AI 返回的 `financeLabelAllowed`、`financeLabelReason` 用于日志/诊断，不会按费用、预算、采购、付款等关键词自动补充“财务与资金”分类

确定性硬规则配置：

- `YIDA_HARD_RULES_ENABLED=true`：启用 F2/F5/K6 硬规则；代码在变量缺失时默认关闭，部署时必须显式配置
- `YIDA_HARD_RULES_SHADOW_MODE=true`：只检测并记录脱敏诊断，不修改明细、统计、摘要和结论
- `YIDA_HARD_RULE_F2_ENABLED=true`：启用 F2 正文缺失、标题重复和手工落款检测
- `YIDA_HARD_RULE_F5_ENABLED=true`：启用 F5 请示结束语检测
- `YIDA_HARD_RULE_K6_ENABLED=true`：启用 K6 MES/WMS 与中文系统名称对应关系检测
- `YIDA_RULE_CATALOG_ENFORCEMENT=warn`：未知规则编号仅记录告警，不删除正式明细

第一阶段业务口径：

- F2 正文为空或只有附件清单：红色风险，只输出“正文缺失”，不再输出其他 F2 或 F5
- F2 结构化标题与正文首行完全重复：红色风险
- F2 正文存在手工落款：红色风险；落款可位于附件清单之前或之后，可由日期、部门/单位、人员姓名组成
- F2 标题重复和手工落款同时存在时分别输出
- F5 只对结构化文种为“请示”的公文运行；仅 `妥否，请批示。` 合格，其余结束语均为红色风险
- K6 `MES（仓储管理系统）`、`MES即仓储管理系统` 或反向错误映射：红色风险；正确的 `MES（制造执行系统）`、`WMS（仓储管理系统）` 不触发
- AI 以 W3 黄色预警或 K6 命中同一 MES/WMS 错配时，只保留 K6 硬规则红色明细；不同 F2 子问题不互相删除

正文解析先划分正文主体、附件区和落款区。附件名称中的公司、部门、姓名或日期不作为落款；正文中的责任部门字段和叙述句也不作为落款。F5 从剔除落款和附件后的正文主体提取最后有效句。

执行顺序固定为：AI 结果解析和异常明细抑制 → F2/F5/K6 硬规则 → B2 附件一致性 → 最终明细统一统计 → 写回。同步主流程、后台流程和 `persist_success()` 共用幂等最终化入口，同一轮审查只应用一次。

影子诊断写入 `_sourceDiagnostics.hardRules`，仅包含启用状态、影子状态、检测器编号、应用编号和去重数量；不包含正文、落款原文或模型完整回复。出现误报时可先关闭对应 F2/F5/K6 子开关；整体回滚时设置 `YIDA_HARD_RULES_ENABLED=false`，必要时重新上传 v93 函数包。

## 长公文审查

完整组装单次审查提示词后，如果输入不超过 9,000 字符，继续使用原有单次审查提示词与解析流程。超过 9,000 字符时禁止截断正文尾部，改为按章节、自然段和句末标点语义分片；超长自然段才使用字符安全切分。相邻片段共享 600 字符上下文，模型只报告核心区问题。

每个片段携带标题、摘要、公文类型、附件清单、章节提纲及不超过 1,500 字符的全文关键事实。片段按正文顺序串行调用；任一片段失败即停止，不把部分结果标记为完成。所有片段成功后再调用一次全局一致性复核，识别跨章节金额、日期、主体、附件及审批关系冲突。

分片明细和全局明细由函数按规则编号、标准化原文、标题及位置去重，重复项保留最高风险和字段最完整的一条。最终红黄蓝数量、摘要和结论由函数重新计算；F2/F5/K6 与附件一致性只在合并后对完整正文运行一次。正文超过 50,000 字符或需要超过 8 个片段时，返回明确技术错误并转人工审核，不执行不完整审查。

函数按 DEAP “调用企业 AI 助理”同步响应接口发起审查：

```http
POST https://api-deap.dingtalk.com/v1/assistant/responses
Authorization: Bearer <DEAP_AI_API_KEY>
Content-Type: application/json
```

请求体固定传 `input`、`union_id`、`assistant_id`、`stream=false`。短公文审查助理的 `input` 是实际知识检索查询，包含完整 `<document_data>`；长公文使用上述分片输入，不截断正文。决策事项识别助理只接收标题、摘要、章节提纲、全文关键事实、决策相关语句和附件标题，不再接收完整正文或主审查指令；其完整请求同样不超过 9,000 字符。`union_id` 优先从请求入参 `union_id/unionId` 读取，缺失时使用 `DEAP_AI_UNION_ID`。返回文本读取同步响应中的 `output[].content.text`。

主审查结果采用 JSON 优先协议。DEAP 应返回一个完整 JSON 对象，`schemaVersion` 为 `"1.0"`（缺失时按 v1 兼容并记录诊断），且必须包含数组类型的 `details`。允许最外层只有一层完整的 JSON Markdown 代码块，但不会从任意说明文字中截取 JSON。JSON 语法损坏、根节点不是对象、`details` 缺失或类型错误、未知版本才触发格式纠正重试。

为避免综合错误公文命中过多规则后导致模型响应在 JSON 闭合前被截断，首次输出最多保留 12 条去重后的风险明细，按红色风险、黄色预警、蓝色提示排序，并限制各文本字段长度。解析器会记录 JSON 解码行列、字符位置、响应长度和“疑似截断”标记；疑似截断时第二次调用自动切换为最多 8 条的紧凑 JSON。残缺 JSON 不会被强行当作成功结果。

每条明细只强制要求 `issueTitle`、合法 `riskLevel` 和 `description`。缺少核心字段、非对象或空对象会被逐条过滤；`rule`、`location`、`originalSnippet`、`suggestion`、`handleType` 缺失时由后端补全。额外字段不会写入宜搭。引用元数据和已识别的模型元分析仍会在写回前清除。部分明细异常不会重新调用 AI，也不会阻断同批正常明细写回。

旧带标签文本协议仍作为迁移期回退路径；其中无字段标签的异常行会被丢弃并记录诊断，不再追加到上一字段，也不再因 `AI_DETAIL_FORMAT_UNEXPECTED_LINE` 导致整次审查失败。

红黄蓝数量、风险摘要和审查结论均由 CHFAAS 根据最终有效明细重新生成，不采用模型声明值。有效红色风险进入退回修改；无红色但有黄色进入人工审核；只有蓝色或没有风险时通过。若模型给出风险信号但全部明细被过滤，则统计归零、结论降级为“待确认”，正式流程进入人工审核。

函数日志只记录输入/输出长度、SHA-256、模式、片段序号、成功片段数、失败片段序号、去重数量和全局复核状态，不记录正文、密钥、访问令牌或模型回复内容。`_sourceDiagnostics.chunking` 记录 `reviewMode=single|chunked`、原始长度、安全上限、片段数、各片输入长度和复核结果。

DEAP API Key 只允许配置在 FaaS/CHFAAS 环境变量中，不要写入代码、宜搭连接器 Body、PRD、日志或诊断字段。

钉钉 OpenAPI 必填：

- `DINGTALK_CLIENT_ID`
- `DINGTALK_CLIENT_SECRET`
- `DINGTALK_ORGAPP_TOKEN_ENABLED=true`
- `DINGTALK_ORGAPP_TOKEN_URL=https://oapi.dingtalk.com/gettoken`
- `DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED=false`
- `DINGTALK_TOKEN_CACHE_SKEW_SECONDS=300`

`DINGTALK_ORGAPP_TOKEN_ENABLED=true` 时，函数按钉钉官方“获取企业内部应用的 access_token”接口获取 token：

```http
GET https://oapi.dingtalk.com/gettoken?appkey=<DINGTALK_CLIENT_ID>&appsecret=<DINGTALK_CLIENT_SECRET>
```

返回字段读取 `access_token`，有效期读取 `expires_in`，未返回时按 7200 秒处理。函数会按应用 `appkey` 和接口地址缓存 token，并提前 `DINGTALK_TOKEN_CACHE_SKEW_SECONDS` 秒刷新，避免频繁调用 `gettoken`。
`DINGTALK_ORGAPP_TOKEN_FALLBACK_ENABLED` 默认保持 `false`，避免 `/gettoken` 失败时静默切到 OAuth token，导致宜搭流程接口使用了和 API Explorer 不一致的 token 类型。

接口文档：https://open.dingtalk.com/document/development/obtain-orgapp-token

钉钉工作通知可选：

- `DINGTALK_NOTIFY_ENABLED`，默认 `false`。设为 `true` 后，正式流程审查完成/失败时发送额外钉钉工作通知。
- `DINGTALK_NOTIFY_AGENT_ID`，工作通知使用的钉钉应用 AgentId。开启通知时必填。

通知分发规则：

- 正常向前推进或技术异常转人工审核：通知下一审核人，并抄送触发人。
- 命中有效红色风险并执行 `return_to_drafter`：通知提交人/拟稿人，并抄送触发人。
- 通知失败只写入返回值 `warnings`，不阻断 AI 审查写回和流程推进。

若页面或执行日志出现 `DEAP AI HTTP 500`，说明连接器和 CHFAAS 已经打通，失败发生在函数调用 DEAP 企业 AI 助理接口阶段。请优先检查 `DEAP_AI_API_KEY` 是否有效、`DEAP_AI_ASSISTANT_ID` 是否正确、`DEAP_AI_UNION_ID` 对应用户是否在助理可用范围内；重新上传新版函数包后，错误信息会附带 DEAP 返回体摘要，便于继续定位。

宜搭写回凭证：

- 推荐：`YIDA_COOKIE` + `YIDA_CSRF_TOKEN`
- 备选：`YIDA_SYSTEM_TOKEN` + `YIDA_USER_ID`

当前函数使用 `/dingtalk/web/{appType}/v1/...` 写入接口。若只配置 `YIDA_SYSTEM_TOKEN` 后出现 `YIDA_BAD_RESPONSE` 或 `content-type=text/html`，说明该环境返回了登录页/网页响应，需要改用 `YIDA_COOKIE` + `YIDA_CSRF_TOKEN`。

可选：

- `YIDA_BASE_URL`，默认 `https://lqm1bd.aliwork.com`
- `YIDA_WRITE_ENABLED`，默认 `true`。本地或沙箱测试可设为 `false`
- `YIDA_IDEMPOTENCY_QUERY_ENABLED`，默认 `true`。正式流程执行前查询 AI 审查记录表，已完成的重复请求会直接跳过。
- `BACKGROUND_SMOKE_WRITE_RECORD`，默认 `false`。设为 `true` 后，后台烟测会写入 AI 审查记录表

不要把上述密钥写入宜搭页面、连接器 Body、PRD 或日志。

## 宜搭连接器

当前已创建连接器骨架：

```text
显示名称：CHFAAS_新网公文AI审查
数字 ID：913479
运行时 connectorName：Http_60fb65eb2929421585ad9a26c456db35
鉴权方式：ApiKeyAuth，Header 名称 X-Appwrite-Key
动作：startOfficialDocumentAiReview、getOfficialDocumentAiReviewExecution
```

当前已创建鉴权账号：

```text
connectionId: 27760
账号名称: CHFASS新网公文审查密钥
```

连接器请求地址已校正为 `http://faas.neo-net.com:40080`。注意端口前必须是英文半角冒号 `:`，不能是中文全角冒号 `：`，否则宜搭可能实际请求到错误地址并返回 HTML 页面。

连接器动作入参组使用 `header/path/body`。宜搭页面调用会同时传 `header/path/body` 与 `Headers/Path/Body`，用于兼容不同运行时；如果连接器后台手动修改动作，必须保留小写分组，否则可能报 `必填字段值为空:Headers`。

试审页面通过宜搭标准服务路径 `/query/publicService/invokeService.json` 调用连接器。不要改成带 `/dingtalk/web/{appType}` 的路径，否则在部分场景下响应内容可能为空或和页面实际运行不一致。

如果后续重新生成 Appwrite API Key，需要重新创建鉴权账号，并把新的 `connectionId` 补回 `project/config.json` 和试审页面 `PAGE_CONFIG.faasConnector.connectionId`：

```powershell
node bin\yida.js connector create-connection 913479 "CHFAAS生产密钥" --api-key "<X-Appwrite-Key>"
```

## 调用格式

Postman 或宜搭 HTTP 连接器调用 Appwrite execution 接口：

```http
POST http://faas.neo-net.com:40080/v1/functions/{functionId}/executions
Content-Type: application/json
X-Appwrite-Project: {projectId}
X-Appwrite-Key: {apiKey}
```

请求 Body 外层必须是 Appwrite execution 格式，并且方案二必须传 `async:false`：

```json
{
  "body": "{\"mode\":\"formal\",\"requestId\":\"formal-PROCESS_INSTANCE_ID-1780000000000\",\"runMode\":\"background\",\"reviewTrigger\":\"submit_success\",\"triggerSource\":\"yida_process_connector\",\"appType\":\"APP_HL6JOAPZ663QR164WQNM\",\"sourceFormUuid\":\"FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX\",\"sourceFormInstId\":\"FORM_INST_ID\",\"processInstanceId\":\"PROCESS_INSTANCE_ID\",\"taskId\":\"TASK_ID\",\"currentActivityId\":\"CURRENT_ACTIVITY_ID\",\"targetActivityId\":\"sid-restartevent\",\"documentType\":\"请示\",\"triggerUserId\":\"5409136832758660\",\"notifyDrafterUserId\":\"DRAFTER_USER_ID\",\"notifyReviewerUserIds\":[\"REVIEWER_USER_ID\"],\"formDetailUrl\":\"https://lqm1bd.aliwork.com/APP_HL6JOAPZ663QR164WQNM/formDetail/FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX?formInstId=FORM_INST_ID\",\"aiReviewCount\":0,\"aiReturnModifyCount\":0}",
  "async": false,
  "headers": {
    "content-type": "application/json",
    "x-source": "yida-official-document"
  }
}
```

formal 模式下推荐由流程连接器或集成自动化直接传 `processInstanceId`、`sourceFormUuid`、`documentTitle`、`bodyText`。当标题和正文已经传入时，函数不会回源读取，避免依赖网页登录态。`requestId` 只用于日志追踪，不能作为流程实例 ID；正式提交流水建议使用 `formal-${processInstanceId}-${Date.now()}`。如果自动化只能拿到详情页链接，可传 `processDetailUrl`，函数会从 URL 查询参数 `procInsId` 中解析真实流程实例 ID。

兼容字段：

- `procInsId`、`procInstanceId`、`BPMS_GIVEN_PROC_INST_ID` 会规范化为 `processInstanceId`
- `processDetailUrl`、`detailUrl` 中的 `procInsId` 会规范化为 `processInstanceId`
- `formUuid` 会规范化为 `sourceFormUuid`
- `docNo` 会规范化为 `documentNo`
- `content` 会规范化为 `bodyText`
- 裸 UUID 入参只按 `sourceFormInstId` 处理，不再默认当作 `processInstanceId`

正式流程幂等保护会在执行前查询 AI 审查记录表；如果同一来源实例已有更高审查次数的 `审查完成` 或 `审查失败` 记录，本次请求直接重建真实历史状态并附带 `idempotent=true`，避免同一轮重复审查、重复写记录和重复通知。历史 `审查失败` 返回 `success=false`、`routeDecision=manual_review`，不会伪装成成功。发起人修改后再次进入 AI 审查时，只要传入当前单据的 `AI审查次数`，函数会继续执行下一轮审查。

试审流程以 Request ID 作为业务幂等键。FaaS 在启动 AI 前同步创建或复用一条 `审查中`记录，并在 accepted 回执中返回 `recordId`；15 分钟内的重复请求只返回现有回执，不启动第二次 AI，超过 15 分钟仍为 `审查中`时恢复执行并更新同一记录。AI 成功或真实失败均更新该记录，不再新建第二条记录。
正式表单提交或流程连接器触发时请传 `reviewTrigger=submit_success` 或 `reviewTrigger=resubmit`，并传 `triggerSource=yida_process_connector`。流程连接器应显式传 `runMode=background`；即使误传 `runMode=sync`，函数也会因 Appwrite 30 秒限制强制改为后台模式。函数同时兼容旧的 `triggerSource=yida_form_afterSubmit`。只要命中这些提交/重新提交触发标识，本次正式请求会被视为新一轮审查，不会因为历史审查记录而跳过；仍请传当前 `aiReviewCount/aiReturnModifyCount` 便于计数和诊断。
如果重新提交后 CHFAAS 没有执行记录，优先证明表单事件是否触发：

1. 在浏览器控制台过滤 `official-ai-review`。
2. 重新提交后应看到 `[official-ai-review] afterSubmit entered`。
3. 在 Network 过滤 `invokeService.json`，应看到 `/query/publicService/invokeService.json` 请求。
4. 若没有 `afterSubmit entered`，说明重新提交没有触发表单 `afterSubmit` 或绑定不在当前表单版本。
5. 若有 `afterSubmit entered` 但没有 Network 请求，检查 `officialAiReviewTriggerConnector` 是否提前返回或连接器 helper 缺失。

可把 `form-after-submit-diagnostics.js` 中的 `afterSubmit` 包装代码临时粘贴到请示流程表单动作模块，用于确认重新提交事件链路。确认后可保留日志，也可恢复为 `form-after-submit-minimal.js` 中的简版 `afterSubmit`。完整排查清单见 `resubmit-trigger-diagnostics.md`。

如需做格式/排版类检查，试审页面会额外传 `bodyHtml`，formal 模式会把宜搭富文本原始数据作为格式信息附加给 AI。`bodyText` 仍用于正文内容和结构审查，格式信息仅用于辅助判断样式、缩进、居中、加粗等问题。

试审页面会把最近一次输入内容、`requestId` 和审查状态保存到浏览器 `localStorage`。因此页面刷新后会恢复上次状态；点击“清空”会同时清除本地保存状态。

显式 `runMode=background` 的调用会先返回：

```json
{
  "success": true,
  "status": "accepted",
  "requestId": "formal-demo-001",
  "message": "AI review reset accepted; CHFAAS will continue in background",
  "backgroundMode": true
}
```

## 验证顺序

1. 先测 `health`，确认函数能被 Postman 调通，不调用 AI、不写宜搭。

```json
{
  "body": "{\"mode\":\"health\",\"requestId\":\"health-001\"}",
  "async": false,
  "headers": {
    "content-type": "application/json",
    "x-source": "manual-test"
  }
}
```

2. 再测 `background_smoke`，确认 CHFAAS 在 HTTP 返回后后台线程是否还能继续执行。

```json
{
  "body": "{\"mode\":\"background_smoke\",\"requestId\":\"smoke-001\",\"appType\":\"APP_HL6JOAPZ663QR164WQNM\",\"sleepSeconds\":60,\"writeReviewRecord\":true,\"triggerUserId\":\"5409136832758660\"}",
  "async": false,
  "headers": {
    "content-type": "application/json",
    "x-source": "manual-test"
  }
}
```

预期：接口立即返回 `accepted`；60 秒后 AI 审查记录表新增一条标题为 `CHFAAS background smoke` 的测试记录。连续测试 5 次不能丢任务，才说明后台补触发链路可用；正式流程连接器只同步等待重置完成，后续 AI 审查依赖后台执行。

如果 60-90 秒后没有记录，先不要直接判断后台失败，继续做同步写记录烟测，用来排除宜搭写回配置问题：

```json
{
  "body": "{\"mode\":\"write_smoke\",\"requestId\":\"write-smoke-001\",\"appType\":\"APP_HL6JOAPZ663QR164WQNM\",\"triggerUserId\":\"5409136832758660\"}",
  "async": false,
  "headers": {
    "content-type": "application/json",
    "x-source": "manual-test"
  }
}
```

判断：

- `write_smoke` 也失败：优先检查 `YIDA_SYSTEM_TOKEN/YIDA_USER_ID` 或 `YIDA_COOKIE/YIDA_CSRF_TOKEN`、`YIDA_WRITE_ENABLED`、AI审查记录表字段权限。
- `write_smoke` 成功，但 `background_smoke` 没有记录：说明 CHFAAS 请求返回后后台线程不可靠，前端补触发链路不能依赖普通后台线程。

3. 最后测 `formal`，确认能写回原流程单并调用 `executeTask` 推进 AI 自动审查节点。

## 正式流程入参

正式流程建议传入：

- `mode=formal`
- `requestId`
- `appType`
- `sourceFormUuid`
- `processInstanceId`（必须是真实流程实例 ID，即详情页 `procInsId`；也可传 `procInsId/procInstanceId/processDetailUrl` 由函数规范化）
- `sourceFormInstId`（可选，表单数据实例 ID）
- `taskId`
- `currentActivityId`（非通过时调用退回接口需要；也可传 `activityId`）
- `targetActivityId`（退回发起人节点，当前请示/通知为 `sid-restartevent`；未传时函数会兜底使用该值）
- `documentType`
- `documentTitle`
- `summary`
- `bodyText`（也可传 `content`）
- `attachmentTitles` / `attachments` / `attachmentField_m5m5urx9`（可选；只读取上传附件标题/文件名，不下载附件正文）
- `triggerUserId`（可选；缺失时从提交人字段兜底）
- `notifyDrafterUserId`（可选；缺失时从提交人字段兜底）
- `notifyReviewerUserIds`（可选；缺失时从审核人字段兜底）
- `formDetailUrl`（可选；缺失时按 appType/formUuid/formInstId 拼接）
- `aiReviewCount`
- `aiReturnModifyCount`

`taskId`、`processInstanceId` 和 `currentActivityId` 用于自动处理 `AI自动审查` 节点；如果缺失，函数只会作为兜底尝试回源补齐。按当前钉钉 API Explorer 实测，`restartInstance` 会把 `targetActivityId` 作为必填项校验；请示/通知退回发起人节点时，传 `targetActivityId=sid-restartevent`。

## 审查完成后的写回

流程连接器触发后、后台 AI 审查开始前，会先初始化正式流程单 AI 区：

- `AI审查状态=审查中`
- `AI审查次数` 写入本轮次数，`AI退回修改次数` 保留
- 仅当本轮 `AI审查次数 > 1` 时，清空 `AI审查结论/风险摘要/AI审查时间/AI审查记录ID`，红黄蓝数量重置为 `0`，并写入 `AI审查明细=[]`
- 不写入、不清空公文标题、正文摘要、正文富文本、附件、拟稿人等业务字段；审查完成后仅当正文摘要为空时，可由 AI 生成摘要并填充

正式流程审查完成后会写回：

- `AI审查状态=审查完成 / 审查失败`
- `AI审查结论=通过 / 待确认 / 建议退回修改`
- 风险摘要、红黄蓝数量、审查时间、AI审查记录ID、AI审查明细
- 当源表单正文摘要为空且 AI 返回 `【正文摘要】` 时，清理 Markdown、外层括号、装饰符号和无关首尾标点后，写回 100 字以内 AI 生成摘要；如果用户已填写摘要则不覆盖
- 函数会代码侧比对正文 `附件：` 清单与上传附件标题；若数量、名称或顺序不一致，即使 AI 未返回该问题，也会追加一条 `附件清单/上传附件` 的黄色预警明细

随后函数会根据结论处理流程任务：

- 无有效红色风险：`pass_to_review`，通过 `executeTask/AGREE` 进入审核/下一个节点。
- 存在有效红色风险：`return_to_drafter`，通过 `restartInstance` 退回发起人修改，并增加 `AI退回修改次数`。
- AI 超限、超时、调用或解析失败：`manual_review`，源表和审查记录写入“审查失败/待确认”、零统计及诊断摘要，`AI退回修改次数`不增加，通过 `executeTask/AGREE` 进入下一人工审核节点。

返回结构使用 `flowActionStatus=completed|pending|not_attempted`。流程动作失败时不改变路由、不退回，状态改为 `flow_pending` 并保留当前节点及脱敏诊断。当前正式流程只有 `return_to_drafter` 使用 `targetActivityId=sid-restartevent`。

退回相关环境变量：

- `DINGTALK_WORKFLOW_API_BASE=https://api.dingtalk.com`，通常无需修改
- `DINGTALK_YIDA_SOURCE_INSTANCE_ENABLED=true`，正式自动化优先用钉钉官方 OpenAPI 读取源流程实例，避免依赖网页登录 Cookie
- `DINGTALK_YIDA_SOURCE_INSTANCE_RETRY_SECONDS=1,2,3`，创建成功事件触发后，流程实例可能短时间内尚未被官方接口查询到；按此秒数重试
- `DINGTALK_YIDA_PROCESS_INSTANCE_INFO_URL=https://api.dingtalk.com/v1.0/yida/processes/instancesInfos/{processInstanceId}`，按钉钉 API Explorer 的流程实例详情接口
- `DINGTALK_YIDA_FORM_INSTANCES_QUERY_URL=https://api.dingtalk.com/v1.0/yida/forms/instances/ids/query`，当自动化传入的是表单实例 ID 而非流程实例 ID 时，用官方表单实例接口兜底读取正文数据
- `DINGTALK_YIDA_RESTART_INSTANCE_URL=https://api.dingtalk.com/v2.0/yida/processes/instances/restartInstance`，按钉钉 API Explorer 的新版退回接口
- `DINGTALK_YIDA_OPERATION_RECORDS_URL=https://api.dingtalk.com/v1.0/yida/processes/operationRecords`，按钉钉 API Explorer 的审批记录查询接口
- `DINGTALK_YIDA_ENV_PROFILE`，可选；只有多环境接口明确要求时配置
- `YIDA_RESTART_VERIFY_ENABLED=true`，退回接口返回成功后调用新版 `operationRecords` 校验流程是否真实离开当前任务
- `YIDA_FLOW_DIAGNOSTICS_FIELD_ID`，可选；所有来源表单共用的“流程写回诊断日志”多行文本字段 fieldId。
- `YIDA_REQUEST_FLOW_DIAGNOSTICS_FIELD_ID`、`YIDA_NOTICE_FLOW_DIAGNOSTICS_FIELD_ID`、`YIDA_REPORT_FLOW_DIAGNOSTICS_FIELD_ID`、`YIDA_BRIEFING_FLOW_DIAGNOSTICS_FIELD_ID`、`YIDA_MEETING_MINUTES_FLOW_DIAGNOSTICS_FIELD_ID`，可选；按来源表单覆盖上述共用映射。请示表单当前默认映射为 `textareaField_mpzcscry`。
- formal 模式会在审查结束（包括解析失败）后写入脱敏 JSON：requestId、代码版本、脱敏主审查助理 ID、单次/分片模式、正文和输入长度、安全上限、片段数及各片输入长度、成功/失败片段序号、全局复核状态、模型回复长度和 SHA-256、解析协议、明细计数、去重数量、解析失败原因，以及既有流程动作诊断。不会写入异常原文、公文全文、模型回复内容、密钥或 accessToken。
- `YIDA_SYSTEM_TOKEN`，`restartInstance` 必填
- `YIDA_USER_ID`，可作为 `triggerUserId/userId` 缺失时的兜底操作人
- `YIDA_WRITE_USER_ID`，可选；表单数据写回和 AI 审查记录写入的专用用户。请求体里的 `writeUserId` 优先级高于该环境变量。

退回接口字段严格按新文档发送：`procInstanceId` 使用入参里的 `processInstanceId/procInstId`，不会发送旧字段 `processInstanceId`；`targetActivityId` 由请求传入，当前请示/通知发起人节点为 `sid-restartevent`。

请示流程表单 `FORM-579A4A3E99314C77847A8924A5DEAFD4YHCX` 已使用多行文本字段“流程写回诊断日志”，字段 ID 为 `textareaField_mpzcscry`。通知、报告、通报和会议纪要须先新增同名隐藏多行文本字段，再将其真实 fieldId 写入对应环境变量或 `FORM_FIELD_MAPS`。

## 退回诊断

如果 AI 审查已写回但流程没有退回，可用 `return_smoke` 只测试退回动作，不会重新调用 AI，也不会新增 AI 审查明细：

```json
{
  "body": "{\"mode\":\"return_smoke\",\"requestId\":\"return-smoke-001\",\"appType\":\"APP_HL6JOAPZ663QR164WQNM\",\"sourceFormUuid\":\"FORM_UUID\",\"processInstanceId\":\"PROCESS_INSTANCE_ID\",\"taskId\":\"TASK_ID\",\"currentActivityId\":\"CURRENT_ACTIVITY_ID\",\"targetActivityId\":\"sid-restartevent\",\"triggerUserId\":\"USER_ID\",\"debugReturn\":true,\"remark\":\"AI审查未通过，退回发起人修改\"}",
  "async": false,
  "headers": {
    "content-type": "application/json",
    "x-source": "manual-return-smoke"
  }
}
```

预期：成功时 `success=true` 且流程退回到发起人可修改状态；失败时 `success=false`，`warning` 会包含 `restartInstance` 的错误摘要。

不要在当前请示/通知流程中使用 `returnStrategy=execute_disagree`、`DISAGREE` 或“新增流程分支”替代退回。实测 `DISAGREE` 会产生“拒绝”操作记录并终止流程，发起人不能继续修改。

如果开启 `DINGTALK_NOTIFY_ENABLED=true`，函数会在完成写回和流程推进后发送额外钉钉工作通知。消息正文只包含标题、结论、风险统计、摘要、详情链接和 Request ID，不包含公文正文、AI 原始返回或任何密钥。

## 安全规则

- 日志只允许记录 `requestId`、状态和错误码
- 源流程单诊断字段只写脱敏后的流程动作元数据
- 不记录正文全文
- 不记录 AI 原始返回
- 不记录 `Client Secret`、`accessToken`、宜搭凭证
- 写入记录表和正式流程明细时不保存原文片段

## 打包

在本目录执行：

```powershell
tar -zcvf fn.tar.gz .\main.py .\requirements.txt
```

上传 `fn.tar.gz` 到 CHFAAS 函数并重新发布。

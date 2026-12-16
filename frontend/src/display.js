// Keep IDs in API calls and state. Visible text describes the product and the decision.
export const fields = {
  market:'销售市场', category:'商品品类', power_mode:'供电方式', declared_model:'申报型号',
  package_longest_edge_mm:'包装最长边', product_name:'商品名称', brand:'品牌', product_model:'商品型号',
  occluded:'遮挡', glare:'反光', blurred:'模糊', readable:'可读性', carrier:'标签载体',
  tag_connected:'附签与包装的连接情况', label_model:'标签上的商品型号', label_number:'标签上的材料编号',
  certificate_number:'证明文件上的材料编号', covered_models:'证明文件覆盖的型号',
  valid_from:'证明有效起始日', valid_until:'证明有效截止日', label_void:'标签作废状态',
  certificate_void:'证明作废状态',
}
const terms = {
  ...fields, attached_tag:'附签', outer_package:'外包装', certificate_pages:'证明文件',
  package_photos:'包装照片',tag_photos:'附签照片', 'B001.scope':'B001 适用范围',
  all_checks_satisfied:'各项要求均符合',carrier_not_allowed:'标签载体不符合包装尺寸要求',
  required_fact_unknown:'材料信息无法确认',required_field_missing:'缺少必要信息',
  rule_not_applicable:'不在规则适用范围内',label_number_invalid:'标签上的材料编号格式有误',
  certificate_number_mismatch:'证明与标签的材料编号不一致',certificate_date_invalid:'证明日期无效',
}
export function explain(text) {
  if (!text) return ''
  return String(text)
    .replace(/无法确认必要字段\s*([a-z_]+)/g, (_,key)=>'无法确认'+(fields[key]||'审核所需的信息'))
    .replace(/清晰完整的检查范围内缺少字段\s*([a-z_]+)/g, (_,key)=>'提交的材料中缺少'+(fields[key]||'必要信息'))
    .replace(/缺少申报字段\s*([a-z_, ]+)/g, (_,keys)=>'请补充'+keys.split(',').map(k=>fields[k.trim()]||'申报信息').join('、')+'。')
    .replace(/B001\.scope|\b[a-z]+(?:_[a-z]+)*\b/g, key=>Object.hasOwn(terms,key)?terms[key]:key)
}
const clauses = {scope:'适用范围',1:'标签型号与编号',2:'标签位置与附签连接',3:'证明编号与覆盖型号',4:'证明有效期',5:'材料作废与信息冲突',6:'判定顺序与处理方式'}
export function clause(code) {
  if (!/^B001\.(scope|[1-6])$/.test(code)) return code
  const key=code.split('.')[1]
  if (key==='scope') return 'B001 适用范围'
  return clauses[key] ? code+' · '+clauses[key] : code
}
export const when = t => t ? new Date(t).toLocaleString('zh-CN',{hour12:false}) : ''
export function product(item) {
  const d=item?.declaration || {}
  return [d.category, d.declared_model || item?.model].filter(Boolean).join(' · ') || '未填写商品信息'
}
export function caseLabel(item) {
  return [item?.shop_name, product(item), when(item?.created_at)||item?.review_date].filter(Boolean).join(' · ')
}
export const states = {
  starting:'启动中', not_started:'启动失败',queued:'排队中',collecting:'正在取证',
  evidence_ready:'证据已就绪',completed:'已完成',error:'执行失败',
}
export const decisions = {pass:'通过',reject:'驳回',ambiguous:'待人工复核',supplement:'要求补件'}
export function machine(run) {
  const result=run.result||run
  if(result.applicability==='not_applicable')return '规则不适用'
  return decisions[result.label]||states[run.state]||'等待审核'
}
export function outcome(run) {
  if(run.decision) return '人工复核 · '+decisions[run.decision]
  return run.origin?'待人工复核':machine(run)
}
export function runLabel(run) {
  return ['B001 '+run.rule_version,outcome(run),when(run.created_at)].filter(Boolean).join(' · ')
}

const issues = {
  invalid_tool_arguments:'模型返回的工具参数无效', provider_timeout:'本地模型响应超时',
  provider_unavailable:'本地 Ollama 服务暂不可用', provider_rejected:'本地模型拒绝请求',
  model_truncated:'模型响应超出长度限制', vision_provider_failed:'PaddleOCR 服务暂不可用',
  tool_budget_exceeded:'已达到工具调用次数上限',
  vision_invalid_fields:'识别结果不完整，未能核对材料信息',
  vision_invalid_json:'识别结果格式异常', vision_timeout:'图片识别超时',
  collection_incomplete:'部分材料还没有完成检查', tool_timeout:'检查材料超时',
  tool_budget:'已达到检查次数上限',invalid_evidence:'证据校验未通过',
  model_profile_changed:'审核期间模型配置发生变化',lease_expired:'任务中断，等待重新执行',
  model_timeout:'模型响应超时', audit_execution_error:'审核执行中断',
  support_index_unavailable:'知识库暂不可用，请稍后重试或选择人工客服。',
  case_not_found:'未找到这份申报，请刷新列表。',ticket_closed:'该咨询已结束，请发起新对话。',
  not_resubmittable:'当前申报暂不能补交，请查看最新复核结果。',
  material_count_or_page_mismatch:'请核对材料数量、类型和页码。',
  invalid_case:'请检查商品信息、审核日期和材料页码。',
  invalid_png:'PNG 数据或尺寸无效，请替换图片。',
  local_ocr_required:'识图服务未启用，请联系管理员。'
}
export const issueText = code => issues[code] || '审核未能完成，请检查执行记录。'
export function apiMessage(status,code){
  if (Object.hasOwn(issues,code)) return issues[code]
  if (status===401) return '登录已失效，请重新登录。'
  if (status===403) return '当前账号没有此操作权限。'
  if (status===404) return '未找到这条记录，请刷新后重试。'
  if (status===409) return '记录已更新，请刷新后再操作。'
  if (status===422) return '请检查填写的内容后重新提交。'
  return status>=500?'审核服务暂时不可用，请稍后重试。':'请求未完成，请稍后重试。'
}

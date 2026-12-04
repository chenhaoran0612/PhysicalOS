'use strict';
// ux04 (round 06, Q5-04): plain-language errors, classified by structure first.
//
//   1. The machine-readable `code` from the runtime / cloud / desktop body decides (table below).
//   2. Without a code, the HTTP status the device or cloud answered decides (`device_status`, else the
//      status of the desktop response when it is not the desktop's own 400).
//   3. Only then a few narrow text heuristics. They never turn numbers in a message ("x=500.0", "512 步")
//      into "服务内部出错", nor a parameter named timeout_s into "网络超时"; safety words come first.
//
// A safety refusal is never presented as a fault to retry: it says what was refused and what to change.
// Pure functions only (no DOM): tests/ux04_errors.cjs runs this file in a bare VM.

const UX_KIND_NAMES = {safety: '安全拒绝', param: '参数不符合要求', auth: '需要授权', state: '机器人当前状态不允许',
  sim: '仿真机器人的限制', network: '连接问题', service: '服务出错', account: '账户', notfound: '找不到', input: '请求不符合要求',
  skill: '技能包有误', pending: '还没有结果'};

const UX_RESET_RESTART = '如果一直这样：重启机器人上的运行时服务（急停锁存会保留），然后再确认现场安全、解除急停。仿真机器人可以直接点“重启仿真机器人”。';

// code → [kind, plain explanation, next steps...]
const UX_CODES = {
  // ---- safety refusals (runtime supervisor, latch, authorization) -- never "retry later"
  estop_latched: ['safety', '急停处于锁存状态，机器人不会执行任何动作。', '先在现场确认急停原因已排除、人员和设备安全', '然后点“解除急停”，再重新发起'],
  safety_rejected: ['safety', '机器人的安全监督器拒绝了这个动作（例如目标超出允许的工作区，或速度、步数超过上限）。这是安全保护，不是故障，原样重试也会被拒绝。', '展开“技术细节”看是哪一项超限', '修改参数，让动作落在允许范围内后再运行'],
  hardware_not_authorized: ['auth', '这个操作会让机器人运动，需要现场授权。', '确认机器人周围安全后，勾选“我确认……授权”再提交'],
  authorization_required: ['auth', '这个操作会让机器人运动（或可以再次运动），需要你在现场确认安全并授权。', '勾选表单下方的现场安全确认后再提交'],
  // Issue #42: a real robot runs an installed skill only after the on-site confirmation (brainos/skill_run.py).
  onsite_confirmation_required: ['auth', '这是一台真实的机器人，运行技能会让它真的运动。运行前需要确认现场有人看着它。', '确认现场有人看着机器人、周围没有人和障碍物、急停按钮够得着', '勾选表单下方的两项确认后再提交'],
  operator_required: ['auth', '这个操作需要平台运营人员的权限。', '请联系平台运营方'],
  // ux05 (Q6-11): the desktop's own record of a reset that was sent while the previous one still hangs. Not a
  // refusal (it may yet complete), so it must not say "被拒绝".
  // ux05-fix2 (Q7b-05): these base sentences hold for any runtime (a late reset may still release the latch);
  // uxClassify swaps in the "void after the limit" wording only when the robot advertises it (reset_expire).
  reset_pending: ['pending', '解除急停的请求已经发给机器人，但机器人上一次复位（例如起立）还在执行、一直没有完成，所以这次请求的结果要等它完成后才知道。注意：它一旦完成，急停可能自动解除，本体可能起立或动作——在此期间请保持远离。', '要取消：按“停止”（那次复位会失败，急停保持锁存）', UX_RESET_RESTART],
  reset_in_progress: ['safety', '机器人上一次“解除急停”（复位）还在执行，所以这次复位被拒绝了。注意：上一次复位一旦完成，急停可能自动解除，本体可能起立或动作——在此期间请保持远离。', '要取消那次复位：按“停止”（复位会失败，急停保持锁存）', UX_RESET_RESTART],
  conformance_running: ['state', '机器人正在做一致性测试。测试期间它拒绝其他来源的运动、技能运行和复位（停止始终可用）。', '等一致性测试结束后再试', '需要中断时，随时可以按“停止”'],
  stop_count_mismatch: ['safety', '解除急停期间机器人又被停止了一次，为了安全，急停继续保持锁存。', '重新确认现场安全', '再点一次“解除急停”'],
  stale_after_stop: ['safety', '这个请求是在“停止”之前发出的；停止之后它已经作废，不会执行。', '确认现场安全后重新发起'],
  joint_state_required: ['safety', '机械臂没有提供关节状态，运行时无法为关节动作限速，所以拒绝执行（安全设计）。', '在机器人接入程序（适配器）里提供 joint.state 后再试'],
  joint_names_required: ['safety', '机械臂没有声明关节名称和顺序，运行时无法对应每个关节来限速，所以拒绝执行（安全设计）。', '在适配器清单里按机械臂指令顺序声明 joint_names 后再试'],
  latched_motion: ['safety', '急停锁存后机器人仍在运动，运行时已再次发出停止。', '立即在现场确认机器人状态，必要时使用硬件急停'],
  runs_active: ['state', '机器人上还有技能在运行，这个操作需要等它结束。', '等当前技能结束，或先按“停止”'],
  busy: ['state', '机器人正忙（正在处理另一项操作）。', '稍等片刻再试'],
  // Issue #22: safety limits filled in per device (web/safety_limits.js)
  safety_limits_missing: ['safety', '这台设备还没有填写安全限值，所以它拒绝了这次会让机器人运动的操作。这是安全保护，不是故障。',
                          '在“我的机器人”里找到这台机器人，点“填写安全限值”', '填好后重新发起'],
  limits_out_of_range: ['param', '有一个值超出了这台设备允许的范围，设备没有接受，限值保持原样。', '按输入框下方写的范围修改后再保存'],
  limits_invalid: ['param', '这次填写的内容没有被接受：有一项缺了、不是有效的数字，或者不符合设备的要求。没有保存，限值保持原样。',
                   '看输入框下方的说明修改后再保存', '没有标出输入框时，展开“技术细节”看是哪一项'],
  set_by_required: ['input', '设备要求写明是谁填写的安全限值，这次请求里没有，所以没有保存。', '重新登录后再保存'],
  limits_not_saved: ['service', '设备没能把安全限值写进它自己的存储，限值保持原样。', '检查设备的磁盘空间和读写权限', '然后重新保存'],
  in_progress: ['state', '同样的操作正在进行中。', '等它完成后查看结果，不要重复提交'],
  install_busy: ['state', '机器人正在安装另一个技能或模型。', '等安装完成后再试'],
  conformance_busy: ['state', '机器人已经在做一致性测试。', '等当前测试结束'],
  // ---- 验证连接 (issue #16, brainos/connection_verify.py)
  verify_while_onboarding: ['state', '这台机器人正在接入（扫描硬件、调查、修复、读取设备档案，或应用启动后的第一次心跳检查还没结束），这时不能验证 SSH 连接。', '等它结束后再点“验证 SSH 连接”'],
  verify_in_progress: ['state', '这台机器人的 SSH 连接正在验证，上一次还没有结束。', '等这一次的结果出来'],
  outcome_unknown: ['state', '这个请求之前发出过，但结果没有得到确认；为安全起见不会重复执行。', '先在“实时状态”或现场核对机器人状态', '需要时重新打开表单，用新的请求再发起'],
  manifest_changed: ['state', '机器人的能力清单变了（例如换了驱动或配置），之前的检查结果不再适用。', '点“连接检查”重新读取能力', '重新做应用检查'],
  // ---- parameters
  param_out_of_range: ['param', '有一个参数超出了技能声明的允许范围，机器人拒绝运行。', '按提示把这个参数改到允许范围内'],
  // ux05 (Q6-08): each parameter refusal says what is actually wrong
  param_type: ['param', '有一个参数的类型不对（例如应该填数字却填了文字，或整数填了小数），机器人拒绝运行。', '按字段旁的提示改成正确的类型'],
  param_choice: ['param', '有一个参数不是技能允许的选项之一，机器人拒绝运行。', '从列表里选一个允许的选项'],
  param_length: ['param', '有一个参数的长度不对（例如数字的个数或文字的长短不符合技能的要求），机器人拒绝运行。', '按字段旁的提示修改长度'],
  param_required: ['param', '有必填的参数还没有填写，机器人拒绝运行。', '补上必填参数'],
  param_declaration_invalid: ['skill', '技能包本身的参数声明有误（例如默认值不在它自己声明的范围内），这不是你填写的问题，改参数也解决不了。', '联系技能作者修正 skill.json 并发布新版本', '拿到新版本后重新安装这个技能'],
  param_unknown: ['param', '填写了这个技能不认识的参数。', '删除多出来的参数，或改用表单填写'],
  invalid_parameter: ['param', '有一个参数的值不符合要求。', '按提示修改参数'],
  parameter_not_allowed: ['param', '填写了这个技能不接受的参数。', '删除多出来的参数，或改用表单填写'],
  // ---- simulated robots (ADR-011)
  simulated_only: ['sim', '真机不能从这里直接运行技能：真机需要先把技能编排成“机器人应用”，通过现场测试后再发布和启动，这样每次运动都有据可查。', '去“机器人应用”创建应用'],
  simulated_evidence: ['sim', '这是一台仿真机器人。仿真里的结果只能帮你发现问题，不能证明真机能安全工作，所以不能当作现场测试证据，也不能发布到设备——这是有意的安全设计，不是故障。', '要真正部署，请先接入一台真实机器人', '在真机上通过现场测试后再发布'],
  sim_failed: ['service', '仿真机器人没有启动成功。', '到“我的机器人”里重新启动它；仍失败时把技术细节发给技术支持'],
  // ---- compatibility / installation
  incompatible: ['input', '技能或应用与这台机器人的能力不匹配，机器人拒绝执行。', '在机器人详情里查看它具备的能力', '换一台合适的机器人，或修改技能的要求'],
  capability_not_provided: ['input', '机器人没有提供这一步需要的能力。', '在机器人详情里查看它具备哪些能力'],
  unknown_capability: ['input', '用到了能力标准里没有的能力名称。', '检查技能或应用里的能力名称'],
  skill_not_installed: ['input', '这个技能还没有安装到这台机器人上。', '在“我的机器人 → 能力与技能”里先安装技能'],
  validation_failed: ['input', '机器人端的执行前检查没有通过，这次请求没有执行。', '展开“技术细节”查看是哪一项没通过'],
  invalid_skill: ['input', '技能包的内容不符合规范。', '检查 skill.json 后重新安装'],
  invalid_skill_id: ['input', '技能编号不符合规范。', '检查技能编号'],
  invalid_package: ['input', '技能包格式不对。', '检查技能文件夹里的 skill.json'],
  package_ref_refused: ['input', '机器人拒绝从这个地址获取安装包。', '检查安装包地址，或改用本机文件安装'],
  version_immutable: ['input', '这个版本已经存在且内容不同；同一版本号不能覆盖。', '改一个新的版本号再安装'],
  exists: ['input', '同名的内容已经存在。', '换一个名称，或先删除旧的'],
  invalid_level: ['input', '一致性测试的级别填写不对。', '选择列表里给出的级别'],
  invalid_manifest: ['input', '机器人的能力清单格式不对。', '检查机器人接入程序（适配器）的清单'],
  invalid_conformance_report: ['input', '一致性测试报告无效或被改动过。', '重新运行一致性测试'],
  conformance_outdated: ['input', '一致性测试报告已经过期（机器人或适配器有变化）。', '重新运行一致性测试'],
  conformance_robot_mismatch: ['input', '一致性测试报告不是这台机器人的。', '用这台机器人重新运行一致性测试'],
  conformance_manifest_mismatch: ['input', '一致性测试时的能力清单和现在不一致。', '重新运行一致性测试'],
  conformance_unknown: ['input', '找不到这次一致性测试。', '重新运行一致性测试'],
  conformance_unsupported: ['input', '这台机器人的运行时不支持一致性测试。', '升级机器人上的运行时'],
  evidence_required: ['input', '发布前需要真机现场测试的证据。', '先在真机上通过现场测试'],
  field_acceptance_refused: ['input', '现场验收没有通过，不能继续。', '查看验收报告里的未通过项'],
  device_run_refused: ['input', '设备拒绝运行这个请求。', '展开“技术细节”查看原因'],
  // ---- models on the robot
  model_not_found: ['notfound', '找不到这个模型。', '检查模型名称，或先安装模型'],
  model_ambiguous: ['input', '有多个同名模型，无法确定用哪一个。', '用完整的模型编号指定'],
  model_in_use: ['state', '这个模型正在被使用，暂时不能改动。', '先停止使用它的技能'],
  models_by_adapter: ['input', '这台机器人的模型由厂商驱动管理，不能从这里安装。', '按厂商说明安装模型'],
  model_exists: ['input', '同名模型已经存在。', '换一个名称或版本'],
  model_not_hosted: ['input', '这个模型没有在平台上托管。', '选择平台已托管的模型'],
  n_unsupported: ['input', '这个模型服务不支持一次生成多个结果。', '去掉 n 参数后重试'],
  // ---- material library (issue #33): the cloud's refusals of an upload, and the desktop's own two
  unsupported_type: ['input', '这个文件的类型不在资料库接收的范围内，或者内容和它的后缀不符。', '只上传 Word、Excel、PDF、文本、URDF 文件或驱动安装包（zip、tar.gz、deb 等）', '完整的支持清单写在“资料库”页下方'],
  file_too_large: ['input', '这个文件超过了资料库的大小上限。', '文档和驱动安装包各自的上限写在“资料库”页下方'],
  material_exists: ['state', '资料库里已经有这份资料的这个版本，没有重复接收。', '不需要再上传；如果这是新版本，改版本号后再上传'],
  version_exists: ['state', '资料库里已有同名、同版本的资料，但内容和这个文件不同。', '如果这是新版本，改版本号后再上传', '如果要替换旧的，先删除旧资料'],
  library_quota_exceeded: ['state', '本组织在资料库里的空间或份数已经用完。', '删除不再需要的资料，或联系平台运营人员提高上限'],
  too_many_uploads: ['state', '本组织同时进行的上传已经达到上限。', '等正在进行的上传完成，或取消不再需要的上传'],
  storage_full: ['service', '云平台的存储空间不足，暂时不能接收文件。', '已经送到的部分保留着，稍后点“继续”', '一直这样请联系平台运营人员'],
  library_busy: ['state', '云平台正在核对其他文件，暂时没有轮到这一个。', '稍等片刻后点“继续”'],
  public_read_only: ['auth', '这是公共资料库里的资料：所有账号都能查看和下载，只有平台运营人员能修改、确认或删除。', '要用自己的版本，把文件另存一份上传到自己的资料库', '需要更正公共资料时，联系平台运营人员'],   // issue #78
  // ---- parsing results of the library (issue #34)
  parse_running: ['state', '这份资料还在解析，解析完才能修改或确认。', '稍等片刻后刷新'],
  parse_changed: ['state', '这份解析结果刚被修改过（可能是别人，也可能是重新解析），你的修改没有保存。', '刷新后在最新的结果上再改'],
  parse_incomplete: ['input', '还有必填的项目没有填写，不能确认。', '填写标出的项目，或把不适用的项目标为“不适用”'],
  invalid_parse_values: ['input', '填写的内容不符合要求，没有保存。', '展开“技术细节”查看是哪一项'],
  invalid_chunk: ['input', '发送的这一片数据和云平台预期的不一致。', '在“资料库”页点“继续”，或取消后重新上传'],
  chunk_digest_mismatch: ['input', '有一片数据在传输途中损坏了，云平台没有收下。', '点“继续”重新发送'],
  chunk_attempts_exceeded: ['state', '这次上传重发数据的次数太多，云平台不再接收。', '取消这次上传后重新上传'],
  octet_stream_required: ['input', '数据没有按二进制格式发送（程序问题）。', '刷新页面后重新上传'],
  chunks_missing: ['state', '还有一部分数据没有送到，不能完成上传。', '点“继续”补发缺少的部分'],
  digest_mismatch: ['input', '云平台收到的内容和这个文件的校验值不一致，文件没有保存。', '确认文件在上传过程中没有被修改，然后重新上传'],
  upload_not_open: ['state', '这次上传正在收尾，不再接收数据。', '稍等片刻后刷新“资料库”页'],
  upload_lost: ['state', '这次上传在云平台上的数据已经不在了。', '重新上传这个文件'],
  content_missing: ['notfound', '这份资料的文件已经不在云平台上。', '删除这条记录后重新上传'],
  // ---- driver packages from the library to a device (issue #31, brainos/package_fetch.py and package_delivery.py)
  package_not_usable: ['state', '这份安装包还没有标为“可用”，不能送到设备。', '资料要先解析，再由人确认；确认后再送'],
  package_not_deliverable: ['input', '只有驱动安装包可以送到设备，这份资料不是安装包。', '在“资料库”页选择一份驱动安装包'],
  package_other_device: ['input', '这份安装包属于另一台设备，不能送到这台机器人。', '在这台机器人的资料里上传它，确认可用后再送'],
  package_record_invalid: ['service', '云平台给出的这份资料的记录不完整，或者文件超过了可以送到设备的大小，没有取文件。', '在“资料库”页刷新后再试', '一直这样请删除这份资料后重新上传'],
  package_busy: ['state', '这个安装包正在取，或正在送往一台设备。', '等这一次结束后再试'],
  package_delivery_not_authorized: ['auth', '把安装包写到设备上需要你的确认。', '确认允许向这台设备写入文件后再开始'],
  package_fetch_interrupted: ['network', '从云平台取安装包时连接中断，没有取完。', '已取到的部分保留在这台电脑上', '网络恢复后重新开始，会从断开的地方接着取'],
  package_fetch_cancelled: ['state', '已按要求停止取安装包。', '已取到的部分保留在这台电脑上；重新开始会接着取'],
  package_content_changed: ['service', '云平台上这份安装包的内容和资料记录对不上，没有取。', '在“资料库”页刷新后再试', '一直这样请删除这份资料后重新上传'],
  package_checksum_mismatch: ['service', '取到的安装包和资料库记录的校验值不一致，已从这台电脑上删除，没有送往设备。', '再试一次会重新取', '仍然不一致说明云平台上的文件已损坏：删除这份资料后重新上传'],
  package_no_local_space: ['state', '这台电脑的磁盘空间不够放下这个安装包。', '腾出空间后重新开始；已取到的部分会接着用'],
  package_cache_unusable: ['service', '这台电脑上存放安装包的位置用不了（磁盘写不进去，或位置被别的东西占着）。', '检查磁盘空间和工作空间目录后重新开始；已取到的部分没有动'],
  package_send_interrupted: ['network', '向设备传送安装包时连接中断，没有传完。', '已传到设备的部分保留着', '连接恢复后重新开始，会从断开的地方接着传'],
  package_send_failed: ['state', '安装包没能放到设备上。', '展开“技术细节”查看原因（例如设备磁盘已满、目标位置被占用、设备上没有校验工具）'],
  package_device_checksum_mismatch: ['service', '安装包传到设备后，设备上算出的校验值和安装包不一致。设备上这次传送的内容已经清理，目标位置没有留下这个文件。', '重新送一次', '反复出现请检查设备的磁盘'],
  package_delivery_unverified: ['service', '没能确认设备上的文件就是资料库里的那个安装包，没有记为已送达。', '不要使用设备上的这个文件（位置见“技术细节”）', '重新送一次'],
  package_local_copy_changed: ['service', '这台电脑上核对过的安装包在送出之前被改动或替换了，没有送往设备。', '重新开始，会再从云平台取一次', '反复出现请检查是否有别的程序在改动工作空间目录'],
  cloud_login_required: ['account', '资料库保存在云平台，需要先登录云平台账户。', '在“云平台账户”页登录后再试'],
  cloud_unreachable: ['network', '连不上云平台。', '检查网络和云平台地址', '已经送到的部分保留着，恢复后点“继续”'],
  // ---- skills kept in the cloud (issue #43, brainos/cloud_skills.py and the cloud's skill library)
  skill_version_exists: ['state', '云端已经有这个技能的这个版本，但内容不同。版本发布后不能改。', '在 skill.json 里提高版本号后再发布'],
  skill_not_found: ['notfound', '找不到这个技能或这个版本：云端技能库里没有它，或者它没有装在这台机器人上。', '刷新后再看；需要时重新发布或重新安装'],
  skill_quota_exceeded: ['state', '本组织在云端技能库里的份数已经到上限。', '删除不再需要的版本后再发布'],
  invalid_skill_package: ['skill', '云平台没有接受这个技能包：它不符合技能包的规则。', '展开“技术细节”查看是哪一项', '改好 skill.json 或技能文件后重新发布'],
  skill_changed_since_preview: ['state', '技能的内容在预览之后变了，所以没有继续。', '重新预览，确认后再发布或安装'],
  skill_download_invalid: ['service', '从云端下载到的技能包不完整，或者不是所要的那个版本，没有装到机器人上。', '再试一次', '一直这样请删除云端的这个版本后重新发布'],
  skill_install_not_authorized: ['auth', '把技能装到机器人上需要你的确认。', '在兼容性说明下面点“确认安装到机器人”'],
  skill_preview_required: ['state', '这个版本还没有对这台机器人做过预检（或者应用重启过），所以没有安装。', '重新打开“安装到机器人”，看过兼容性说明后再确认'],
  skill_digest_mismatch: ['service', '下载到的技能包和云端记录的摘要不一致，没有装到机器人上。', '再试一次会重新下载', '仍然不一致请删除云端的这个版本后重新发布'],
  // ---- remote calls of a robot's skills (issue #43, brainos/remote_calls.py; the runtime and the open platform)
  remote_unsupported: ['state', '这台机器人的管理层还不支持远程调用。', '把机器人上的管理层更新到新版本后再设置'],
  remote_no_runtime: ['state', '这台机器人还没有连上管理层，读不到远程调用的设置。', '先让这台机器人通过连接检查'],
  remote_confirm_required: ['auth', '打开“允许远程调用”需要你的确认。', '在确认框里勾选并确认后再打开'],
  remote_switch_unconfirmed: ['state', '机器人没有确认这次修改，开关可能没有变。', '刷新后看开关现在的状态，需要时再改一次'],
  skill_changed: ['state', '这个技能在你确认之后被重新安装过，内容和确认时看到的不一样了，所以没有打开远程调用。', '列表已经重新读取；看过现在的技能后，需要的话再打开一次'],
  remote_not_saved: ['service', '机器人没能把这个开关写进它自己的存储，开关保持原样。', '检查机器人的磁盘空间和读写权限', '然后再改一次'],
  remote_not_allowed: ['auth', '机器人的主人没有为这个技能打开“允许远程调用”，所以这次远程调用被拒绝了。', '由主人在控制台的机器人页面里打开这个技能的开关'],
  device_not_found: ['notfound', '没有这台机器人，或者它不属于你的组织。', '核对机器人的编号'],
  device_offline: ['state', '这台机器人现在没有连上云平台，调用送不到它。', '确认机器人已开机、联网，并且配置了云端连接'],
  device_busy: ['state', '这台机器人正在运行另一个远程调用，同一时间只运行一个。', '等它结束后再调用'],
  call_in_progress: ['state', '这台机器人已经有一个没结束的远程调用。', '等它结束，或先取消它'],
  call_not_found: ['notfound', '找不到这次调用，可能编号不对，或者记录已经过了保留期。', '核对调用编号'],
  invalid_parameters: ['param', '调用的参数不符合技能的声明（多了、少了、类型或范围不对）。', '按技能的参数说明修改后再调用'],
  version_mismatch: ['state', '机器人上装的这个技能和调用所指的版本不是同一个。', '重新读取这台机器人的技能列表后再调用'],
  not_authorized: ['auth', '这次调用没有得到授权，机器人没有执行。', '由机器人的主人打开这个技能的“允许远程调用”'],
  rate_limited: ['state', '调用太频繁，云平台暂时不接受新的调用。', '稍等片刻后再调用'],
  invalid_sync: ['input', '机器人发给云平台的同步内容不符合约定（程序问题）。', '把机器人上的管理层更新到和云平台匹配的版本'],
  stop_pending: ['state', '停止请求已经发出，正在等机器人下一次同步时执行。', '几秒后查看机器人的状态；现场有危险时请直接使用硬件急停'],
  stop_not_found: ['notfound', '找不到这次停止请求。', '核对编号；需要停止时重新发起'],
  timeout: ['network', '这一步在时限内没有完成。', '检查网络后再试'],
  // what a remote call ended with, as the recent calls of a robot show it
  expired: ['state', '这次调用在时限内没有被机器人取走，已经作废，不会再执行。', '确认机器人在线后重新调用'],
  lost: ['state', '机器人在执行这次调用时失去了联系，结果不知道（不等于失败）。', '到现场或在“实时状态”里核对机器人做到了哪一步'],
  stopped: ['safety', '这次调用被“停止”中断了。', '确认现场安全、解除急停后才能再调用'],
  runtime_restarted: ['state', '机器人上的管理层在这次调用期间重启了，调用没有做完。', '核对机器人的状态后重新调用'],
  // ---- a robot's programs and scene data (issue #43, brainos/robot_bundle.py; "bundle" in the cloud library)
  not_parsed_kind: ['input', '程序和场景数据是原样保存的，不做解析。', '不需要解析；可以直接装到它所属的机器人上'],
  upload_kind_conflict: ['state', '云端有一次把同一个文件当作另一种资料、还没传完的上传，所以这一次没有开始。', '在“资料库”页取消那次没传完的上传后再试'],
  bundle_needs_device: ['input', '程序和场景数据必须属于一台机器人，这次上传没有说明是哪一台。', '从这台机器人的页面里收进云端'],
  model_kept_only: ['state', '这种格式（SDF、USD、STP）的机器人模型只保存在资料库里，仿真暂时用不了，不需要核对或确认。', '仿真要用 URDF 或 MJCF 模型'],   // issue #77
  bundle_not_authorized: ['auth', '读取或写入机器人上的目录需要你的确认。', '在确认框里勾选并确认后再开始'],
  bundle_no_ssh: ['state', '这台机器人没有保存 SSH 连接，程序和场景数据要经 SSH 读写。', '先通过 SSH 接入这台机器人'],
  bundle_directory_invalid: ['input', '填写的目录不能用。', '写成 ~/ 开头或完整路径，例如 ~/walk_programs；不能是主目录本身或存放登录凭据的位置'],
  bundle_directory_missing: ['notfound', '机器人上没有这个目录，或者登录账号进不去。', '核对目录的写法和权限后再试'],
  bundle_directory_refused: ['input', '这个目录不能整个收进云端（范围太大、在 ~/neuxmind-bundles 里，或者里面有设备文件、管道）。', '填写程序所在的那个目录'],
  bundle_too_large: ['input', '程序和场景数据超过了大小上限。', '把大文件移出这个目录后再试；运行记录（runs/）本来就不收'],
  bundle_pack_failed: ['service', '机器人没能把这个目录打成包。', '展开“技术细节”查看原因（例如有文件读不了、磁盘已满）'],
  bundle_device_unreachable: ['network', '连不上这台机器人，或者连接中途断了，这一步没有完成。', '在“我的机器人”里验证它的 SSH 连接', '恢复后重新开始'],
  bundle_fetch_interrupted: ['network', '从机器人取回打好的包时连接中断，没有取完。', '连接恢复后重新开始'],
  bundle_checksum_mismatch: ['service', '文件在路上和校验值对不上，所以没有继续。', '重新开始；反复出现请检查机器人的磁盘和网络'],
  bundle_cancelled: ['state', '已按你的要求停止。', '需要时重新开始'],
  bundle_send_failed: ['state', '这一份没能放到机器人上。', '展开“技术细节”查看原因（例如磁盘已满、位置被占用）'],
  bundle_not_bundle: ['input', '这份资料不是“程序和场景数据”，不能这样装到机器人上。', '在机器人页面的“程序和场景数据”里选择一份'],
  bundle_not_usable: ['state', '这份程序和场景数据还不能用，云平台还没有收完或核对完。', '稍等片刻后刷新'],
  bundle_other_device: ['input', '这份程序和场景数据是从另一台机器人收上来的，只对那台机器人的场地有意义。', '在它所属的那台机器人的页面里安装'],
  bundle_unsafe: ['safety', '这个包没有解到机器人上：它解不开，或者里面有会写到目录之外的路径、链接，或设备文件。机器人上没有留下解开的内容。', '重新从机器人收一份；目录里有指向目录之外的链接时先去掉'],
  bundle_occupied: ['state', '机器人上要用的位置被别的东西占着，没有覆盖它。', '登录机器人查看 ~/neuxmind-bundles 下同名的目录，挪开后再装'],
  bundle_extract_failed: ['service', '这个包送到了机器人上，但没能解开或没能把 current 指向它。', '展开“技术细节”查看原因', '重新开始，已经送到的部分不会重传'],
  bundle_busy: ['state', '这台机器人的程序和场景数据正在收或正在装。', '等这一次结束后再试'],
  // ---- request plumbing (desktop handles these; the user just reopens the form)
  request_id_required: ['input', '请求缺少编号（程序问题）。', '关闭对话框重新打开后再试'],
  request_id_reused: ['input', '这个请求编号已经用过，为避免重复执行被拒绝。', '关闭对话框重新打开后再试'],
  bad_request: ['input', '机器人拒绝了这个请求：请求内容不符合要求。', '展开“技术细节”查看原因'],
  invalid_request: ['input', '请求内容不符合要求。', '展开“技术细节”查看原因'],
  conflict: ['state', '机器人当前的状态不允许这个操作。', '展开“技术细节”查看原因'],
  error: ['input', '机器人拒绝了这个请求。', '展开“技术细节”查看原因'],
  payload_too_large: ['input', '提交的内容太大。', '减小内容后再试'],
  content_not_allowed: ['input', '内容不被允许。', '修改内容后再试'],
  secret_in_card: ['input', '内容里像是包含了密钥或密码，为安全起见被拒绝。', '去掉密钥后再提交'],
  reason_required: ['input', '这个操作需要填写原因。', '填写原因后再提交'],
  robot_required: ['input', '这个操作需要先选择机器人。', '选择一台机器人后再试'],
  // ---- not found / not supported
  not_found: ['notfound', '对方没有找到要操作的对象（可能已被删除）。', '刷新页面后再试'],
  evaluation_not_found: ['notfound', '找不到这次测试。', '刷新后查看测试记录'],
  release_not_found: ['notfound', '机器人上找不到这个发布版本。', '重新发布应用'],
  conformance_not_found: ['notfound', '找不到这次一致性测试。', '刷新后查看'],
  robot_not_found: ['notfound', '找不到这台机器人。', '检查机器人地址或重新添加'],
  runtime_not_found: ['notfound', '找不到机器人运行时。', '确认机器人上已安装并启动运行时'],
  adapter_not_found: ['notfound', '找不到这个适配器。', '检查适配器名称'],
  unknown_template: ['notfound', '找不到这个模板。', '选择列表里给出的模板'],
  unknown_provider: ['notfound', '不认识这个模型服务商。', '选择支持的服务商'],
  no_package: ['notfound', '没有可下载的安装包。', '联系提供方'],
  not_implemented: ['notfound', '机器人上的运行时还不支持这个功能。', '升级机器人上的运行时'],
  runtime_unsupported: ['notfound', '机器人上的运行时版本不支持这个操作。', '升级机器人上的运行时'],
  ros2_unavailable: ['notfound', '这台电脑或机器人上没有可用的 ROS 2 环境。', '安装并加载 ROS 2 后再试'],
  // ---- service / adapter faults (real faults: retry is reasonable)
  // ux05 (Q6-08): the desktop's own 500 -- the operation may or may not have reached the robot. Never "retry".
  desktop_internal_error: ['service', '本机 NeuxMind 后台处理这个操作时出错了，操作有没有执行无法确认。', '先在“实时状态”或现场核对机器人状态，再决定要不要重新发起', '如果一直出现，把技术细节发给技术支持'],
  payload_too_deep: ['input', '提交的内容嵌套层数太多，没有执行。', '简化参数后再提交'],
  internal_error: ['service', '对方服务内部出错了。可以稍后重试；如果一直出现，请把技术细节发给技术支持。', '稍后重试'],
  adapter_fault: ['service', '机器人驱动（适配器）出错，或返回了不符合规范的数据。', '在现场核对机器人状态', '把技术细节发给适配器的开发者'],
  adapter_load_failed: ['service', '适配器加载失败。', '检查适配器代码与依赖'],
  adapter_incomplete: ['input', '适配器还没有实现必需的功能。', '补全适配器后再试'],
  adapter_ambiguous: ['input', '找到多个可用的适配器，无法确定用哪一个。', '明确指定适配器'],
  install_failed: ['service', '安装没有成功。', '展开“技术细节”查看原因'],
  bad_response: ['service', '对方返回的数据格式不对。', '把技术细节发给技术支持'],
  upstream_stream_error: ['service', '模型服务的输出中断了。', '稍后重试'],
  email_send_failed: ['service', '邮件没有发送成功。', '稍后重试'],
  email_sender_not_configured: ['service', '平台还没有配置发信服务。', '联系平台运营方'],
  config_error: ['input', '配置文件有错误。', '检查配置后重试'],
  scaffold_invalid: ['input', '生成接入程序的输入不完整或有误。', '检查能力映射后重试'],
  unsafe_scaffold_input: ['safety', '生成接入程序的输入里有不安全的内容，已拒绝。', '检查输入内容'],
  port_in_use: ['state', '端口已经被占用。', '换一个端口，或关闭占用它的程序'],
  already_running: ['state', '已经在运行了。', '无需重复启动'],
  stream_consumed: ['input', '数据流已经被读取过（程序问题）。', '重新发起请求'],
  wait_timeout: ['state', '等待结果超时，但操作本身可能仍在进行。', '稍后查看结果，不要重复提交'],
  // ---- connectivity (desktop-side codes from brainos/connector.py)
  device_timeout: ['network', '机器人（接入服务）没有在时限内回应，这次操作的结果未知；结果未知的操作不会自动重试。', '先在“实时状态”或现场核对，再决定是否重试'],
  device_unreachable: ['network', '连不上机器人的接入服务：它可能没有启动，或者地址、端口不对。', '确认机器人上的运行时服务正在运行', '点“连接检查”'],
  connection_failed: ['network', '连接失败。', '确认对方服务正在运行、地址正确'],
  // ---- issue #17: the management layer reached over the robot's SSH connection (brainos/runtime_link.py).
  // None of these requests was sent: nothing happened on the robot, so there is nothing to check on site.
  device_link_down: ['network', '到机器人的 SSH 通道断开了，平台正在自动重连。这次请求没有发出，机器人上什么都没有发生。', '等卡片上“管理层”一行回到“已连通”后再试，不需要手工操作', '一直连不上时，看卡片上的心跳状态和原因'],
  device_link_refused: ['network', '机器人（或跳板机）拒绝了 SSH 登录，平台已停止自动重连，以免账号被锁。这次请求没有发出。', '在“配置连接”里核对用户名、密码或密钥，以及主机指纹', '改好后，在卡片“管理层”一行点“重试”'],
  device_link_slow: ['network', '到机器人的 SSH 通道还在，但机器人在时限内没有应答（网络可能很慢）。这次请求没有发出，机器人上什么都没有发生。', '稍等片刻再试', '网络一直很慢时，看卡片上的心跳状态'],
  device_service_down: ['state', 'SSH 能连上机器人，但机器人本机的管理层端口没有程序在监听：管理层可能还没有安装，或者没有启动。这次请求没有发出。', '在机器人上启动管理层（运行时）', '然后点“连接检查”'],
  device_forward_forbidden: ['state', '机器人的 SSH 服务不允许转发连接，平台到不了机器人本机的管理层服务。这次请求没有发出。', '请管理员在机器人的 sshd 配置里允许转发（AllowTcpForwarding 设为 local 或 yes），并重启 SSH 服务', '然后点“连接检查”'],
  device_link_not_configured: ['state', '这台机器人还没有经 SSH 接入管理层，或者接入已经被移除。', '在机器人卡片上点“接入管理层”'],
  runtime_token_not_found: ['input', '没有在机器人上读到管理层的令牌。标准安装的令牌文件是 ~/neuxmind/edge-token，SSH 登录的账号要能读它。', '确认管理层装在 SSH 登录的这个账号下', '或者在“令牌”里手工填写，再提交'],
  // ---- issue #19: installing the management layer from the console (brainos/runtime_install.py, runtime_package.py).
  // Each of these was refused before anything was sent to the robot.
  install_package_missing: ['service', '这个控制台没有带管理层的安装包，没法安装。', '重新安装桌面应用；在源码里运行时，先运行 scripts/build_device_package.py'],
  install_package_damaged: ['service', '控制台自带的管理层安装包不完整或被改动过，没有发给机器人。', '重新安装桌面应用'],
  install_in_progress: ['state', '这台机器人正在安装（或清理）管理层，上一次还没有结束。', '等它结束，或在安装窗口里先停止'],
  install_body_unsupported: ['input', '这台机器人的本体类型没有对应的仿真本体，管理层装不上。', '把本体类型改成四足机械狗、轮足机器狗或机械臂'],
  install_choice_invalid: ['input', '对设备上已有的管理层，这种处理方式不可用。', '重新打开“安装管理层”，按窗口里列出的方式选择'],
  install_login_refused: ['network', '机器人（或跳板机）拒绝了 SSH 登录，安装停下了，没有反复重试（以免账号被锁）。', '核对卡片上“配置连接”里的账号、密码或私钥后再安装'],
  install_unreachable: ['network', '安装途中连不上机器人，等到了时限。设备上已经开始的那一步会在设备上继续做完。', '网络恢复后再点“安装管理层”，会接着已经做完的部分'],
  install_nothing_to_clean: ['state', '这台机器人没有需要清理的安装记录：上一次安装没有在设备上留下这个控制台的东西。', '不需要清理'],
  // ---- issue #38: a robot's body (brainos/robot_body.py) and putting its device configuration on the robot.
  body_settings_invalid: ['input', '本体设置里有一项填得不对：ROS 2 环境文件和中间件配置文件要是机器人上的绝对路径，域编号是 0–232 的整数。', '按提示改正；不确定就点“从机器人读取”'],
  body_config_invalid: ['input', '本体配置不能用：它不是合法的 JSON，或者里面有管理层不认识的内容。什么都没有保存，也没有发给机器人。', '按提示里指出的位置改正，再点“检查并预览”'],
  body_detect_failed: ['network', '没能从机器人读到它的 ROS 2 情况。机器人上什么都没有改。', '确认机器人的 SSH 连接可用后再点“从机器人读取”，或者自己填'],
  body_apply_not_real: ['state', '这台机器人的本体是仿真本体，没有要放到机器人上的本体配置。', '在“本体设置”里选真实本体'],
  body_apply_reinstall: ['state', '本体的种类或 ROS 2 环境改过了，这些只有重新安装管理层才会生效。', '点“安装管理层”，选“删除后重新安装”'],
  body_apply_no_install: ['state', '机器人上没有和这个控制台同一版本的真实本体管理层，本体配置没有地方放。机器人上什么都没有改。', '先点“安装管理层”'],
  install_body_unread: ['state', '机器人上原来的管理层有自己的 ROS 2 设置或地点配置，这次没能读回来，而“本体设置”里什么都没填。为了不把它们弄丢，没有删除，机器人上什么都没有改。', '在“本体设置”里点“从机器人读取”或导入本体配置并保存，再重新安装'],
  install_body_missing: ['service', '机器人上缺少这次安装要用的本体设置或本体配置（上传没有完成）。', '重新点“安装管理层”'],
  // ---- issue #20: starting the management layer at boot (brainos/runtime_autostart.py). Nothing ran as root for any of these.
  autostart_not_installed: ['state', '这台机器人还没有用控制台安装管理层，没有可以开机自启的东西。', '先点“安装管理层”'],
  autostart_not_console: ['state', '机器人上的管理层不是这个控制台装的，控制台不给它设开机自启。', '要开机自启，点“安装管理层”选“删除后重新安装”'],
  autostart_nothing_to_remove: ['state', '没有找到这台机器人开机自启的记录，也没有这个控制台装的管理层。', '不需要取消'],
  autostart_not_waiting: ['state', '现在没有在等你确认开机自启：可能已经超时、被停止，或者已经确认过。', '重新打开窗口看最新的状态'],
  autostart_plan_changed: ['state', '要执行的内容已经变了，这次确认没有被采用。', '按窗口里最新列出的内容再确认'],
  autostart_answer_invalid: ['input', '只能选择“确认执行”或“不设开机自启”。', '重新选择'],
  autostart_password_missing: ['input', '这台机器人的 sudo 需要密码。', '输入这个账号的 sudo 密码（只用这一次，不保存）'],
  autostart_password_invalid: ['input', 'sudo 密码要是一行字，不能有换行，最长 256 个字符。', '重新输入'],
  // ---- login / account / cloud
  unauthorized: ['account', '登录状态已失效，或访问令牌不对。', '重新登录，或检查访问令牌'],
  not_logged_in: ['account', '还没有登录云平台账户。', '先登录云平台账户'],
  access_token_unavailable: ['account', '拿不到访问令牌。', '重新登录云平台账户'],
  invalid_token: ['account', '访问令牌无效。', '检查或重新生成访问令牌'],
  invalid_api_key: ['account', 'API 密钥无效。', '检查密钥是否填写正确'],
  invalid_credentials: ['account', '邮箱或密码不对。', '重新输入，或找回密码'],
  invalid_session_token: ['account', '会话已失效。', '重新登录'],
  session_expired: ['account', '会话已过期。', '重新登录'],
  session_required: ['account', '需要先登录。', '登录后再试'],
  session_closed: ['state', '这次助手会话已经结束。', '新建一次会话'],
  session_busy: ['state', '这次会话正在处理上一条请求。', '稍等片刻再试'],
  session_overage_locked: ['account', '这次会话的用量超出预留，已被锁定。', '在“用量与账单”里处理超额后再继续'],
  overage_resolved: ['state', '超额已经处理过了。', '无需再次操作'],
  email_taken: ['account', '这个邮箱已经注册过。', '直接登录，或找回密码'],
  email_unverified: ['account', '邮箱还没有验证。', '打开验证邮件里的链接'],
  email_pending_verification: ['account', '邮箱正在等待验证。', '打开验证邮件里的链接'],
  email_pending_claim: ['account', '这个邮箱正在等待认领。', '按邮件提示完成认领'],
  already_verified: ['account', '邮箱已经验证过了。', '直接登录'],
  verification_token_invalid: ['account', '验证链接无效。', '重新发送验证邮件'],
  verification_token_expired: ['account', '验证链接已过期。', '重新发送验证邮件'],
  verification_wrong_account: ['account', '这个验证链接属于另一个账户。', '用对应的账户登录后再打开'],
  recovery_token_invalid: ['account', '找回密码的链接无效。', '重新申请找回密码'],
  recovery_token_expired: ['account', '找回密码的链接已过期。', '重新申请找回密码'],
  not_member: ['account', '你不是这个组织的成员。', '请管理员邀请你'],
  invalid_scope: ['account', '申请的权限范围无效。', '检查权限范围'],
  scope_missing: ['account', '缺少需要的权限。', '重新授权并勾选所需权限'],
  // ---- the open platform and what applications share with it (issue #94, brainos/open_platform.py, cloud/neuxmind_cloud/open_workspace.py)
  open_confirm_required: ['auth', '这一步需要你确认后才会执行。', '在弹出的窗口里确认后再试'],
  open_records_left: ['service', '共享已经关闭，但云平台上已同步的记录没能删除。', '登录打开共享时用的云平台账户，打开共享再停止一次'],
  open_account_changed: ['account', '云平台账户换了，向开放平台的共享已经关闭。', '需要的话在“开放平台”页为现在的账户重新打开共享'],
  workspace_kind_unknown: ['param', '开放平台没有这个种类的共享记录。', '按接口文档里列出的种类填写'],
  workspace_record_not_found: ['param', '没有这条共享记录：它没有被共享，或不属于这个账号。', '在“开放平台”页确认共享已打开并同步过'],
  invalid_record: ['param', '有一条共享记录的内容不合规，云平台没有接收。', '把技术细节发给开发人员'],
  workspace_full: ['quota', '这个种类的共享记录已经到了云平台的上限。', '删除不再需要的记录后再同步'],
  scope_escalation: ['account', '不能申请比原来更高的权限。', '使用原有权限范围'],
  api_key_required: ['account', '设备上报只接受 API Key，登录后的会话不能代替设备上报。', '在云平台创建一把只带上报权限的 Key，放到设备上'],
  invalid_report: ['input', '设备上报的内容格式不对，云平台没有收下。', '把设备上的管理层升级到和云平台匹配的版本'],
  too_many_devices: ['state', '这个组织上报过的设备数量已经到上限。', '在云平台撤掉不再使用的设备后再试'],
  tool_not_allowed: ['account', '这个工具没有被允许使用。', '在助手工具设置里允许它'],
  upstream_not_allowed: ['account', '不允许连接这个上游服务。', '选择平台允许的服务'],
  provider_mismatch: ['input', '模型服务商与配置不一致。', '检查模型配置'],
  pricing_not_session_compatible: ['input', '这个计费方式不支持会话使用。', '选择支持会话的方案'],
  entitlement_required: ['account', '还没有开通这项服务。', '在云平台开通后再试'],
  already_entitled: ['account', '已经开通过了。', '无需重复开通'],
  insufficient_credits: ['account', '余额或额度不足。', '在“用量与账单”里充值或申请额度'],
  order_not_payable: ['account', '这个订单当前不能支付。', '刷新订单状态'],
  amount_mismatch: ['account', '金额与订单不一致。', '刷新后重新确认金额'],
  already_settled: ['account', '已经结算过了。', '无需重复结算'],
  nothing_to_charge: ['account', '没有需要扣费的用量。', '无需操作'],
  reservation_not_held: ['account', '预留的额度已经释放。', '重新发起'],
  ledger_conflict: ['state', '账本记录冲突（同时有别的操作）。', '刷新后再试'],
  // Issue #32: the platform's list of body types (brainos/body_types.py, web/body_types.js)
  body_type_required: ['input', '这台设备还没有从本体类型清单里选类型。', '在“本体类型”里选一个类型后再提交'],
  // Issue #48: a robot's brand and model; applications and skills belong to one brand and model (brainos/robot_model.py).
  robot_model_required: ['input', '还缺这台机器人的品牌和型号：设备没有上报，需要填写。', '填写品牌和型号（两项要一起填）后再提交'],
  robot_model_invalid: ['input', '品牌或型号的写法不对。', '每项最多 100 个字符，不要有换行以外的控制字符'],
  robot_model_from_device: ['input', '这台机器人的品牌和型号是设备自己上报的，不能手工修改。', '要改的话，请修改设备端接入程序上报的品牌和型号，再做一次连接检查'],
  robot_model_missing: ['input', '这台机器人还没有填写品牌和型号。', '先在“我的机器人”里给它填写品牌型号，再回来操作'],
  app_other_model: ['input', '这个应用属于另一个品牌型号的机器人，不能用在这台机器人上。', '换一台同品牌型号的机器人，或为这种机器人另建一个应用'],
  // Issue #50: a task binds applications of one brand and model.
  task_other_model: ['input', '这个任务已经固定为另一个品牌型号：只能绑定同一品牌型号的应用。', '换一个同品牌型号的应用；或解除这个任务的全部应用后，再绑定这个品牌型号的'],
  task_robot_other_model: ['input', '这个任务已经绑定了另一个品牌型号的应用，不能改用这台机器人。', '先在任务页面解除这些应用的绑定，再更换机器人；或选一台同品牌型号的机器人'],
  task_app_missing: ['input', '找不到这个应用，它可能已经不在了。', '刷新页面，再从「机器人应用」里选'],
  app_no_robot: ['input', '现在没有可以使用这个应用的机器人：它所属品牌型号的机器人都不在了。', '在“我的机器人”里接入一台这个品牌型号的机器人'],
  // Issue #68: an application is created for a task; a skill the robot lacks is installed before an on-site test.
  app_task_required: ['input', '创建应用要先选一个任务：应用是为任务准备的。', '在表单里选一个任务；还没有任务就先到「工作台」新建一个'],
  skill_auto_install_failed: ['device', '应用里有一个技能还没有装到这台机器人上，自动安装没有成功。', '看下面的原因；处理后再做一次现场测试，或在“我的机器人”里手动安装这个技能'],
  skill_other_model: ['input', '这个技能属于另一个品牌型号的机器人，不能用在这里。', '换成这个品牌型号自己的技能，或为它另外登记、发布一份'],
  skill_product_required: ['input', '还没有选择这个技能是给哪个品牌型号的机器人用的。', '选择品牌型号后再发布'],
  skill_product_missing: ['input', '云端的这个版本还没有说明给哪个品牌型号用。', '在“技能发布”页打开它的版本列表，点“指定品牌型号”'],
  skill_product_set: ['input', '这个版本已经属于一个品牌型号，不能改到另一个。', '给另一种机器人用，请换一个版本号重新发布'],
  invalid_product: ['input', '品牌和型号要一起给，每项最多 100 个字符。', '检查后重新提交'],
  body_type_unknown: ['notfound', '清单里已经没有这个本体类型了，可能刚被删除。', '刷新页面后重新选择'],
  body_type_builtin: ['state', '这是内置的本体类型，不能删除。'],
  body_type_in_use: ['state', '还有设备在用这个本体类型，所以不能删除。', '先把这些设备改成别的类型，或删除这些设备', '然后再删除这个类型'],
  body_type_sim_fixed: ['sim', '仿真机器人的本体类型由它的仿真种类决定，不能修改。'],
  body_type_name_taken: ['input', '已经有同名的本体类型。', '换一个名称后再添加'],
  body_type_name_invalid: ['input', '类型名称不符合要求：需要 1–40 个字符，不能有换行或看不见的字符。', '改一个名称后再添加'],
  body_type_limit: ['state', '清单里添加的本体类型已经到上限了。', '先删除不用的类型，再添加'],
  body_type_template_invalid: ['input', '状态机模板标识的写法不对。', '只用小写字母、数字、点、下划线或连字符，并以字母或数字开头'],
  body_type_interfaces_required: ['input', '本体类型至少要有一个应有的运控接口。', '勾选至少一个接口后再添加'],
  body_type_interface_unknown: ['input', '选的接口里有一个不是标准能力编号。', '从列表里勾选接口后再添加'],
  // Issue #51: the library by brand and model (brainos/model_library.py) and MuJoCo simulation environments (brainos/mujoco_sim.py).
  package_other_model: ['input', '这份安装包属于另一个品牌型号的机器人，不能送到这台机器人上。', '在“资料库”里找这台机器人品牌型号的安装包', '如果只是标错了，在“资料库”里给它“改品牌型号”'],
  sim_no_product: ['input', '这个应用还没有品牌型号，不知道该用哪种机器人的模型来仿真。', '先给它的机器人填写品牌和型号'],
  sim_no_robot_model: ['input', '这个品牌型号还没有可用的机器人模型（URDF），仿真需要它。', '在“资料库”的“机器人模型”里上传 URDF，或带网格文件的压缩包', '核对解析出的关节和上限后，确认为可用'],
  sim_family_unsupported: ['input', '这一版的仿真只支持四足、轮式、人形和机械臂这几种本体。', '换成支持的本体类型的机器人再做仿真'],
  sim_engine_missing: ['service', '这个安装里没有 MuJoCo 仿真引擎，不能做仿真。', '安装带仿真引擎的版本'],
  sim_model_invalid: ['input', '这份机器人模型不能用于仿真。', '按提示修正 URDF 或压缩包，重新上传并确认'],
  sim_check_failed: ['service', '这个仿真环境没有通过检查：MuJoCo 没能把它建立起来，或运行时不稳定。', '看技术细节里的原因', '重新生成环境，或修正机器人模型后再试'],
  sim_scene_busy: ['state', '这个应用已经有一个环境正在生成或检查。', '等它结束后再生成新的'],
  sim_agent_failed: ['service', '工程助手没有写出仿真环境的描述。', '点“查看过程”看它停在哪里', '重新生成，或先用空场地'],
  sim_scene_invalid: ['service', '工程助手写出的环境描述不符合格式，没有采用。', '重新生成；可以在补充说明里把要求写得更具体'],
  sim_scene_not_ready: ['state', '这个环境还没有检查完，或者还没有被确认，暂时不能用。', '等检查结束后看预览并确认'],
  sim_scene_in_use: ['state', '有仿真机器人正在使用这个环境。', '先在“我的机器人”里删除那台仿真机器人'],
  sim_profile_unknown: ['input', '没有选要添加的型号。', '在“添加仿真机器人”里选择类型、品牌和型号'],
  // Issue #66: 仿真试运行 by task (brainos/task_sim.py).
  task_sim_no_product: ['state', '这个任务还没有确定品牌型号，不知道要仿真哪一种机器人。', '到任务页面给它绑定一个应用，或选择它用的机器人'],
  task_sim_not_built: ['state', '这个任务还没有仿真环境，或它的仿真机器人还没有启动。', '先构建一次仿真环境，再点“进入仿真”'],
  task_sim_no_package: ['state', '这台电脑上没有这个技能的技能包，装不到仿真机器人上。', '点“安装技能”，从示例或技能文件夹安装'],
  sim_profile_unavailable: ['state', '这个型号现在不能添加：这个安装里没有它的机器人模型，或没有仿真引擎。', '换一个型号，或安装带有这个型号的版本'],
  // Issue #63: the Microduck's skill models (brainos/duck_kit.py).
  duck_script_missing: ['state', '这个安装里没有这只小鸭的演出流程，不能建立演出任务。', '换一个带演出流程的安装包'],
  duck_real_missing: ['state', '这个安装里没有这只小鸭的真机运行记录。', '换一个带真机运行记录的安装包'],
  duck_real_robot_missing: ['state', '账号里还没有这只小鸭的真机，真机运行记录没有地方挂。', '先在「我的机器人」里接入真机，再建立一次'],
  duck_real_not_linked: ['state', '这台真机还没有接入管理层，表演文件和技能送不过去。', '在「我的机器人」里给它安装管理层，装好后再来一次'],     // issue #104
  duck_real_wrong_body: ['state', '这台真机上的管理层装的是仿真本体，不会让机器人动。', '在「我的机器人」里重新安装管理层，选「删除后重新安装」'],
  duck_show_missing: ['state', '这个安装里没有这个技能模型，或这个仿真小鸭添加得比它早。', '换一个有模型包的节目，或重新添加一个仿真小鸭'],
  duck_package_changed: ['state', '这个技能模型包不是登记的那一份，没有使用。', '请安装完整的版本；自己构建时重新运行 scripts/duck_kit.py'],
  duck_package_invalid: ['state', '这个技能模型包打不开或内容不完整。', '请安装完整的版本'],
  duck_evidence_invalid: ['state', '这个技能模型包里的训练记录和它自己的校验清单对不上。', '请安装完整的版本'],   // issue #79
  duck_robot_unknown: ['state', '没有找到这个仿真小鸭。', '回到「我的机器人」确认它还在，或重新添加一个'],
  duck_not_running: ['state', '这个仿真小鸭没有在运行。', '在「我的机器人」里启动它，再运行技能模型'],
  duck_seed_invalid: ['input', '起姿编号需要是 0 到 4294967295 之间的整数。', '改成范围内的整数再试'],
  // Issue #71: the model library (brainos/model_hub.py, model_hub_files.py).
  hub_model_unknown: ['state', '没有找到这个模型。', '回到「模型库」确认它还在'],
  hub_version_unknown: ['state', '没有找到这个模型的这一版。', '回到模型的页面，重新选择版本'],
  hub_set_unknown: ['state', '没有找到这个分类的评测集或训练集。', '在「训练与测试数据」里确认它还在，并且和模型是同一个分类'],
  hub_round_unknown: ['state', '没有找到这一轮改进。', '回到「训练与改进」重新进入这个模型'],
  hub_round_open: ['state', '这个模型有一轮改进还没有结束。', '先采纳、不采纳或放弃那一轮，再开始新的一轮'],
  hub_round_state: ['state', '这一轮现在不是做这一步的时候。', '按页面上当前的步骤往下做'],
  hub_eval_unknown: ['state', '没有找到这次评测。', '回到模型的页面查看评测记录'],
  hub_eval_busy: ['state', '这个仿真小鸭正在跑另一次评测。', '等它结束，或先停止那次评测'],
  hub_eval_not_runnable: ['state', '这一版不能在这台电脑的仿真里评测。', '上传的模型文件和其他分类的模型，请导入评测结果'],
  hub_duck_needed: ['input', '要先选择一个正在运行的仿真小鸭。', '在「我的机器人」里添加并启动仿真小鸭'],
  hub_training_missing: ['state', '训练项目的评估记录里没有这一版。', '核对这一版的训练轮次和更新次数，或手动导入评测结果'],
  hub_skill_unknown: ['state', '没有找到这个技能。', '在「机器人应用 → 技能」里确认它还在'],
  hub_skill_other_model: ['state', '这个技能属于另一个品牌型号。', '选同一品牌型号的技能'],
  hub_builtin: ['state', '随应用带来的内容不能删除。', '可以另外新建自己的'],
  hub_in_use: ['state', '它正在被使用，现在不能删除。', '等正在进行的改进或评测结束；用过的评测集和训练集要留着'],
  hub_file_unknown: ['state', '没有找到这个文件，或者它已经用在别处了。', '重新选择文件上传'],
  hub_upload_unknown: ['state', '这次上传已经不在了。', '重新选择文件上传'],
  hub_upload_order: ['state', '上传的顺序乱了。', '重新选择文件上传'],
  hub_upload_busy: ['state', '同时在上传的文件太多了。', '等正在上传的文件传完再试'],
  hub_upload_space: ['state', '这台电脑的磁盘空间不够放这个文件。', '腾出磁盘空间后再上传'],
  hub_upload_size: ['state', '收到的内容和文件本身的长度不一致。', '重新选择文件上传'],
  // Issue #76: a round's candidate chosen from the model's history (brainos/model_hub_history.py).
  hub_candidate_start: ['input', '这一版是这一轮的起点，不能当候选。', '选一个别的版本或模型文件'],
  hub_history_unknown: ['notfound', '训练项目里没有这个模型文件了。', '关掉对话框重新打开，从最新的列表里选'],
  hub_history_unavailable: ['network', '读不到训练项目的模型文件。', '打开这台电脑上的训练看板后再试，或者上传模型文件'],
  hub_history_mismatch: ['service', '取到的模型文件和训练看板记下的不一致，没有保存。', '稍后再试；训练项目可能正在改写这个文件'],
};

// Codes that start like these are parameter refusals even when not listed (e.g. a new runtime code).
const uxIsParamCode = c => /^param(eter)?_/.test(c);
const UX_PARAM_GENERIC = ['param', '有一个参数不符合技能的要求，机器人拒绝运行。', '按提示修改参数'];

// ux05 (Q6-08): why a reset failed with estop_latched (runtime `cause`, INTERFACES §8).
const UX_RESET_CAUSES = {
  latch_guard_reset_grace: ['safety', '解除急停时，机器人起立/复位的动作超过了允许的时间仍在运动，锁存守护为安全起见再次停止了它，急停继续保持锁存。这不是你的操作有误。', '在现场确认机器人状态和周围安全，再点一次“解除急停”', '如果每次都这样：请适配器开发者检查复位动作，或调大锁存守护的复位宽限（reset_grace_s）'],
  // ux05-fix2: the robot voided a reset that returned after the limit the desktop sent (expire_s, INTERFACES §9.1).
  reset_expired: ['safety', '这次复位用的时间超过了时限，机器人已把它作废，急停继续保持锁存。这是为了不让一次没人等着的复位自己解除急停。', '在现场确认机器人状态和周围安全', '需要时再点一次“解除急停”', '如果每次都超时：请适配器开发者在机器人清单里声明复位时长（safety.reset_expected_s）'],
  stop_during_reset: ['safety', '解除急停执行期间又收到了一次“停止”，所以急停继续保持锁存。', '确认是谁按了停止、现场是否安全', '确认安全后再点“解除急停”'],
};

// ux05-fix2 (Q7b-05/08): what happens to a reset that has not returned, as this robot's runtime supports it.
// `f`: {reset_expire, expire_s, in_progress_s}; `own`: the desktop's own request outlived its limit.
function uxLateResetText(f, own) {
  f = f || {};
  const lim = typeof f.expire_s === 'number' && Number.isFinite(f.expire_s) ? f.expire_s : null;
  const ran = typeof f.in_progress_s === 'number' && Number.isFinite(f.in_progress_s) ? f.in_progress_s : null;
  if (f.reset_expire === true && lim !== null) {
    if (own) return `这次复位已经超过 ${lim} 秒的时限，现在在机器人上已作废：即使它之后完成，急停也继续保持锁存。它返回之前本体可能还在动作，请保持远离；需要时确认安全后重新解除急停。`;
    if (ran !== null && ran >= lim) return `复位已经执行了 ${Math.round(ran)} 秒，超过了桌面发出复位时给的 ${lim} 秒时限，在机器人上已作废：即使它之后完成，急停也继续保持锁存。它返回之前本体可能还在动作，请保持远离；需要时确认安全后重新解除急停。`;
    return `复位如果超过 ${lim} 秒的时限才完成，会被机器人作废、急停继续保持锁存。在它返回之前本体可能正在动作，请保持远离；按“停止”可以立即取消它。`;
  }
  return '这台机器人的运行时不会作废超时的复位：它一旦完成，急停可能自动解除，本体可能起立或动作。请保持远离；按“停止”可以取消它（急停保持锁存）。';
}

const uxHasCJK = s => /[一-鿿]/.test(s);

// Status-only meaning (no code). `s` is the status the device/cloud answered.
function uxByStatus(s) {
  if (s === 401) return ['account', '登录状态已失效，或访问令牌不对。', '重新登录，或检查访问令牌'];
  if (s === 403) return ['auth', '对方拒绝了这个操作（没有权限或缺少授权）。', '展开“技术细节”查看原因'];
  if (s === 404) return ['notfound', '对方没有提供这个功能（可能是版本较旧的接入服务）。', '升级接入服务'];
  if (s === 409) return ['state', '机器人当前的状态不允许这个操作。', '展开“技术细节”查看原因'];
  if (s === 413) return ['input', '提交的内容太大。', '减小内容后再试'];
  if (s === 429) return ['state', '请求太频繁。', '稍等片刻再试'];
  if (s === 400 || s === 422) return ['input', '对方拒绝了这个请求：请求内容不符合要求。', '展开“技术细节”查看原因'];
  if (s >= 500 && s < 600) return ['service', '对方服务内部出错了。可以稍后重试；如果一直出现，请把技术细节发给技术支持。', '稍后重试'];
  return null;
}

// Narrow text heuristics, used only when there is neither a code nor a device/cloud status.
// Order matters: safety words first; numbers alone never mean a server error.
const uxSpecificRules = [
  [/仿真本体的测试结果不能作为现场证据/, () => UX_CODES.simulated_evidence],
  [/直接运行技能目前只对仿真机器人开放/, () => UX_CODES.simulated_only],
  [/急停已锁存/, () => UX_CODES.estop_latched],
  [/被安全监督器拒绝|安全监督器|超出(允许)?(的)?(工作区|范围|限位|限制)|限位|工作区|最多 ?\d+ ?步/, () => UX_CODES.safety_rejected],
  [/复位.*尚未返回|reset_in_progress/, () => UX_CODES.reset_in_progress],
  [/需要 ?hardware_authorized|需要先勾选现场安全确认|需要在现场确认安全并明确授权/, () => UX_CODES.authorization_required],
  [/设备端未通过应用执行前检查/, m => /技能已安装/.test(m) && /未安装|找不到|not installed|没有安装/i.test(m)
    ? ['input', '机器人端的执行前检查没有通过：应用里用到的技能还没有安装到这台机器人上。', '先在“我的机器人 → 能力与技能”里把技能安装到机器人，再重试']
    : /参数/.test(m) ? ['param', '机器人端的执行前检查没有通过：某个步骤的参数不符合技能的要求。', '在应用里修改参数后保存为新版本，再重试']
    : ['input', '机器人端的执行前检查没有通过，所以这次请求没有发给机器人执行。', '展开“技术细节”可以看到是哪一项没通过']],
  [/技能不接受参数/, () => ['param', '填写了这个技能不认识的参数。', '删除多出来的参数，或改用表单填写']],
  [/缺少技能参数/, () => ['param', '有必填的参数还没有填写。', '补上必填参数']],
  [/超出允许范围|不能小于|不能大于|须在 .* 之间|须为 \[.*\] 之一|不在可选项/, () => UX_CODES.param_out_of_range],
  [/须为正的?有限|须为有限|须为整数|须为数字|须为正数/, () => ['param', '有一个参数的值不符合要求（例如需要正数）。', '按提示修改参数']],
  [/技能参数 .* 需要|parameters\.\S+ 需要/, () => ['param', '有一个参数的类型不对（例如应该填数字却填了文字）。', '按表单提示修改']],
  [/不能包含 NaN|无穷大|非有限数值/, () => ['param', '参数里有无效的数字（NaN 或无穷大）。', '改成普通数字']],
  [/运行参数不是合法 JSON|不是合法 JSON|Unexpected token|JSON\.parse|JSON at position/, () => ['input', '高级模式里的 JSON 格式不对（常见原因：少了引号、逗号或括号）。', '关闭“高级”改用表单填写']],
];
// Generic wording: only when there is neither a code nor a device/cloud status.
const uxGenericRules = [
  // A run that exceeded its own time limit is not a network problem.
  [/运行 ?\S* ?超时|超过(了)?(技能|运行)?(的)?时限|运行时间超过/, () => ['state', '技能运行超过了允许的时长，已被停止。', '查看实时状态里的记录', '需要更长时间时，调大技能或步骤的时限']],
  [/Failed to fetch|NetworkError|Load failed|^请求失败$/, () => ['network', '连不上本机的 NeuxMind 后台服务。', '确认应用仍在运行，然后重试']],
  [/Connection refused|ECONNREFUSED|Errno 111|拒绝连接|无法连接|连接被拒绝/, () => UX_CODES.device_unreachable],
  // Network timeouts only in explicit wording -- never a bare "timeout" (timeout_s is a parameter name).
  [/timed out|ETIMEDOUT|未在时限内响应|没有在 [\d.]+ 秒内响应|连接超时|响应超时|请求超时/i, () => UX_CODES.device_timeout],
  [/Name or service not known|nodename nor servname|getaddrinfo|Errno -2|Errno 8/, () => ['network', '找不到这个地址对应的服务器。', '检查地址是否拼写正确']],
  [/CERTIFICATE_VERIFY_FAILED|SSL: |certificate verify/i, () => ['network', '对方的安全证书无法验证。', '确认地址正确，或联系提供服务的团队']],
  [/未登录|登录已过期|请先登录/, () => ['account', '登录状态已失效，请重新登录。', '重新登录']],
];
const uxTextRules = [...uxSpecificRules, ...uxGenericRules];

// HTTP status written explicitly in a message ("HTTP 503", "status 500") -- never a bare number.
const uxExplicitStatus = m => {
  const hit = /\bHTTP[ /]?(\d{3})\b|\bstatus(?: code)?[ =:]+(\d{3})\b/i.exec(m);
  return hit ? Number(hit[1] || hit[2]) : null;
};

// The parameter a refusal is about: a body field first, else the runtime's own wording.
function uxRefusedParam(body, message) {
  for (const k of ['param', 'parameter', 'field']) if (body && typeof body[k] === 'string' && body[k]) return body[k];
  const m = /(?:技能参数|缺少技能参数|参数) ?([A-Za-z_][\w]*)/.exec(message || '');
  return m ? m[1] : '';
}

// Normalise what callers have: an Error from api() (status, reason, body), an operation result
// ({error, code, device_status}), or a bare string.
function uxErrorInput(input) {
  if (input === null || input === undefined) return {message: '', code: '', status: null, body: {}};
  if (typeof input === 'string') return {message: input, code: '', status: null, body: {}};
  const body = input.body && typeof input.body === 'object' ? input.body : (input instanceof Error ? {} : input);
  const message = String(input.message ?? input.error ?? body.error ?? '');
  const code = typeof input.reason === 'string' ? input.reason : typeof body.code === 'string' ? body.code
    : typeof input.code === 'string' ? input.code : '';
  // The status that carries meaning: what the device/cloud answered; the desktop's own 400 says nothing.
  let status = Number.isInteger(body.device_status) ? body.device_status : Number.isInteger(input.device_status) ? input.device_status : null;
  const own = Number.isInteger(input.status) ? input.status : null;
  const fromDevice = status !== null;
  if (status === null && own !== null && own !== 400) status = own;
  return {message, code, status, body, own, fromDevice};
}

function uxClassify(input) {
  const e = uxErrorInput(input);
  const detail = e.message.trim() || '未知错误';
  let entry = null, source = 'text';
  if (e.code === 'estop_latched' && UX_RESET_CAUSES[e.body?.cause]) { entry = UX_RESET_CAUSES[e.body.cause]; source = 'code+cause'; }
  // A generic code whose `problem` names the parameter refusal (Q6-08: bad_request + problem: param_unknown).
  else if (e.code === 'bad_request' && e.body?.problem === 'param_unknown') { entry = UX_CODES.param_unknown; source = 'code'; }
  else if (e.code && UX_CODES[e.code]) { entry = UX_CODES[e.code]; source = 'code'; }
  else if (e.code && uxIsParamCode(e.code)) { entry = UX_PARAM_GENERIC; source = 'code'; }
  // The desktop's own 500 (no device status): outcome unknown -- check first, never "retry later".
  else if (!e.code && e.own === 500 && !e.fromDevice && /操作未确认/.test(detail)) { entry = UX_CODES.desktop_internal_error; source = 'status'; }

  if (!entry && e.status !== null) {
    // A generic status still yields to an explicit safety/param sentence from the device.
    const rule = uxSpecificRules.find(([p]) => p.test(detail));
    if (rule) { entry = rule[1](detail); source = 'status+text'; }
    else { entry = uxByStatus(e.status); source = 'status'; }
  }
  if (!entry) {
    const rule = uxTextRules.find(([p]) => p.test(detail));
    if (rule) entry = rule[1](detail);
    else {
      const s = uxExplicitStatus(detail);
      if (s) entry = uxByStatus(s);
      else if (/Internal Server Error|Traceback/.test(detail)) entry = UX_CODES.internal_error;
      else if (/\bUnauthorized\b/.test(detail)) entry = uxByStatus(401);
      else if (/\bForbidden\b/.test(detail)) entry = uxByStatus(403);
      else if (/\bNot Found\b/.test(detail)) entry = uxByStatus(404);
    }
  }
  const out = {code: e.code || '', status: e.status, source};
  if (!entry) {
    // Already plain Chinese from the desktop: show it as is; raw technical text gets a generic line.
    if (!uxHasCJK(detail)) return {...out, kind: '', plain: '操作没有完成。展开“技术细节”可以看到系统返回的原始信息。', next: [], detail};
    return {...out, kind: '', plain: detail, next: [], detail: ''};
  }
  const [kind, plain, ...next] = entry;
  const res = {...out, kind, plain, next, detail};
  const b = e.body || {};
  if (kind === 'param' || kind === 'skill') {
    const param = uxRefusedParam(e.body, detail);
    if (param) {
      res.param = param;
      if ((b.min !== undefined && b.min !== null) || (b.max !== undefined && b.max !== null)) res.range = {min: b.min ?? undefined, max: b.max ?? undefined};
      if (Array.isArray(b.choices || b.options)) res.choices = b.choices || b.options;
      if (b.constraint && typeof b.constraint === 'object') res.constraint = b.constraint;
      if (typeof b.expected === 'string') res.expected = b.expected;
      if (typeof b.problem === 'string') res.problem = b.problem;
    }
  }
  // ux05 (Q6-08): what the runtime adds about a reset -- how long the previous one has been running, the
  // cause, and its own hint for the operator.
  if (typeof b.reset_in_progress_s === 'number' && Number.isFinite(b.reset_in_progress_s)) {
    res.reset_in_progress_s = b.reset_in_progress_s;
    if (['reset_in_progress', 'reset_pending'].includes(e.code)) res.plain = plain + `（上一次复位已经执行了 ${Math.round(b.reset_in_progress_s)} 秒）`;
  }
  // ux05-fix2 (Q7b-05/08): the desktop knows whether this robot voids a late reset (`reset_expire`, from its
  // /v1/status) and whether its own request already outlived the limit (`expired`). Say exactly that.
  if (['reset_in_progress', 'reset_pending'].includes(e.code) && (typeof b.reset_expire === 'boolean' || b.expired === true)) {
    const facts = {reset_expire: b.reset_expire, expire_s: b.expire_s, in_progress_s: b.reset_in_progress_s};
    if (b.expired === true && b.own_reset === true) {
      res.plain = `解除急停的请求已经发给机器人，但这次复位（例如起立）超过 ${b.expire_s} 秒还在执行、没有返回。` + uxLateResetText(facts, true);
      res.expired = true;
      res.next = b.reset_expire === true ? ['在现场确认机器人状态和周围安全', '需要时再点一次“解除急停”', UX_RESET_RESTART]
        : ['要取消：按“停止”（这次复位会失败，急停保持锁存）', UX_RESET_RESTART];
    } else {
      const lead = e.code === 'reset_pending'
        ? '解除急停的请求已经发给机器人，但机器人上一次复位（例如起立）还在执行、一直没有完成，所以这次请求的结果要等它完成后才知道。'
        : '机器人上一次“解除急停”（复位）还在执行，所以这次复位被拒绝了。';
      res.plain = lead + uxLateResetText(facts, false) + (res.reset_in_progress_s !== undefined ? `（上一次复位已经执行了 ${Math.round(res.reset_in_progress_s)} 秒）` : '');
    }
  }
  if (typeof b.cause === 'string' && b.cause) res.cause = b.cause;
  if (typeof b.hint === 'string' && b.hint.trim()) res.hint = b.hint.trim();
  // Generic codes/statuses: when the device said something specific in Chinese, show that too.
  if (['bad_request', 'conflict', 'error', 'invalid_request'].includes(e.code) || (source === 'status' && uxHasCJK(detail))) {
    res.plain = plain.replace(/。$/, '') + '：' + detail;
  }
  return res;
}

// The label a declared option has (Q6-07: `options: [{value, label}]`); the value itself otherwise.
function uxChoiceLabel(value, decl) {
  const opt = Array.isArray(decl?.options) ? decl.options.find(o => o && o.value === value) : null;
  return opt ? String(opt.label) : typeof value === 'string' ? value : JSON.stringify(value);
}

const UX_EXPECTED_TYPES = {int: '整数', float: '数字', bool: '是 / 否', str: '文字', enum: '列表中的一个选项', vector: '一组数字',
  floats: '一组数字', pose: '7 个数字的位姿', blob_ref: '文件引用', object: '多项内容'};

// A field-level line for a parameter refusal, e.g. "圈数（loops）：允许范围 1 – 3", by what is wrong (Q6-08).
function uxParamRefusalText(c, label, decl) {
  const bits = [];
  const k = c.code || '';
  if (k === 'param_required') bits.push('必填');
  else if (k === 'param_type') bits.push('类型不对' + (c.expected ? '，需要' + (UX_EXPECTED_TYPES[c.expected] || c.expected) : ''));
  else if (k === 'param_declaration_invalid') bits.push('技能包对这个参数的声明有误，请联系技能作者');
  else if (k === 'param_length') {
    const t = c.constraint || {};
    if (t.length !== undefined) bits.push(`长度不对，需要 ${t.length} 个`);
    else if (t.min_length !== undefined || t.max_length !== undefined) bits.push(`长度不对，允许 ${t.min_length ?? 0} – ${t.max_length ?? '不限'}`);
    else bits.push('长度不对');
  }
  if (c.range && k !== 'param_declaration_invalid') bits.push('允许范围 ' + (c.range.min ?? '不限') + ' – ' + (c.range.max ?? '不限'));
  if (c.choices && k !== 'param_declaration_invalid') bits.push('可选 ' + c.choices.map(x => uxChoiceLabel(x, decl)).join(' / '));
  return (label || c.param) + '：' + (bits.length ? bits.join('，') : '机器人不接受这个值') + '（' + c.detail.replace(/^设备拒绝运行：/, '') + '）';
}

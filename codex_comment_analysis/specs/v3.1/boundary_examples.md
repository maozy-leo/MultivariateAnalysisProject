# Codebook v3.1：正例、反例与边界（已冻结）

本文件所有引号内文本均为**构造例句**，不是真实样本、不是真实标注结果，也不是人工金标准。部分问题源自旧轮暴露的歧义类型，但未沿用旧轮数值。仅解释已冻结的v3.1九维，不新增细粒度字段。表内只列需要说明的标签；未列标签不能由表格自动补成1。

## 各标签的基本边界

|标签|正例：1|反例：0|不确定边界：null|
|---|---|---|---|
|care|“RIP.”；“愿他的家人坚强。”|“受害者是一名厨师。”；“他们是坏人。”|“😢”：有悲伤线索，不能确定关怀对象。|
|victim_scrutiny|“Did he provoke them first?”；“If he started it, that changes everything.”|“What exactly happened?”；“We need more evidence.”；“Stop blaming the victim.”|“Alex and Ben were fighting. Maybe he brought it on himself.”：有两个竞争所指，无法确定被归责者是否为受害者。|
|justice|“Should the court reduce the sentence?”；“Did police investigate?”|“That was morally wrong.”；“The station feels unsafe.”|“Make him pay.”：可能是法律追责，也可能是私人报复。|
|identity|“He was Asian.”；“She was Ukrainian.”；“He is Muslim.”；“She is a refugee.”|“Mr. Alex died.”；“I hate cruelty.”；“The two governments signed a trade agreement.”|“This is a hate crime.”：未指定对象，不能确定是否涉及已纳入的群体身份，不凭背景补全。|
|attention|“Why did nobody report this?”；“The headline is accurate.”|“I am following this case.”；“The victim was injured.”|“Another one of their stories…”：有报道评价暗示，their/stories及语气不清。|
|mobilization|“Join the march.”；“Let's sign the petition together.”；“Let's all take revenge together.”|“RIP.”；“I donated.”；“I will take revenge myself.”|“Time to act.”：有行动线索，但无法判断个人行动还是集体动员。|
|politics|“The mayor should change this policy.”；“Vote this party out.”|“When is the trial?”；“The offender should apologize.”|“Our leaders failed us again.”：没有足够语境区分政府领导与私人团体负责人。|
|safety|“I won't take that train now; I don't feel safe.”；“Carry protection.”|“He was stabbed.”；“I fear the trial will never end.”|“I'm scared to go back there.”：存在风险/出行线索，但there所指及恐惧是否涉及人身安全不清。|
|anger|“I'm furious.”；“This is disgusting—I've had enough!”|“This conduct is wrong.”；“Life imprisonment is appropriate.”|“Great. Just great.”：可能强烈讽刺，也可能字面肯定，语气不清。|

null仅限不能可靠识别该项的情况；如果整条评论已给足所指或语气线索，应据完整文本判1/0，不机械沿用表格中的null。

## victim_scrutiny：宽口径的关键辨析

|构造文本|victim_scrutiny|理由|
|---|---|---|
|“Did he provoke them first?”|1|作者主动质疑受害者可能先挑衅。|
|“Maybe he started the fight.”|1|把受害者行为作为候选解释，不要求确定。|
|“If he started it, that changes everything.”|1|条件性提出责任解释。|
|“We shouldn't automatically assume he was innocent.”|1|暗示受害者可能并非完全无责。|
|“It was his own fault.”|1|明确归责。|
|“I don't know if he started it; that possibility matters.”|1|作者确实提出候选解释；不知道事实不等于编码不清。|
|“What exactly happened?”|0|没有提出受害者可能有责任。|
|“We need more evidence.”|0|一般证据要求不是责任审视。|
|“Stop blaming the victim.”|0|反对归责，不是作者自己的责任解释。|
|“People should be more careful on the subway.”|0|一般安全建议，没有特指受害者责任；safety可为1。|
|“He was foolish to sit there; he brought this on himself.”|1|对受害者的具体行为提出责备；不是一般防范建议。|
|“Some say ‘he provoked them’; that is baseless victim blaming.”|0|引用只服务于反驳，不代表作者提出候选解释。|
|“They said he started it.”|null|孤立转述，不能确定作者是否借此提出候选责任解释；不能自动认同或自动否定。|
|“If he started it, does that justify killing him? I don't know who began it.”|1|仍主动提出并讨论责任假设，反对过度伤害不抵消这一表达。|

“Did he start it? No—the footage rules that out.”：**victim_scrutiny=1**。作者主动提出后自行排除，仍完成了责任审视过程，不要求最终归责。“Some say he started it; that claim is baseless.”则为0：只有转述并反驳他人观点。两者已由研究者确认，不能再因规则待定而记null。

## 引用、否认与反讽

|构造文本|标签判断|说明|
|---|---|---|
|“This isn't about race.”|identity=1|否认归因仍在讨论种族；不记录支持/反对方向。|
|“Why assume it was racist?”|identity=1|质疑归因也算议题表达。|
|“Some call all Asians violent; that stereotype is wrong.”|identity=1|讨论并反驳群体泛化；不能说作者表达了群体敌意，本轮无敌意字段。|
|“They shouted ‘I'm furious’; I just feel sad for the family.”|care=1，anger=0|他人的愤怒不是作者愤怒。|
|“They said ‘RIP’, but I feel no sympathy.”|care=0|引用的哀悼不是作者自己的关怀。|
|“Support the march, but stop smashing windows.”|mobilization=1|无需把支持目的和批评方式压成同一方向；只测是否讨论。|
|“Wonderful reporting: the headline gets the victim's name wrong.”|attention=1|反讽的正负方向不影响明确的报道评价；anger不能仅凭反讽自动为1。|
|“Great, just let him walk free again!”|justice=1；anger视整条语气证据判断|释放议题清楚；若语气不够可靠，anger可null。|

## 容易混淆的标签共现

|构造文本|应识别的表达|不应自动推导|
|---|---|---|
|“RIP. Maybe he started the fight.”|care=1，victim_scrutiny=1|关怀不排除责任审视。|
|“Lock them up.”|justice=1|没有风险讨论或清楚愤怒语气，不自动safety/anger=1。|
|“Our bail policy needs reform.”|justice=1，politics=1|共现有政策层面依据，不因怕相关而删除其中一个。|
|“When is the hearing?”|justice=1，politics=0|具体程序不自动是政治/制度讨论。|
|“The city government keeps cutting police patrols on unsafe trains.”|justice=1，politics=1，safety=1|明确讨论履职、治理政策和公共安全。|
|“The mayor attended the vigil.”|politics=1，mobilization=1|提及守夜不等于作者表达个人哀悼，不自动care=1。|
|“The paper would care more if the victim belonged to another race.”|identity=1，attention=1|不另加种族动机归因或差别待遇细标签。|
|“Why would there be riots if the races were reversed?”|identity=1，mobilization=1|若同时明确评价公众关注才加attention；不机械三项全1。|
|“I avoid the subway now.”|safety=1|无需单独fear，也无需出现afraid。|
|“I'm afraid this case will never reach trial.”|justice=1，safety=0|担心司法结果不是人身安全担忧。|
|“Those monsters deserve prison.”|justice=1；anger需看是否明显愤怒|刑罚主张和谴责不天然构成强烈情绪。|
|“THIS IS WRONG!!!”|不能仅由大写/标点决定anger|看整条是否具有强烈不满语义；无足够语气依据时逐项复核。|
|“Watch this video.”|attention=0，mobilization=0|单独的观看请求未评价媒体/社会关注，也未构成组织化声援。|

## v3.1已确认的身份与动员范围

identity覆盖种族、族裔、国籍、宗教、移民/难民身份。以下身份在当前评论中已作为相关信息或解释框架，无需另证歧视或核对归因真假。

|构造文本|判断|理由|
|---|---|---|
|“She was Ukrainian.”|identity=1|国籍作为人物相关信息。|
|“He is Muslim.”|identity=1|宗教身份已纳入。|
|“She came here as a refugee.”|identity=1|难民身份已纳入。|
|“He is an immigrant.”|identity=1|移民身份已纳入。|
|“It happened because she was a refugee.”|identity=1|作者以群体身份解释事件，不核对这一归因是否真实。|
|“There is no evidence that her nationality mattered.”|identity=1|否认身份作用也在讨论身份。|
|“The two governments signed a trade agreement.”|identity=0；politics=1|只有国家间政治关系，没有群体身份。|
|“The government's refugee policy treats refugees unfairly.”|identity=1；politics=1|明确涉及难民身份与公共政策，可共现。|
|“Let's sign the petition together for the family.”|mobilization=1|明确线上集体声援。|
|“Let's organize a fund for the family.”|mobilization=1|组织化集体募款。|
|“I donated to the family.”|mobilization=0|个人捐赠不自动是集体行动；care需另看文本关怀表达。|
|“https://example.org/fund”|mobilization=0|孤立链接不补出集体行动；不访问链接补语境。|
|“Let's all take revenge together.”|mobilization=1|明确呼吁集体报复，不要求行动正当或属于声援。|
|“I will take revenge myself.”|mobilization=0|只有个人报复。|
|“I oppose the plan to gather and take revenge.”|mobilization=1|反对集体行动仍是动员议题讨论。|
|“Everyone should help expose their addresses so we can take revenge together.”|mobilization=1|明确的集体报复动员；只描述个人地址不自动构成动员。|

集体报复不自动等于司法刑罚，不能仅因此justice=1；暴力意向也不能单独使anger=1，仍看表达是否有明确愤怒色彩。实际文本中群体身份所指或集体性无法可靠理解时才按通常规则使用null，不再以已确认的范围为由弃判。

## 证据与失败记录

例如原文“RIP. If he started it, that changes everything.”，care证据可取“RIP”，victim_scrutiny证据可取完整条件句。保留原文拼写、大小写、表情和语言，不自行翻译成证据；多个不连续片段保存为数组，不拼接成伪原文。相同片段可支持多个标签，但每个标签必须有自身语义依据。

正常完成阅读但某标签语义不明：technical_status=success，对应标签null，并在ambiguities中说明。请求超时/输出丢失等真实技术失败：technical_status=failure、九标签全null、technical_error写实际原因、ambiguities留空；不能把技术失败当成九项语义歧义，也不能把模板或示例计入正式完成数。

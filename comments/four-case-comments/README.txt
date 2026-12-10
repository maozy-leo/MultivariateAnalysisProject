四案 × 两阶段 YouTube 公开评论快照
================================

comments.sqlite 为 UTF-8 SQLite 数据库，comments.jsonl 为 UTF-8 逐行 JSON，二者的评论记录一一对应。videos.tsv 及数据库的 videos 表保存视频与案件、阶段的映射。verification.json 包含导出校验及分组计数；complete.json 是单视频计数和完成时间。

视频表
video_id 是 YouTube 视频 ID。case_code 取 JL（Jacky Liang）、GF（George Floyd）、IZ（Iryna Zarutska）、NW（Nia Wilson）；stage_code 取 A（初期案情与调查）或 B（公众集会与悼念）。published_at 为视频发布时间，含时区。用 video_id 与评论表关联。

评论表
video_id：所属视频。
comment_id：去重主键，每条顶层评论和每条回复各一行。
parent_comment_id：顶层评论为 null；回复为其所属顶层讨论串 ID。此字段不能确定两条回复之间的直接对话关系。
content：原始正文，保留多语言、表情、标点及换行。原页面无正文的记录保留空字符串。
published_time_display：YouTube 读取时显示的发布相对时间，原样保留，例如“3 years ago”；不可当作精确日期。
observed_at_utc：这一页的 UTC 读取时间，采用 ISO 8601 格式。

采集和边界
使用最新排序遍历公开顶层评论，以及每个讨论串的回复列表和后续分页，不作语言过滤。SQLite 在同一事务内保存记录、新游标和本页完成状态；失败延时重试。任务处理期间评论可能新增、删除或隐藏，视频页面显示的数字可能与实际可读取数不同。未保存作者名等身份字段。

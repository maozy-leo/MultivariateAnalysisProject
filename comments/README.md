# 梁杰财事件 YouTube 评论数据

本目录收录 2026 年 12 月 10 日采集的 11 条 YouTube 视频下公开可读取的评论。样本选自与梁杰财事件直接相关的新闻报道和评论性视频，入选时每条视频的页面评论数均超过 1,000。样本偏向热门视频，研究结论适用于这些评论区。

## 文件与记录单位

- `youtube-comments.jsonl` 为 UTF-8 编码，每行是一个完整的 JSON 对象，对应一条顶层评论或回复。正文中的换行按 JSON 规则转义。
- `youtube-comments.sqlite` 中的 `comments` 表与 JSONL 包含同一批记录，任选一种格式即可分析。`pages` 表用于保存翻页断点、重试和完成状态。

共 31,205 条记录，其中顶层评论 20,542 条、楼中楼回复 10,663 条。1,999 条顶层评论收到至少一条回复。采集时遍历了公开接口返回的全部分页；已删除、隐藏或采集结束后发布的内容无法由本次快照覆盖。

## 字段

| 字段 | 类型 | 含义 |
|---|---|---|
| video_id | 字符串 | 所属视频的 YouTube ID，可拼接在 https://www.youtube.com/watch?v= 后访问视频。 |
| comment_id | 字符串 | 评论或回复的唯一 ID，也是数据库的去重主键。 |
| parent_comment_id | 字符串或 null | 顶层评论取 null；回复保存所属讨论串的顶层评论 ID。该字段可用于还原讨论串，无法单独确定两条回复之间的直接对话关系。 |
| content | 字符串 | 原始评论正文，保留原语言、标点、表情及换行；31 条记录正文为空。 |
| published_time_display | 字符串 | YouTube 在读取时显示的相对发布时间，例如 `5 days ago`。该字段适合粗粒度分组，无法还原精确发布时间。 |
| observed_at_utc | 字符串 | 采集程序读取该页的 UTC 时间，采用 ISO 8601 格式，末尾 Z 表示 UTC。 |

## 各视频样本量

| YouTube 视频 ID | 顶层评论 | 回复 | 合计 |
|---|---:|---:|---:|
| [SzevXphbnVY](https://www.youtube.com/watch?v=SzevXphbnVY) | 7390 | 2739 | 10129 |
| [im0OmGL3AEs](https://www.youtube.com/watch?v=im0OmGL3AEs) | 3765 | 1880 | 5645 |
| [49jCi1X1xRw](https://www.youtube.com/watch?v=49jCi1X1xRw) | 1987 | 1189 | 3176 |
| [7SLxrDlBvdg](https://www.youtube.com/watch?v=7SLxrDlBvdg) | 1135 | 911 | 2046 |
| [bfpTcq-SQf4](https://www.youtube.com/watch?v=bfpTcq-SQf4) | 1162 | 666 | 1828 |
| [SMdLdLYBWlk](https://www.youtube.com/watch?v=SMdLdLYBWlk) | 928 | 884 | 1812 |
| [1niwlCzbZ0E](https://www.youtube.com/watch?v=1niwlCzbZ0E) | 661 | 892 | 1553 |
| [dzdQWnBfJjg](https://www.youtube.com/watch?v=dzdQWnBfJjg) | 953 | 429 | 1382 |
| [T3tjw-YPvVw](https://www.youtube.com/watch?v=T3tjw-YPvVw) | 1080 | 251 | 1331 |
| [Yt47j5OTcAQ](https://www.youtube.com/watch?v=Yt47j5OTcAQ) | 792 | 387 | 1179 |
| [6SZwjcgLsAo](https://www.youtube.com/watch?v=6SZwjcgLsAo) | 689 | 435 | 1124 |

## 使用提示

统计主题或观点分布时，请注明分母是全部评论、仅顶层评论，还是某一主题下的评论。每行代表一次发言；数据未包含作者标识，无法据此统计独立用户人数。仅分析顶层评论时，SQL 筛选条件为 `parent_comment_id IS NULL`。

# 五案 × 两阶段 YouTube 公开评论快照

共 30 条视频、90,725 条记录，其中顶层评论 58,894 条、回复 31,831 条。SQLite 的 comments 表与 UTF-8 JSONL 导出逐条对应，videos 表保存案件和阶段编码。

## 视频表

video_id 是 YouTube 视频 ID。case_code 取 JL（Jacky Liang）、GF（George Floyd）、IZ（Iryna Zarutska）、NW（Nia Wilson）、MG（Michelle Go）；stage_code 取 A（初期案情与调查）或 B（公众集会与悼念）。published_at 为视频发布时间，含时区。用 video_id 与评论表关联。

## 评论表

video_id：所属视频。
comment_id：去重主键，每条顶层评论和每条回复各一行。
parent_comment_id：顶层评论为 null；回复为其所属顶层讨论串 ID。此字段不能确定两条回复之间的直接对话关系。
content：原始正文，保留多语言、表情、标点及换行。原页面无正文的记录保留空字符串。
published_time_display：YouTube 读取时显示的发布相对时间，原样保留，例如“3 years ago”；不可当作精确日期。
observed_at_utc：这一页的 UTC 读取时间，采用 ISO 8601 格式。

## 采集和边界

使用最新排序遍历公开顶层评论，以及每个讨论串的回复列表和后续分页，不作语言过滤。SQLite 在同一事务内保存记录、新游标和本页完成状态；失败延时重试。任务处理期间评论可能新增、删除或隐藏，视频页面显示的数字可能与实际可读取数不同。未保存作者名等身份字段。

每条入选视频至少核实 10 条可编码英文顶层评论。Michelle Go 案的两条 B 阶段报道覆盖同一次守夜活动。在本目录运行 `python3 collect.py`（Python 3.9 及以上，仅使用标准库） 可按数据库内的分页断点续采并导出 JSONL。

## 视频清单

以下为制表符分隔的清单，供阅读及爬虫读取。views_snapshot 为选片时的播放量。top_level、replies 和 total 分别为本地快照的顶层评论数、回复数和合计。

```tsv
case_code	stage_code	video_id	channel	title	published_at	duration_seconds	views_snapshot	top_level	replies	total	url
JL	A	6AOhkh06nkc	Eyewitness News ABC7NY	Brooklyn chef Jacky Jie Cai Liang dies after vicious subway attack, DA's office says	2026-12-04T21:56:17-08:00	177	382479	1488	762	2250	https://www.youtube.com/watch?v=6AOhkh06nkc
JL	A	dzdQWnBfJjg	CBS New York	Chef brutally beaten in subway assault dies	2026-12-04T14:38:25-08:00	116	236742	954	430	1384	https://www.youtube.com/watch?v=dzdQWnBfJjg
JL	A	SzevXphbnVY	Fox News	BREAKING: NYC chef dies after subway beating	2026-12-04T14:00:51-08:00	332	2155259	7390	2739	10129	https://www.youtube.com/watch?v=SzevXphbnVY
JL	A	49jCi1X1xRw	ABC7	Brooklyn chef dies after vicious subway attack, DA's office says; 3 teens charged in death	2026-12-05T00:06:05-08:00	104	714522	1988	1190	3178	https://www.youtube.com/watch?v=49jCi1X1xRw
JL	A	Yt47j5OTcAQ	CBS New York	Police make second arrest in vicious subway attack on Brooklyn chef	2026-12-01T14:56:35-08:00	120	664899	792	387	1179	https://www.youtube.com/watch?v=Yt47j5OTcAQ
JL	A	bfpTcq-SQf4	CNN	17-year-old charged with murder of NYC immigrant chef	2026-12-07T12:54:54-08:00	571	352693	1163	667	1830	https://www.youtube.com/watch?v=bfpTcq-SQf4
JL	B	dNbLYsr2Iew	FOX 5 New York	New Yorkers rally for peace after deadly Brooklyn subway attack on chef	2026-12-05T08:43:57-08:00	46	146619	627	279	906	https://www.youtube.com/watch?v=dNbLYsr2Iew
JL	B	em50awY6m4A	PIX11 News	Thousands march across Brooklyn Bridge in memory of Jacky Liang	2026-12-05T19:21:09-08:00	164	344354	858	740	1598	https://www.youtube.com/watch?v=em50awY6m4A
JL	B	P4TBIrWL4mk	FOX 5 New York	Thousands march across Brooklyn Bridge demanding justice after deadly subway attack	2026-12-05T15:16:15-08:00	204	5896066	19112	10560	29672	https://www.youtube.com/watch?v=P4TBIrWL4mk
JL	B	nd7hsv-0_MM	News 12	Brooklyn chef dies after random subway attack as juvenile charges spark outrage	2026-12-07T08:00:13-08:00	103	53856	58	19	77	https://www.youtube.com/watch?v=nd7hsv-0_MM
GF	A	4zJsIuJIcr4	NBC News	Video Shows Minneapolis Police Pinning Down Man Who Died After Incident | NBC News NOW	2020-05-26T11:52:30-07:00	90	217078	635	226	861	https://www.youtube.com/watch?v=4zJsIuJIcr4
GF	A	AzyM6UDdKE4	KARE 11	Mayor: Four Minneapolis police officers involved in death of George Floyd terminated	2020-05-26T16:10:32-07:00	100	79550	281	80	361	https://www.youtube.com/watch?v=AzyM6UDdKE4
GF	A	RGr6WOIkHyw	FOX 9 Minneapolis-St. Paul	'I can't breathe': George Floyd dies after being detained by Minneapolis police	2020-05-28T07:48:15-07:00	238	815527	694	358	1052	https://www.youtube.com/watch?v=RGr6WOIkHyw
GF	A	LHw-HVreQho	CBS News	4 Minneapolis officers fired after arrest of man who later died	2020-05-26T13:40:43-07:00	184	302450	1355	468	1823	https://www.youtube.com/watch?v=LHw-HVreQho
GF	B	94Z7B6HpBm4	NBC News	Hundreds Mourn George Floyd At Minneapolis Memorial Service | NBC News NOW	2020-06-04T16:44:44-07:00	1025	170251	215	208	423	https://www.youtube.com/watch?v=94Z7B6HpBm4
GF	B	sDVI-lLUCH0	WCCO - CBS Minnesota	MPD Chief Takes A Knee As George Floyd's Body Arrives At Memorial	2020-06-04T10:50:11-07:00	105	125968	174	78	252	https://www.youtube.com/watch?v=sDVI-lLUCH0
GF	B	BDYu-cR5J-g	WCCO - CBS Minnesota	Protesters Clash With Minneapolis Police	2020-05-26T20:46:06-07:00	233	5791000	17688	9942	27630	https://www.youtube.com/watch?v=BDYu-cR5J-g
IZ	A	tKHBFuu9xUY	WCNC	Victim identified in Charlotte LYNX stabbing. Here's what we know	2025-08-25T11:17:51-07:00	151	2602	20	8	28	https://www.youtube.com/watch?v=tKHBFuu9xUY
IZ	A	2kY-RkPy7tY	WCNC	Woman killed while riding train in Charlotte's South End was stabbed in the throat, records show	2025-08-28T16:42:51-07:00	37	17066	54	38	92	https://www.youtube.com/watch?v=2kY-RkPy7tY
IZ	B	a3zCA8t74oA	WCNC	Charlotte community members hold vigil for Iryna Zarutska	2025-09-12T20:45:27-07:00	136	70478	294	136	430	https://www.youtube.com/watch?v=a3zCA8t74oA
IZ	B	w24E7wMLhD4	Queen City News	Hundreds gathered for vigil honoring woman killed on light rail one month later	2025-09-22T19:14:45-07:00	180	4076	62	34	96	https://www.youtube.com/watch?v=w24E7wMLhD4
IZ	B	zAfeW8zx3Tk	WBIR Channel 10	Community members hold vigil for Iryna Zarutska at Marshall Park	2025-09-13T15:36:32-07:00	51	6348	14	8	22	https://www.youtube.com/watch?v=zAfeW8zx3Tk
NW	A	2mbS-pKtUp8	ABC7 News Bay Area	Suspect, victim identified in Oakland BART fatal stabbing	2018-07-23T15:38:35-07:00	108	25724	61	73	134	https://www.youtube.com/watch?v=2mbS-pKtUp8
NW	A	XX8nLTVn27c	ABC7 News Bay Area	What we know about deadly stabbing at Oakland's MacArthur BART station	2018-07-23T19:00:00-07:00	106	6997	10	7	17	https://www.youtube.com/watch?v=XX8nLTVn27c
NW	B	7MavsirJkaw	ABC7 News Bay Area	Family and friends mourn BART stabbing victim Nia Wilson	2018-07-24T07:00:00-07:00	128	9809	13	6	19	https://www.youtube.com/watch?v=7MavsirJkaw
NW	B	CGyRqPwRneM	Washington Post	Protests erupt in Oakland after stabbing death of Nia Wilson	2018-07-24T06:02:12-07:00	98	91692	223	266	489	https://www.youtube.com/watch?v=CGyRqPwRneM
MG	A	9F4oIpbCzMw	CBS New York	Woman Pushed In Front Of Subway, Killed In Times Square	2022-01-15T15:25:54-08:00	180	166772	1218	1016	2234	https://www.youtube.com/watch?v=9F4oIpbCzMw
MG	A	wWrsJ8A4bvk	NBC New York	Asian Woman Killed in Times Square Subway Shove	2022-01-16T08:46:16-08:00	152	128466	832	541	1373	https://www.youtube.com/watch?v=wWrsJ8A4bvk
MG	B	btahnJ5NNc0	ABC News	Vigil held for woman pushed in front of NYC train	2022-01-18T20:00:57-08:00	126	194665	554	546	1100	https://www.youtube.com/watch?v=btahnJ5NNc0
MG	B	f-tfxyWE8tw	NBC New York	Vigil for Michelle Go, Times Square Subway Shove Victim	2022-01-18T16:34:33-08:00	4815	15016	67	19	86	https://www.youtube.com/watch?v=f-tfxyWE8tw
```

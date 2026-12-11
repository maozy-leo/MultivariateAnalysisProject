const fs = require('node:fs');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { promisify } = require('node:util');
const run = promisify(require('node:child_process').execFile);
const delay = promisify(setTimeout);
process.chdir(__dirname);
if(fs.existsSync('complete.json'))process.exit(0);
const db = new DatabaseSync('comments.sqlite');
db.exec(`PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS comments(video_id TEXT, comment_id TEXT PRIMARY KEY, parent_comment_id TEXT, content TEXT, published_time_display TEXT, observed_at_utc TEXT);
CREATE TABLE IF NOT EXISTS pages(token TEXT PRIMARY KEY, video TEXT, parent TEXT, version TEXT, stage TEXT, done INTEGER DEFAULT 0, attempts INTEGER DEFAULT 0, retry_at INTEGER DEFAULT 0, error TEXT);
`);
const enqueue = db.prepare('INSERT OR IGNORE INTO pages(token,video,parent,version,stage) VALUES(?,?,?,?,?)');
const save = db.prepare('INSERT OR IGNORE INTO comments VALUES(?,?,?,?,?,?)');
db.exec('CREATE TABLE IF NOT EXISTS videos(video_id TEXT PRIMARY KEY,case_code TEXT NOT NULL,stage_code TEXT NOT NULL,channel TEXT,title TEXT,published_at TEXT,url TEXT); CREATE INDEX IF NOT EXISTS pending_pages ON pages(done,retry_at);');
const lines=fs.readFileSync('final-video-list.tsv','utf8').trimEnd().split('\n').slice(1);
async function seedVideos(){
 for(const line of lines){
 const [caseName,stage,id,channel,title,published,,, ,url]=line.split('\t');
 db.prepare('INSERT OR IGNORE INTO videos VALUES(?,?,?,?,?,?,?)').run(id,{Liang:'JL',Floyd:'GF',Zarutska:'IZ',Wilson:'NW',Go:'MG'}[caseName],stage,channel,title,published,url);
 if(db.prepare('SELECT 1 FROM pages WHERE video=? LIMIT 1').get(id))continue;
 const {stdout:html}=await run('curl',['-fsSL','--retry','2','--max-time','30','-x','http://127.0.0.1:7897','https://www.youtube.com/watch?v='+id+'&hl=en'],{maxBuffer:16*1024*1024});
 const section=html.split('"sectionIdentifier":"comment-item-section"')[0];
 const token=[...section.matchAll(/"continuationCommand":\{"token":"([^"]+)"/g)].at(-1)?.[1];
 const version=html.match(/"INNERTUBE_CLIENT_VERSION":"([^"]+)"/)?.[1];
 if(!token||!version)throw Error('Missing comments cursor: '+id);
 enqueue.run(token,id,null,version,'seed');
 }
}
function tokens(value, found = new Set()) {
  if (!value || typeof value !== 'object') return found;
  if (value.continuationCommand?.token) found.add(value.continuationCommand.token);
  for (const child of Object.values(value)) tokens(child,found);
  return found;
}
async function processPage(page) {
  const body = JSON.stringify({context:{client:{clientName:'WEB',clientVersion:page.version,hl:'en'}},continuation:page.token});
  const {stdout} = await run('curl',['-fsS','--max-time','45','-x','http://127.0.0.1:7897','-H','Content-Type: application/json','-d',body,'https://www.youtube.com/youtubei/v1/next'],{maxBuffer:16*1024*1024});
  const data = JSON.parse(stdout);
  const commands = (data.onResponseReceivedEndpoints ?? []).map(e=>e.reloadContinuationItemsCommand ?? e.appendContinuationItemsAction).filter(Boolean);
  if (!commands.length) throw Error('Missing comment continuation response');
  db.exec('BEGIN');
  try {
    const items = commands.flatMap(c=>c.continuationItems ?? []);
    if (page.stage === 'seed') {
      const sort = items.find(x=>x.commentsHeaderRenderer)?.commentsHeaderRenderer.sortMenu.sortFilterSubMenuRenderer.subMenuItems;
      const newest = sort?.find(x=>/newest/i.test(x.title));
      if (!newest) throw Error('Newest comments cursor missing');
      for (const token of tokens(newest)) enqueue.run(token,page.video,null,page.version,'list');
    } else {
      const now = new Date().toISOString();
      for (const m of data.frameworkUpdates?.entityBatchUpdate?.mutations ?? []) {
        const p = m.payload?.commentEntityPayload?.properties;
        if (p) save.run(page.video,p.commentId,page.parent,p.content?.content ?? '',p.publishedTime,now);
      }
      for (const item of items) {
        const replies = item.commentThreadRenderer?.replies?.commentRepliesRenderer;
        if (replies) for (const token of tokens(replies.contents)) enqueue.run(token,page.video,replies.targetId.replace('comment-replies-item-',''),page.version,'list');
        for (const token of tokens(item.continuationItemRenderer)) enqueue.run(token,page.video,page.parent,page.version,'list');
      }
    }
    db.prepare('UPDATE pages SET done=1,error=NULL WHERE token=?').run(page.token);
    db.exec('COMMIT');
  } catch(e) { db.exec('ROLLBACK'); throw e; }
}
async function main() {
  await seedVideos();
  const active = new Set();
  const available = db.prepare('SELECT * FROM pages WHERE done=0 AND retry_at<=? ORDER BY rowid LIMIT 24');
  async function worker() {
    while (true) {
      const page = available.all(Date.now()).find(p=>!active.has(p.token));
      if (!page) {
        if (!db.prepare('SELECT 1 FROM pages WHERE done=0 LIMIT 1').get()) return;
        await delay(900);
        continue;
      }
      active.add(page.token);
      try {
        await processPage(page);
      } catch (error) {
        const retryAt = Date.now()+Math.min(300000,2000*2**Math.min(page.attempts,8));
        db.prepare('UPDATE pages SET attempts=attempts+1,retry_at=?,error=? WHERE token=?')
          .run(retryAt,String(error.message).slice(0,120),page.token);
      } finally { active.delete(page.token); }
    }
  }
  await Promise.all(Array.from({length:16},worker));
  const target = 'comments.jsonl';
  const handle = fs.openSync(target+'.partial','w');
  try {
    for (const row of db.prepare('SELECT * FROM comments ORDER BY video_id,comment_id').iterate()) {
      fs.writeSync(handle, JSON.stringify(row)+'\n');
    }
    fs.fsyncSync(handle);
  } finally { fs.closeSync(handle); }
  fs.renameSync(target+'.partial',target);
  db.exec('PRAGMA wal_checkpoint(TRUNCATE)'); 
  const summary=db.prepare('SELECT video_id, COUNT(*) AS total, COUNT(*)-COUNT(parent_comment_id) AS top_level, COUNT(parent_comment_id) AS replies FROM comments GROUP BY video_id ORDER BY video_id').all();
  fs.writeFileSync('videos.tsv',['video_id\tcase_code\tstage_code\tchannel\ttitle\tpublished_at\turl',...db.prepare('SELECT * FROM videos ORDER BY video_id').all().map(v=>Object.values(v).join('\t'))].join('\n')+'\n');
  fs.writeFileSync('complete.json.partial',JSON.stringify({finished_utc:new Date().toISOString(),summary},null,2));
  db.close();fs.renameSync('complete.json.partial','complete.json');
}
main().catch(e=>{console.error(e);process.exitCode=1;});

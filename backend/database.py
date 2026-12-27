import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone, time
from . import config_manager as cm

TZ = timezone(timedelta(hours=8), 'Asia/Shanghai')


def now():
    return datetime.now(TZ)


def stamp(value):
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return int(dt.timestamp())


def midnight(day):
    return stamp(datetime.combine(day, time.min, TZ))


@contextmanager
def db():
    conn = sqlite3.connect(cm.data_dir() / 'workspace.db', timeout=12)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def rows(sql, params=()):
    with db() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def init():
    (cm.data_dir() / 'diary').mkdir(parents=True, exist_ok=True)
    cm.config()
    cm.aliases()
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS ddl(
          id TEXT PRIMARY KEY, course TEXT, title TEXT, due INTEGER, url TEXT,
          submitted INTEGER, local TEXT DEFAULT '', source TEXT);
        CREATE TABLE IF NOT EXISTS schedule(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, start INTEGER, end INTEGER,
          category TEXT, reminder INTEGER, done INTEGER DEFAULT 0, location TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS notes(day TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS f1(
          id TEXT PRIMARY KEY, season INTEGER, race TEXT, session TEXT, start INTEGER);
        CREATE TABLE IF NOT EXISTS tennis_matches(
          match_id TEXT PRIMARY KEY, tour TEXT, tournament_name TEXT, tier TEXT,
          draw TEXT, is_qualifying INTEGER, round TEXT, p1_name TEXT, p1_seed TEXT,
          p2_name TEXT, p2_seed TEXT, start_timestamp INTEGER, status TEXT,
          winner_side INTEGER, set_scores TEXT, search_text TEXT, rank_round INTEGER);
        CREATE INDEX IF NOT EXISTS tennis_start ON tennis_matches(start_timestamp);
        CREATE TABLE IF NOT EXISTS notices(id TEXT PRIMARY KEY, sent INTEGER);
        CREATE TABLE IF NOT EXISTS sync(source TEXT PRIMARY KEY, at INTEGER, info TEXT, ok INTEGER);
        CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY,title TEXT,updated INTEGER);
        CREATE TABLE IF NOT EXISTS briefings(day TEXT PRIMARY KEY,chat TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS turns(
          id INTEGER PRIMARY KEY AUTOINCREMENT,chat TEXT NOT NULL, question TEXT,
          answer TEXT, payload TEXT, created INTEGER);
        CREATE INDEX IF NOT EXISTS turns_chat ON turns(chat,id);
        CREATE TABLE IF NOT EXISTS study_blocks(event_id INTEGER PRIMARY KEY,assignment TEXT);
        CREATE TABLE IF NOT EXISTS weekly_events(
          event_id INTEGER PRIMARY KEY, series TEXT NOT NULL, slot TEXT NOT NULL,
          weekly_until TEXT NOT NULL, UNIQUE(series,slot));
        CREATE TABLE IF NOT EXISTS mail_accounts(
          id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT UNIQUE COLLATE NOCASE,
          host TEXT, port INTEGER, username TEXT, credential BLOB NOT NULL,
          synced INTEGER DEFAULT 0, error TEXT DEFAULT '', more INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS mail_messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT, account INTEGER, validity INTEGER, uid INTEGER,
          received INTEGER, sender TEXT, subject TEXT, body TEXT, snippet TEXT, truncated INTEGER,
          unread INTEGER, important INTEGER, todo INTEGER, done INTEGER DEFAULT 0,
          UNIQUE(account,validity,uid));
        CREATE INDEX IF NOT EXISTS mail_received ON mail_messages(received DESC);
        """)
        if 'location' not in {r['name'] for r in c.execute('PRAGMA table_info(schedule)')}:
            c.execute("ALTER TABLE schedule ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        if 'local_unread' not in {r['name'] for r in c.execute('PRAGMA table_info(mail_messages)')}:
            c.execute('ALTER TABLE mail_messages ADD COLUMN local_unread INTEGER')

        migrate_tasks(c)


def migrate_tasks(c):
    version=c.execute('PRAGMA user_version').fetchone()[0]
    if version>2:
        raise RuntimeError('数据库版本较新')
    c.execute('''CREATE TABLE IF NOT EXISTS tasks(
        id TEXT PRIMARY KEY, chat TEXT NOT NULL, request TEXT NOT NULL, fingerprint TEXT,
        state TEXT NOT NULL, revision INTEGER NOT NULL, steps TEXT NOT NULL,
        error TEXT, updated INTEGER, turn INTEGER UNIQUE, digest TEXT,
        UNIQUE(chat,request))''')
    c.execute('CREATE INDEX IF NOT EXISTS task_history ON tasks(chat,updated)')
    if c.execute('PRAGMA foreign_key_check').fetchone():
        raise RuntimeError('数据库关联校验失败')
    if 'checkpoint' not in {r[1] for r in c.execute('PRAGMA table_info(tasks)')}:
        c.execute('ALTER TABLE tasks ADD COLUMN checkpoint BLOB')
    if 'timeline' not in {r[1] for r in c.execute('PRAGMA table_info(tasks)')}:
        c.execute("ALTER TABLE tasks ADD COLUMN timeline TEXT NOT NULL DEFAULT '[]'")
    # Include startup interruption and revocations as well as worker transitions.
    # The trigger participates in the caller's transaction (including savepoints).
    c.execute("""CREATE TRIGGER IF NOT EXISTS task_transition AFTER UPDATE OF state ON tasks
                 WHEN OLD.state != NEW.state BEGIN
                 UPDATE tasks SET timeline=json_insert(
                     CASE WHEN json_array_length(OLD.timeline)>=64
                          THEN json_remove(OLD.timeline,'$[0]') ELSE OLD.timeline END,
                     '$[#]',json_object('state',NEW.state,'at',unixepoch()))
                 WHERE id=NEW.id;
                 END""")
    # Additive module, independent of the task schema version.
    c.execute('''CREATE TABLE IF NOT EXISTS memory_policy(
        id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER, extract INTEGER, sharing INTEGER)''')
    c.execute('INSERT OR IGNORE INTO memory_policy VALUES(1,0,0,0)')
    c.execute('''CREATE TABLE IF NOT EXISTS memories(
        id TEXT PRIMARY KEY, kind TEXT, scope TEXT, key TEXT, value TEXT,
        source TEXT, explicit INTEGER, state TEXT, basis TEXT, priority INTEGER,
        created INTEGER, updated INTEGER, expires INTEGER, used INTEGER, rev INTEGER,
        UNIQUE(kind,scope,key,state))''')
    c.execute('CREATE INDEX IF NOT EXISTS memory_source ON memories(source,rev)')
    c.execute('''CREATE TABLE IF NOT EXISTS kb_sources(
        id TEXT PRIMARY KEY,name TEXT,course TEXT,term TEXT,origin TEXT,owner BLOB,
        fingerprint TEXT,rev INTEGER,parser TEXT,updated INTEGER,allowed INTEGER,
        state TEXT,note TEXT,raw BLOB,width INTEGER,overlap INTEGER,
        model TEXT,version TEXT,dim INTEGER)''')
    c.execute('''CREATE TABLE IF NOT EXISTS kb_chunks(
        source TEXT,seq INTEGER,locator TEXT,excerpt TEXT,terms TEXT,vector BLOB,
        PRIMARY KEY(source,seq))''')
    c.execute("CREATE INDEX IF NOT EXISTS kb_scope ON kb_sources(allowed,state,course,term,updated)")
    c.execute("UPDATE kb_sources SET state='中断',note='请重试' WHERE state IN ('等待','解析','向量化')")
    from .agent.active import migrate
    migrate(c)
    migrate_learning(c)
    c.execute('PRAGMA user_version=2')
    cleanup_tasks(c,stamp(now())-7*86400)
    c.execute("UPDATE tasks SET state='interrupted',revision=revision+1 WHERE state IN ('queued','running','paused','needs_input')")

def bind_study(c,cfg):
    from .routers.materials import _identity
    c.execute('INSERT OR REPLACE INTO study_accounts VALUES(?,?)',(cfg.canvas_url,_identity(cfg).hex()))


def migrate_learning(c):
    from .routers.materials import _identity
    cfg=cm.config()
    c.execute('CREATE TABLE IF NOT EXISTS study_accounts(source TEXT PRIMARY KEY,owner TEXT NOT NULL)')
    c.execute('INSERT OR IGNORE INTO study_accounts VALUES(?,?)',(cfg.canvas_url,_identity(cfg).hex()))
    c.execute('CREATE TABLE IF NOT EXISTS study_owners(event_id INTEGER PRIMARY KEY,owner TEXT NOT NULL)')
    c.execute('''INSERT OR IGNORE INTO study_owners
                 SELECT b.event_id,a.owner FROM study_blocks b JOIN ddl d ON d.id=b.assignment
                 JOIN study_accounts a ON a.source=d.source''')
    c.execute('''CREATE TRIGGER IF NOT EXISTS study_bind AFTER INSERT ON study_blocks BEGIN
                 INSERT INTO study_owners SELECT NEW.event_id,a.owner FROM ddl d
                 JOIN study_accounts a ON a.source=d.source WHERE d.id=NEW.assignment;
                 END''')
    c.execute('''CREATE TABLE IF NOT EXISTS study_refs(
                 event_id INTEGER,source TEXT,rev INTEGER,seq INTEGER,
                 PRIMARY KEY(event_id,source,rev,seq))''')
    c.execute('CREATE INDEX IF NOT EXISTS study_ref_source ON study_refs(source,seq)')
    c.execute('''CREATE TRIGGER IF NOT EXISTS study_unlink AFTER DELETE ON kb_chunks BEGIN
                 DELETE FROM study_refs WHERE source=OLD.source AND seq=OLD.seq;
                 END''')
    c.execute('''CREATE TABLE IF NOT EXISTS study_timers(
                 owner TEXT NOT NULL,obj TEXT NOT NULL,event_id INTEGER NOT NULL,session TEXT NOT NULL,
                 phase TEXT NOT NULL CHECK(phase IN ('running','paused','review','closed')),
                 started INTEGER NOT NULL,elapsed INTEGER NOT NULL,carry INTEGER NOT NULL,
                 PRIMARY KEY(owner,obj))''')
    c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS study_open ON study_timers(owner) WHERE phase!='closed'""")
    # Never post downtime as measured work. Keep the last running anchor for review.
    c.execute("UPDATE study_timers SET phase='review' WHERE phase='running'")


def cleanup_tasks(c,before,cid=None):
    return c.execute("""UPDATE tasks SET checkpoint=NULL,steps='[]',timeline='[]',revision=revision+1
        WHERE updated<=? AND (? IS NULL OR chat=?) AND state IN ('failed','partial','interrupted','cancelled','succeeded')
        AND (checkpoint IS NOT NULL OR steps!='[]' OR timeline!='[]')""",(before,cid,cid)).rowcount

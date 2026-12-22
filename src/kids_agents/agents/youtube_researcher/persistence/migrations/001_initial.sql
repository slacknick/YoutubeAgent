CREATE TABLE IF NOT EXISTS research_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    region TEXT NOT NULL,
    language TEXT NOT NULL,
    query_json TEXT NOT NULL,
    source TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL,
    search_calls_used INTEGER NOT NULL DEFAULT 0,
    general_quota_used INTEGER NOT NULL DEFAULT 0,
    cache_hits INTEGER NOT NULL DEFAULT 0,
    cache_status TEXT NOT NULL DEFAULT 'none',
    error_message TEXT
);
CREATE TABLE IF NOT EXISTS keywords (
    keyword_id INTEGER PRIMARY KEY,
    keyword TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS videos (
    video_id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(channel_id),
    title TEXT NOT NULL,
    published_at TEXT NOT NULL,
    duration_seconds INTEGER,
    tags_json TEXT NOT NULL DEFAULT '[]',
    category TEXT,
    category_id TEXT,
    language TEXT,
    description TEXT,
    source TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS channels (
    channel_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT,
    country TEXT,
    language TEXT,
    description TEXT,
    source TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS video_snapshots (
    snapshot_id INTEGER PRIMARY KEY,
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
    collected_at TEXT NOT NULL,
    view_count INTEGER,
    like_count INTEGER,
    comment_count INTEGER,
    from_cache INTEGER NOT NULL DEFAULT 0,
    UNIQUE(run_id, video_id),
    UNIQUE(video_id, collected_at)
);
CREATE TABLE IF NOT EXISTS channel_snapshots (
    snapshot_id INTEGER PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(channel_id),
    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
    collected_at TEXT NOT NULL,
    subscriber_count INTEGER,
    total_view_count INTEGER,
    video_count INTEGER,
    from_cache INTEGER NOT NULL DEFAULT 0,
    UNIQUE(run_id, channel_id),
    UNIQUE(channel_id, collected_at)
);
CREATE TABLE IF NOT EXISTS search_results (
    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
    keyword_id INTEGER NOT NULL REFERENCES keywords(keyword_id),
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    position INTEGER NOT NULL,
    searched_at TEXT NOT NULL,
    from_cache INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(run_id, keyword_id, video_id)
);
CREATE TABLE IF NOT EXISTS topic_scores (
    run_id TEXT NOT NULL REFERENCES research_runs(run_id),
    keyword_id INTEGER NOT NULL REFERENCES keywords(keyword_id),
    opportunity_score REAL,
    classification TEXT NOT NULL,
    components_json TEXT NOT NULL,
    coverage REAL NOT NULL,
    formula_version TEXT NOT NULL,
    PRIMARY KEY(run_id, keyword_id)
);
CREATE INDEX IF NOT EXISTS idx_video_snapshots_video_time ON video_snapshots(video_id, collected_at);
CREATE INDEX IF NOT EXISTS idx_channel_snapshots_channel_time ON channel_snapshots(channel_id, collected_at);
CREATE INDEX IF NOT EXISTS idx_search_results_keyword_time ON search_results(keyword_id, searched_at);
CREATE INDEX IF NOT EXISTS idx_topic_scores_keyword_run ON topic_scores(keyword_id, run_id);

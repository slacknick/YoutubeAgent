ALTER TABLE video_snapshots ADD COLUMN from_cache INTEGER NOT NULL DEFAULT 0;
ALTER TABLE channel_snapshots ADD COLUMN from_cache INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS ux_video_snapshots_video_time ON video_snapshots(video_id, collected_at);
CREATE UNIQUE INDEX IF NOT EXISTS ux_channel_snapshots_channel_time ON channel_snapshots(channel_id, collected_at);

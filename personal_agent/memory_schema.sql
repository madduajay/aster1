CREATE TABLE IF NOT EXISTS memory_migrations(version INTEGER PRIMARY KEY,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_outbox(
 kind TEXT NOT NULL,source_id INTEGER NOT NULL,PRIMARY KEY(kind,source_id));
CREATE TABLE IF NOT EXISTS memory_l0(
 id INTEGER PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),session_id TEXT NOT NULL REFERENCES sessions(id),
 kind TEXT NOT NULL,source_id INTEGER NOT NULL,agent TEXT NOT NULL,payload TEXT NOT NULL,
 eligible INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL,UNIQUE(kind,source_id));
CREATE INDEX IF NOT EXISTS memory_l0_user ON memory_l0(user_id,id);
CREATE TABLE IF NOT EXISTS memory_l1(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),session_id TEXT REFERENCES sessions(id),
 kind TEXT NOT NULL,text TEXT NOT NULL,memory_key TEXT NOT NULL,source_message INTEGER NOT NULL REFERENCES messages(id),
 evidence TEXT NOT NULL,source_fact INTEGER REFERENCES facts(id) ON DELETE CASCADE,
 confidence REAL NOT NULL,status TEXT NOT NULL DEFAULT 'active',created REAL NOT NULL,updated REAL NOT NULL,
 source_event INTEGER REFERENCES events(id));
CREATE INDEX IF NOT EXISTS memory_l1_user ON memory_l1(user_id,status,session_id);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_l1_fts USING fts5(note_id UNINDEXED,text);
CREATE TABLE IF NOT EXISTS memory_l1_sources(
 note_id TEXT NOT NULL REFERENCES memory_l1(id) ON DELETE CASCADE,episode_id INTEGER NOT NULL REFERENCES memory_l0(id),
 PRIMARY KEY(note_id,episode_id));
CREATE TABLE IF NOT EXISTS memory_l1_embeddings(
 note_id TEXT PRIMARY KEY REFERENCES memory_l1(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),
 model TEXT NOT NULL,dimensions INTEGER NOT NULL,content_hash TEXT NOT NULL,vector BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS ontology_versions(
 id INTEGER PRIMARY KEY,parent_id INTEGER REFERENCES ontology_versions(id),schema_json TEXT NOT NULL,
 created REAL NOT NULL,proposal_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS ontology_proposals(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),run_id TEXT NOT NULL,base_version INTEGER NOT NULL,
 changes TEXT NOT NULL,evidence_ids TEXT NOT NULL,status TEXT NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_l2_entities(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),entity_type TEXT NOT NULL,label TEXT NOT NULL,
 properties TEXT NOT NULL,
 ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id),UNIQUE(user_id,entity_type,label));
CREATE TABLE IF NOT EXISTS memory_l2_edges(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),subject_id TEXT NOT NULL REFERENCES memory_l2_entities(id),
 relationship TEXT NOT NULL,object_id TEXT NOT NULL REFERENCES memory_l2_entities(id),
 properties TEXT NOT NULL,confidence REAL NOT NULL,valid_from REAL NOT NULL,valid_until REAL,
 ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id));
CREATE TABLE IF NOT EXISTS memory_l2_evidence(
 edge_id TEXT NOT NULL REFERENCES memory_l2_edges(id) ON DELETE CASCADE,
 note_id TEXT NOT NULL REFERENCES memory_l1(id) ON DELETE CASCADE,PRIMARY KEY(edge_id,note_id));
CREATE TABLE IF NOT EXISTS memory_l3(
 user_id TEXT PRIMARY KEY REFERENCES users(id),summary TEXT NOT NULL,note_ids TEXT NOT NULL,
 memory_version INTEGER NOT NULL,ontology_version INTEGER NOT NULL,updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_l3_insights(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES memory_l3(user_id) ON DELETE CASCADE,
 kind TEXT NOT NULL,text TEXT NOT NULL,confidence REAL NOT NULL,note_ids TEXT NOT NULL,
 edge_ids TEXT NOT NULL,first_seen REAL NOT NULL,last_seen REAL NOT NULL,expires REAL);
CREATE INDEX IF NOT EXISTS memory_l3_insights_user ON memory_l3_insights(user_id);
CREATE TABLE IF NOT EXISTS memory_dream_runs(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),stage TEXT NOT NULL,
 state TEXT NOT NULL,memory_version INTEGER NOT NULL,source_watermark INTEGER NOT NULL,
 message_watermark INTEGER NOT NULL,created REAL NOT NULL,completed REAL,error TEXT,attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS memory_dream_proposals(
 id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES memory_dream_runs(id),kind TEXT NOT NULL,payload TEXT NOT NULL,
 status TEXT NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_user_settings(
 user_id TEXT PRIMARY KEY REFERENCES users(id),enabled INTEGER NOT NULL DEFAULT 1,timezone TEXT NOT NULL,
 d1_idle_seconds INTEGER NOT NULL DEFAULT 1800,d2_hour INTEGER NOT NULL DEFAULT 2);
CREATE TABLE IF NOT EXISTS memory_note_inbox(
 id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),session_id TEXT NOT NULL REFERENCES sessions(id),
 agent TEXT NOT NULL,source_message INTEGER NOT NULL REFERENCES messages(id),payload TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending',created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory_response_notes(
 message_id INTEGER NOT NULL REFERENCES messages(id),note_id TEXT NOT NULL REFERENCES memory_l1(id) ON DELETE CASCADE,
 PRIMARY KEY(message_id,note_id));
CREATE TABLE IF NOT EXISTS memory_episode_reviews(
 episode_id INTEGER PRIMARY KEY REFERENCES memory_l0(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id),run_id TEXT NOT NULL REFERENCES memory_dream_runs(id),
 outcome TEXT NOT NULL,category TEXT NOT NULL,reason TEXT NOT NULL,note_ids TEXT NOT NULL,
 source_payload TEXT NOT NULL,created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS memory_episode_reviews_user ON memory_episode_reviews(user_id,run_id);
CREATE TABLE IF NOT EXISTS memory_graph_reviews(
 note_id TEXT NOT NULL REFERENCES memory_l1(id) ON DELETE CASCADE,run_id TEXT NOT NULL REFERENCES memory_dream_runs(id),
 user_id TEXT NOT NULL REFERENCES users(id),outcome TEXT NOT NULL,reason TEXT NOT NULL,
 source_text TEXT NOT NULL,ontology_version INTEGER NOT NULL,created REAL NOT NULL,PRIMARY KEY(note_id,run_id));
CREATE TRIGGER IF NOT EXISTS memory_capture_message AFTER INSERT ON messages BEGIN
 INSERT OR IGNORE INTO memory_outbox VALUES('message',new.id);
END;
CREATE TRIGGER IF NOT EXISTS memory_capture_event AFTER INSERT ON events
WHEN new.kind IN ('availability_result','travel_draft_updated','browser_result','trip_plan','trip_plan_progress') BEGIN
 INSERT OR IGNORE INTO memory_outbox VALUES('event',new.id);
END;
CREATE TRIGGER IF NOT EXISTS memory_note_insert AFTER INSERT ON memory_l1 BEGIN
 INSERT INTO memory_l1_fts(note_id,text) VALUES(new.id,new.text);
END;
CREATE TRIGGER IF NOT EXISTS memory_note_delete AFTER DELETE ON memory_l1 BEGIN
 DELETE FROM memory_l1_fts WHERE note_id=old.id;
 DELETE FROM memory_l3 WHERE user_id=old.user_id;
 DELETE FROM memory_l2_edges WHERE user_id=old.user_id AND NOT EXISTS(
   SELECT 1 FROM memory_l2_evidence e WHERE e.edge_id=memory_l2_edges.id);
END;
CREATE TRIGGER IF NOT EXISTS memory_note_dependencies BEFORE DELETE ON memory_l1 BEGIN
 INSERT OR IGNORE INTO context_exclusions SELECT message_id,'Derived memory withdrawn' FROM memory_response_notes WHERE note_id=old.id;
 UPDATE sessions SET summary='',covered=context_floor WHERE id IN(
   SELECT m.session_id FROM messages m JOIN memory_response_notes d ON d.message_id=m.id WHERE d.note_id=old.id);
 DELETE FROM summary_snapshots WHERE session_id IN(
   SELECT m.session_id FROM messages m JOIN memory_response_notes d ON d.message_id=m.id WHERE d.note_id=old.id);
 DELETE FROM memory_l2_edges WHERE id IN (SELECT edge_id FROM memory_l2_evidence WHERE note_id=old.id);
END;
CREATE TRIGGER IF NOT EXISTS memory_edge_delete AFTER DELETE ON memory_l2_edges BEGIN
 DELETE FROM memory_l2_entities WHERE user_id=old.user_id AND NOT EXISTS(
   SELECT 1 FROM memory_l2_edges WHERE subject_id=memory_l2_entities.id OR object_id=memory_l2_entities.id);
END;

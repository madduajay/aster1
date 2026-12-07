CREATE TABLE IF NOT EXISTS memory_active_registry(
 user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 tenant_id TEXT NOT NULL DEFAULT 'aster', last_activity_at REAL NOT NULL DEFAULT 0,active_until REAL NOT NULL DEFAULT 0,
 latest_allocated_sequence INTEGER NOT NULL DEFAULT 0,latest_committed_sequence INTEGER NOT NULL DEFAULT 0,
 light_processed_sequence INTEGER NOT NULL DEFAULT 0,light_last_run_at REAL,light_next_due_at REAL,light_schedule_token TEXT,
 deep_last_run_at REAL,deep_next_due_at REAL,deep_schedule_token TEXT,deep_processed_memory_version INTEGER NOT NULL DEFAULT 0,
 deep_dirty INTEGER NOT NULL DEFAULT 0,lease_owner TEXT,lease_expires_at REAL NOT NULL DEFAULT 0,fencing_token INTEGER NOT NULL DEFAULT 0,
 memory_version INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS memory_l0_records(
 episode_id INTEGER PRIMARY KEY REFERENCES memory_l0(id) ON DELETE CASCADE,
 user_id TEXT NOT NULL REFERENCES users(id),ingest_sequence INTEGER NOT NULL,event_time REAL NOT NULL,ingested_at REAL NOT NULL,
 domain TEXT NOT NULL DEFAULT 'global',turn_id TEXT,model_id TEXT,UNIQUE(user_id,ingest_sequence));
CREATE TABLE IF NOT EXISTS memory_l1_metadata(
 note_id TEXT PRIMARY KEY REFERENCES memory_l1(id) ON DELETE CASCADE,domain TEXT NOT NULL DEFAULT 'global',
 memory_type TEXT NOT NULL DEFAULT 'semantic',category TEXT NOT NULL,normalized_value TEXT NOT NULL DEFAULT '{}',
 importance REAL NOT NULL DEFAULT 0.5,reinforcement_count INTEGER NOT NULL DEFAULT 1,source_type TEXT NOT NULL DEFAULT 'explicit',
 valid_from REAL NOT NULL,valid_until REAL,superseded_by TEXT,version INTEGER NOT NULL DEFAULT 1,dreaming_run_id TEXT);
CREATE INDEX IF NOT EXISTS memory_note_domain ON memory_l1_metadata(domain,note_id);
CREATE TABLE IF NOT EXISTS memory_l2_node_metadata(
 entity_id TEXT PRIMARY KEY REFERENCES memory_l2_entities(id) ON DELETE CASCADE,domain TEXT NOT NULL DEFAULT 'global',
 description TEXT NOT NULL DEFAULT '',created_at REAL NOT NULL,updated_at REAL NOT NULL,status TEXT NOT NULL DEFAULT 'active',version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS memory_l2_reverse_edges(
 edge_id TEXT PRIMARY KEY REFERENCES memory_l2_edges(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),
 target_entity_id TEXT NOT NULL,relationship TEXT NOT NULL,source_entity_id TEXT NOT NULL,updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS memory_reverse_customer_target ON memory_l2_reverse_edges(user_id,target_entity_id,relationship);
CREATE INDEX IF NOT EXISTS memory_forward_customer_source ON memory_l2_edges(user_id,subject_id,relationship);
CREATE TABLE IF NOT EXISTS memory_l2_entity_index(
 user_id TEXT NOT NULL REFERENCES users(id),entity_type TEXT NOT NULL,normalized_alias TEXT NOT NULL,
 entity_id TEXT NOT NULL REFERENCES memory_l2_entities(id) ON DELETE CASCADE,source TEXT NOT NULL DEFAULT 'canonical',
 match_confidence REAL NOT NULL DEFAULT 1,status TEXT NOT NULL DEFAULT 'active',PRIMARY KEY(user_id,entity_type,normalized_alias,entity_id));
CREATE TABLE IF NOT EXISTS memory_shared_entities(
 tenant_id TEXT NOT NULL,entity_id TEXT NOT NULL,entity_type TEXT NOT NULL,canonical_name TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',
 properties TEXT NOT NULL DEFAULT '{}',ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id),
 PRIMARY KEY(tenant_id,entity_id));
CREATE TABLE IF NOT EXISTS memory_entity_references(
 entity_id TEXT PRIMARY KEY REFERENCES memory_l2_entities(id) ON DELETE CASCADE,tenant_id TEXT NOT NULL,shared_entity_id TEXT NOT NULL,
 FOREIGN KEY(tenant_id,shared_entity_id) REFERENCES memory_shared_entities(tenant_id,entity_id));
CREATE TABLE IF NOT EXISTS memory_l3_summaries(
 user_id TEXT NOT NULL REFERENCES users(id),domain TEXT NOT NULL,summary_type TEXT NOT NULL,
 text TEXT NOT NULL,sentences TEXT NOT NULL,note_ids TEXT NOT NULL,node_ids TEXT NOT NULL DEFAULT '[]',edge_ids TEXT NOT NULL DEFAULT '[]',
 dreaming_run_id TEXT,confidence REAL NOT NULL DEFAULT 0,generated_at REAL NOT NULL,valid_until REAL,
 memory_version INTEGER NOT NULL,source_watermark INTEGER NOT NULL DEFAULT 0,ontology_version INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'active',
 PRIMARY KEY(user_id,domain,summary_type));
CREATE TABLE IF NOT EXISTS memory_ontology_entities(
 namespace TEXT NOT NULL,ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id),entity_type TEXT NOT NULL,
 description TEXT NOT NULL,parent_type TEXT,required_attributes TEXT NOT NULL DEFAULT '{}',optional_attributes TEXT NOT NULL DEFAULT '{}',
 attribute_types TEXT NOT NULL DEFAULT '{}',constraints_json TEXT NOT NULL DEFAULT '{}',status TEXT NOT NULL DEFAULT 'published',
 PRIMARY KEY(namespace,ontology_version,entity_type));
CREATE TABLE IF NOT EXISTS memory_ontology_relationships(
 namespace TEXT NOT NULL,ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id),relationship_type TEXT NOT NULL,
 description TEXT NOT NULL DEFAULT '',allowed_source_types TEXT NOT NULL,allowed_target_types TEXT NOT NULL,cardinality TEXT,
 symmetric INTEGER NOT NULL DEFAULT 0,inverse_relationship TEXT,allowed_attributes TEXT NOT NULL DEFAULT '{}',status TEXT NOT NULL DEFAULT 'published',
 PRIMARY KEY(namespace,ontology_version,relationship_type));
CREATE TABLE IF NOT EXISTS memory_ontology_rules(
 namespace TEXT NOT NULL,ontology_version INTEGER NOT NULL REFERENCES ontology_versions(id),rule_id TEXT NOT NULL,
 rule_type TEXT NOT NULL,description TEXT NOT NULL,condition_json TEXT NOT NULL,conclusion_json TEXT NOT NULL,
 confidence_policy TEXT NOT NULL,priority INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'candidate',approved_by TEXT,
 PRIMARY KEY(namespace,ontology_version,rule_id));
CREATE TABLE IF NOT EXISTS memory_ontology_registry(
 namespace TEXT NOT NULL,version INTEGER NOT NULL REFERENCES ontology_versions(id),schema_hash TEXT NOT NULL,parent_version INTEGER,
 published_at REAL NOT NULL,status TEXT NOT NULL DEFAULT 'published',change_description TEXT NOT NULL DEFAULT '',PRIMARY KEY(namespace,version));
CREATE TABLE IF NOT EXISTS memory_ontology_current(namespace TEXT PRIMARY KEY,version INTEGER NOT NULL REFERENCES ontology_versions(id));
CREATE TABLE IF NOT EXISTS memory_dreaming_due_index(
 job_type TEXT NOT NULL CHECK(job_type IN ('D1','D2')),shard INTEGER NOT NULL,due_at REAL NOT NULL,user_id TEXT NOT NULL REFERENCES users(id),
 schedule_token TEXT NOT NULL,created_at REAL NOT NULL,priority INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(job_type,user_id));
CREATE INDEX IF NOT EXISTS memory_due_scan ON memory_dreaming_due_index(due_at,job_type,shard);
CREATE TABLE IF NOT EXISTS memory_schedule_dirty(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS memory_dreaming_execution(
 run_id TEXT PRIMARY KEY REFERENCES memory_dream_runs(id) ON DELETE CASCADE,user_id TEXT NOT NULL REFERENCES users(id),
 from_sequence INTEGER NOT NULL DEFAULT 0,to_sequence INTEGER NOT NULL DEFAULT 0,input_memory_version INTEGER NOT NULL,ontology_version INTEGER NOT NULL,
 fencing_token INTEGER,notes_created INTEGER NOT NULL DEFAULT 0,nodes_created INTEGER NOT NULL DEFAULT 0,edges_created INTEGER NOT NULL DEFAULT 0,
 summaries_updated INTEGER NOT NULL DEFAULT 0,input_tokens INTEGER,output_tokens INTEGER,model_id TEXT,duration_ms INTEGER,
 retryable INTEGER NOT NULL DEFAULT 1);

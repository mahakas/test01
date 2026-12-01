BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> a04a943af8b1

CREATE TABLE grades (
    id SERIAL NOT NULL, 
    number INTEGER NOT NULL, 
    title VARCHAR(120) NOT NULL, 
    has_major BOOLEAN NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (number)
);

CREATE TABLE majors (
    id SERIAL NOT NULL, 
    title VARCHAR(120) NOT NULL, 
    code VARCHAR(64) NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (code)
);

CREATE TYPE book_status AS ENUM ('created', 'ingesting', 'ready', 'failed');

CREATE TABLE books (
    id SERIAL NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    grade_id INTEGER NOT NULL, 
    major_id INTEGER, 
    pdf_file_path VARCHAR(1024) NOT NULL, 
    total_pdf_pages INTEGER NOT NULL, 
    status book_status NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(grade_id) REFERENCES grades (id), 
    FOREIGN KEY(major_id) REFERENCES majors (id)
);

CREATE TYPE page_status AS ENUM ('pending', 'done', 'failed', 'needs_review');

CREATE TABLE book_pages (
    id SERIAL NOT NULL, 
    book_id INTEGER NOT NULL, 
    pdf_page_index INTEGER NOT NULL, 
    printed_page_number INTEGER, 
    chapter_number INTEGER, 
    chapter_title VARCHAR(255), 
    markdown_content TEXT NOT NULL, 
    visual_elements JSONB NOT NULL, 
    page_image_path VARCHAR(1024) NOT NULL, 
    status page_status NOT NULL, 
    error_message TEXT, 
    extraction_model VARCHAR(255), 
    prompt_tokens INTEGER, 
    completion_tokens INTEGER, 
    warnings JSONB NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(book_id) REFERENCES books (id), 
    CONSTRAINT uq_bookpage_book_page UNIQUE (book_id, pdf_page_index)
);

INSERT INTO alembic_version (version_num) VALUES ('a04a943af8b1') RETURNING alembic_version.version_num;

-- Running upgrade a04a943af8b1 -> 7562ccf427ce

ALTER TABLE book_pages ADD COLUMN edited_by_human BOOLEAN DEFAULT false NOT NULL;

UPDATE alembic_version SET version_num='7562ccf427ce' WHERE alembic_version.version_num = 'a04a943af8b1';

-- Running upgrade 7562ccf427ce -> c398e215d1aa

CREATE TABLE exam_sessions (
    id VARCHAR(36) NOT NULL, 
    book_id INTEGER NOT NULL, 
    user_id VARCHAR(64), 
    grade_number INTEGER NOT NULL, 
    major_code VARCHAR(64) NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    exam_type VARCHAR(32) NOT NULL, 
    time_limit_seconds INTEGER NOT NULL, 
    status VARCHAR(20) DEFAULT 'active' NOT NULL, 
    questions JSONB NOT NULL, 
    submitted_answers JSONB, 
    report_card JSONB, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    submitted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(book_id) REFERENCES books (id)
);

CREATE INDEX ix_exam_sessions_book_id ON exam_sessions (book_id);

CREATE INDEX ix_exam_sessions_user_id ON exam_sessions (user_id);

UPDATE alembic_version SET version_num='c398e215d1aa' WHERE alembic_version.version_num = '7562ccf427ce';

-- Running upgrade c398e215d1aa -> d4f8b92a1e3c

CREATE TABLE chat_sessions (
    id VARCHAR(36) NOT NULL, 
    book_id INTEGER NOT NULL, 
    user_id VARCHAR(64), 
    grade_number INTEGER NOT NULL, 
    major_code VARCHAR(64) NOT NULL, 
    mode VARCHAR(32) DEFAULT 'tutor' NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    messages JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(book_id) REFERENCES books (id)
);

CREATE INDEX ix_chat_sessions_book_id ON chat_sessions (book_id);

CREATE INDEX ix_chat_sessions_user_id ON chat_sessions (user_id);

UPDATE alembic_version SET version_num='d4f8b92a1e3c' WHERE alembic_version.version_num = 'c398e215d1aa';

-- Running upgrade d4f8b92a1e3c -> e5a7c1d39b2f

CREATE TABLE plans (
    id SERIAL NOT NULL, 
    code VARCHAR(32) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    description TEXT DEFAULT '' NOT NULL, 
    price_toman INTEGER NOT NULL, 
    token_quota INTEGER NOT NULL, 
    duration_days INTEGER NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    sort_order INTEGER DEFAULT '1' NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_plans_code UNIQUE (code)
);

CREATE INDEX ix_plans_code ON plans (code);

CREATE TABLE billing_settings (
    id SERIAL NOT NULL, 
    token_price_per_1k_toman INTEGER DEFAULT '1000' NOT NULL, 
    starter_tokens INTEGER DEFAULT '15000' NOT NULL, 
    starter_duration_days INTEGER DEFAULT '7' NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id)
);

CREATE TABLE users (
    id VARCHAR(36) NOT NULL, 
    phone_number VARCHAR(20) NOT NULL, 
    full_name VARCHAR(120), 
    plan_code VARCHAR(32) DEFAULT 'trial' NOT NULL, 
    plan_title VARCHAR(120) DEFAULT 'هدیه ثبت‌نام' NOT NULL, 
    tokens_total INTEGER DEFAULT '0' NOT NULL, 
    tokens_remaining INTEGER DEFAULT '0' NOT NULL, 
    tokens_used_total INTEGER DEFAULT '0' NOT NULL, 
    plan_started_at TIMESTAMP WITH TIME ZONE, 
    plan_expires_at TIMESTAMP WITH TIME ZONE, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_users_phone_number UNIQUE (phone_number)
);

CREATE INDEX ix_users_phone_number ON users (phone_number);

CREATE INDEX ix_users_plan_code ON users (plan_code);

CREATE TABLE otp_codes (
    id VARCHAR(36) NOT NULL, 
    phone_number VARCHAR(20) NOT NULL, 
    code_hash VARCHAR(128) NOT NULL, 
    attempts INTEGER DEFAULT '0' NOT NULL, 
    max_attempts INTEGER DEFAULT '5' NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    consumed_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_otp_codes_phone_number ON otp_codes (phone_number);

CREATE TABLE payment_transactions (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    plan_code VARCHAR(32) NOT NULL, 
    plan_name VARCHAR(120) NOT NULL, 
    amount_toman INTEGER NOT NULL, 
    tokens_granted INTEGER NOT NULL, 
    duration_days INTEGER NOT NULL, 
    provider VARCHAR(32) NOT NULL, 
    authority VARCHAR(128), 
    ref_id VARCHAR(128), 
    status VARCHAR(24) DEFAULT 'pending' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    paid_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_payment_transactions_user_id ON payment_transactions (user_id);

CREATE INDEX ix_payment_transactions_authority ON payment_transactions (authority);

CREATE TABLE token_usage_logs (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    action VARCHAR(32) NOT NULL, 
    book_id INTEGER, 
    prompt_tokens INTEGER DEFAULT '0' NOT NULL, 
    completion_tokens INTEGER DEFAULT '0' NOT NULL, 
    total_tokens INTEGER DEFAULT '0' NOT NULL, 
    cost_toman INTEGER DEFAULT '0' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_token_usage_logs_user_id ON token_usage_logs (user_id);

CREATE INDEX ix_token_usage_logs_created_at ON token_usage_logs (created_at);

UPDATE alembic_version SET version_num='e5a7c1d39b2f' WHERE alembic_version.version_num = 'd4f8b92a1e3c';

-- Running upgrade e5a7c1d39b2f -> f1a2b3c4d5e6

ALTER TABLE plans ADD COLUMN storage_quota_bytes BIGINT DEFAULT '104857600' NOT NULL;

UPDATE plans SET storage_quota_bytes = 104857600 WHERE code = 'normal';

UPDATE plans SET storage_quota_bytes = 262144000 WHERE code = 'pro';

UPDATE plans SET storage_quota_bytes = 1073741824 WHERE code = 'vip';

ALTER TABLE billing_settings ADD COLUMN starter_storage_bytes BIGINT DEFAULT '26214400' NOT NULL;

ALTER TABLE users ADD COLUMN first_name VARCHAR(80);

ALTER TABLE users ADD COLUMN last_name VARCHAR(80);

ALTER TABLE users ADD COLUMN email VARCHAR(255);

ALTER TABLE users ADD COLUMN avatar_path VARCHAR(512);

ALTER TABLE users ADD COLUMN role VARCHAR(32) DEFAULT 'student' NOT NULL;

ALTER TABLE users ADD COLUMN preferences JSONB DEFAULT '{}' NOT NULL;

CREATE TABLE user_sessions (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    token_nonce VARCHAR(64) NOT NULL, 
    user_agent VARCHAR(512), 
    ip_address VARCHAR(64), 
    last_seen_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id), 
    CONSTRAINT uq_user_sessions_token_nonce UNIQUE (token_nonce)
);

CREATE INDEX ix_user_sessions_user_id ON user_sessions (user_id);

CREATE INDEX ix_user_sessions_token_nonce ON user_sessions (token_nonce);

CREATE TABLE user_files (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    original_filename VARCHAR(255) NOT NULL, 
    storage_path VARCHAR(1024) NOT NULL, 
    mime_type VARCHAR(120) NOT NULL, 
    category VARCHAR(24) NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    source_context VARCHAR(48) DEFAULT 'personal_upload' NOT NULL, 
    chat_session_id VARCHAR(36), 
    book_id INTEGER, 
    status VARCHAR(24) DEFAULT 'active' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_user_files_user_id ON user_files (user_id);

CREATE INDEX ix_user_files_category ON user_files (category);

CREATE INDEX ix_user_files_chat_session_id ON user_files (chat_session_id);

CREATE INDEX ix_user_files_created_at ON user_files (created_at);

UPDATE alembic_version SET version_num='f1a2b3c4d5e6' WHERE alembic_version.version_num = 'e5a7c1d39b2f';

-- Running upgrade f1a2b3c4d5e6 -> a2b3c4d5e6f7

ALTER TABLE billing_settings ADD COLUMN admin_preferences JSONB DEFAULT '{}' NOT NULL;

ALTER TABLE book_pages ADD COLUMN original_markdown_content TEXT;

UPDATE alembic_version SET version_num='a2b3c4d5e6f7' WHERE alembic_version.version_num = 'f1a2b3c4d5e6';

-- Running upgrade a2b3c4d5e6f7 -> b3c4d5e6f7a8

ALTER TABLE billing_settings ADD COLUMN system_config JSONB DEFAULT '{}' NOT NULL;

UPDATE alembic_version SET version_num='b3c4d5e6f7a8' WHERE alembic_version.version_num = 'a2b3c4d5e6f7';

-- Running upgrade b3c4d5e6f7a8 -> c7d8e9f0a1b2

ALTER TABLE users ADD COLUMN grade_level INTEGER;

ALTER TABLE users ADD COLUMN major VARCHAR(64);

ALTER TABLE users ADD COLUMN plan_id INTEGER;

CREATE TABLE ai_providers (
    id SERIAL NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    provider_type VARCHAR(32) NOT NULL, 
    base_url VARCHAR(512), 
    encrypted_api_key TEXT, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    capabilities JSONB NOT NULL, 
    extra_config JSONB NOT NULL, 
    last_test_status VARCHAR(24), 
    last_test_latency_ms INTEGER, 
    last_test_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (name)
);

CREATE TABLE feature_model_routes (
    id SERIAL NOT NULL, 
    feature_key VARCHAR(64) NOT NULL, 
    provider_id INTEGER NOT NULL, 
    model_name VARCHAR(255) NOT NULL, 
    temperature FLOAT DEFAULT '0.2' NOT NULL, 
    max_tokens INTEGER, 
    fallback_provider_id INTEGER, 
    fallback_model_name VARCHAR(255), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(provider_id) REFERENCES ai_providers (id), 
    FOREIGN KEY(fallback_provider_id) REFERENCES ai_providers (id)
);

CREATE INDEX ix_feature_model_routes_feature_key ON feature_model_routes (feature_key);

CREATE TABLE user_quotas (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    feature_key VARCHAR(64) DEFAULT '*' NOT NULL, 
    daily_tokens_used INTEGER DEFAULT '0' NOT NULL, 
    monthly_tokens_used INTEGER DEFAULT '0' NOT NULL, 
    daily_requests_used INTEGER DEFAULT '0' NOT NULL, 
    window_date VARCHAR(10) NOT NULL, 
    window_month VARCHAR(7) NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_user_quotas_user_id ON user_quotas (user_id);

CREATE TABLE ai_audit_logs (
    id VARCHAR(36) NOT NULL, 
    user_id VARCHAR(36), 
    session_id VARCHAR(64), 
    feature_key VARCHAR(64) NOT NULL, 
    skill_id VARCHAR(64), 
    provider_id INTEGER, 
    model_name VARCHAR(255), 
    request_messages_json JSONB NOT NULL, 
    response_text TEXT, 
    rag_citations_json JSONB NOT NULL, 
    rag_hit_count INTEGER DEFAULT '0' NOT NULL, 
    tokens_in INTEGER DEFAULT '0' NOT NULL, 
    tokens_out INTEGER DEFAULT '0' NOT NULL, 
    estimated_cost_usd FLOAT DEFAULT '0' NOT NULL, 
    latency_ms INTEGER DEFAULT '0' NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    error_message TEXT, 
    flag_reason VARCHAR(255), 
    flagged_by VARCHAR(36), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_ai_audit_logs_user_id ON ai_audit_logs (user_id);

CREATE INDEX ix_ai_audit_logs_created_at ON ai_audit_logs (created_at);

CREATE INDEX ix_ai_audit_logs_feature_key ON ai_audit_logs (feature_key);

CREATE INDEX ix_ai_audit_logs_status ON ai_audit_logs (status);

UPDATE alembic_version SET version_num='c7d8e9f0a1b2' WHERE alembic_version.version_num = 'b3c4d5e6f7a8';

-- Running upgrade c7d8e9f0a1b2 -> d8e9f0a1b2c3

CREATE TABLE capabilities (
    key VARCHAR(64) NOT NULL, 
    title_fa VARCHAR(120) NOT NULL, 
    description_fa TEXT NOT NULL, 
    icon VARCHAR(64), 
    is_enabled BOOLEAN DEFAULT true NOT NULL, 
    allowed_roles_json JSONB NOT NULL, 
    allowed_plans_json JSONB NOT NULL, 
    default_route_key VARCHAR(64), 
    config_json JSONB NOT NULL, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (key)
);

CREATE TABLE skills (
    id SERIAL NOT NULL, 
    slug VARCHAR(96) NOT NULL, 
    capability_key VARCHAR(64) NOT NULL, 
    title_fa VARCHAR(160) NOT NULL, 
    subject_scope VARCHAR(64), 
    grade_scope VARCHAR(64), 
    system_prompt TEXT NOT NULL, 
    pedagogy_rules_md TEXT NOT NULL, 
    output_schema_json JSONB NOT NULL, 
    safety_gate_rules TEXT NOT NULL, 
    version INTEGER DEFAULT '1' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    updated_by VARCHAR(120), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_skills_slug UNIQUE (slug), 
    FOREIGN KEY(capability_key) REFERENCES capabilities (key)
);

CREATE INDEX ix_skills_capability_key ON skills (capability_key);

CREATE TABLE skill_versions (
    id SERIAL NOT NULL, 
    skill_id INTEGER NOT NULL, 
    version INTEGER NOT NULL, 
    system_prompt TEXT NOT NULL, 
    pedagogy_rules_md TEXT NOT NULL, 
    output_schema_json JSONB NOT NULL, 
    safety_gate_rules TEXT NOT NULL, 
    change_note TEXT, 
    created_by VARCHAR(120), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_skill_versions_skill_version UNIQUE (skill_id, version), 
    FOREIGN KEY(skill_id) REFERENCES skills (id)
);

CREATE INDEX ix_skill_versions_skill_id ON skill_versions (skill_id);

CREATE TABLE kb_ingestion_jobs (
    id VARCHAR(36) NOT NULL, 
    book_id INTEGER NOT NULL, 
    status VARCHAR(24) NOT NULL, 
    total_pages INTEGER DEFAULT '0' NOT NULL, 
    processed_pages INTEGER DEFAULT '0' NOT NULL, 
    failed_pages INTEGER DEFAULT '0' NOT NULL, 
    start_page INTEGER, 
    end_page INTEGER, 
    error_log TEXT, 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(book_id) REFERENCES books (id)
);

CREATE INDEX ix_kb_ingestion_jobs_book_id ON kb_ingestion_jobs (book_id);

CREATE INDEX ix_kb_ingestion_jobs_status ON kb_ingestion_jobs (status);

CREATE TABLE source_figures (
    id SERIAL NOT NULL, 
    book_id INTEGER NOT NULL, 
    book_page_id INTEGER, 
    pdf_page_index INTEGER NOT NULL, 
    printed_page_number INTEGER, 
    chapter_number INTEGER, 
    image_path VARCHAR(1024) NOT NULL, 
    figure_label VARCHAR(120), 
    figure_type VARCHAR(64) NOT NULL, 
    caption TEXT, 
    description TEXT, 
    bbox_json JSONB, 
    width INTEGER, 
    height INTEGER, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(book_id) REFERENCES books (id), 
    FOREIGN KEY(book_page_id) REFERENCES book_pages (id)
);

CREATE INDEX ix_source_figures_book_id ON source_figures (book_id);

CREATE INDEX ix_source_figures_book_page_id ON source_figures (book_page_id);

UPDATE alembic_version SET version_num='d8e9f0a1b2c3' WHERE alembic_version.version_num = 'c7d8e9f0a1b2';

-- Running upgrade d8e9f0a1b2c3 -> e9f0a1b2c3d4

CREATE TABLE flashcard_decks (
    id SERIAL NOT NULL, 
    user_id VARCHAR(64) NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    book_id INTEGER, 
    chapter_number INTEGER, 
    page_start INTEGER, 
    page_end INTEGER, 
    source_type VARCHAR(16) NOT NULL, 
    is_public BOOLEAN DEFAULT false NOT NULL, 
    admin_approved BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id), 
    FOREIGN KEY(book_id) REFERENCES books (id)
);

CREATE INDEX ix_flashcard_decks_user_id ON flashcard_decks (user_id);

CREATE INDEX ix_flashcard_decks_book_id ON flashcard_decks (book_id);

CREATE TABLE flashcards (
    id SERIAL NOT NULL, 
    deck_id INTEGER NOT NULL, 
    front_md TEXT NOT NULL, 
    back_md TEXT NOT NULL, 
    hint_md TEXT DEFAULT '' NOT NULL, 
    citations_json JSONB NOT NULL, 
    tags_json JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(deck_id) REFERENCES flashcard_decks (id) ON DELETE CASCADE
);

CREATE INDEX ix_flashcards_deck_id ON flashcards (deck_id);

CREATE TABLE flashcard_reviews (
    id SERIAL NOT NULL, 
    card_id INTEGER NOT NULL, 
    user_id VARCHAR(64) NOT NULL, 
    ease_factor FLOAT DEFAULT '2.5' NOT NULL, 
    interval_days INTEGER DEFAULT '0' NOT NULL, 
    repetitions INTEGER DEFAULT '0' NOT NULL, 
    next_review_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    last_rating INTEGER, 
    review_count INTEGER DEFAULT '0' NOT NULL, 
    reviewed_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_flashcard_reviews_card_user UNIQUE (card_id, user_id), 
    FOREIGN KEY(card_id) REFERENCES flashcards (id) ON DELETE CASCADE, 
    FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_flashcard_reviews_card_id ON flashcard_reviews (card_id);

CREATE INDEX ix_flashcard_reviews_user_id ON flashcard_reviews (user_id);

CREATE INDEX ix_flashcard_reviews_user_next ON flashcard_reviews (user_id, next_review_at);

UPDATE capabilities SET is_enabled = true WHERE key = 'flashcards';

UPDATE skills SET is_active = true WHERE slug = 'flashcard_generator' AND updated_by = 'seed' AND version = 1;

UPDATE alembic_version SET version_num='e9f0a1b2c3d4' WHERE alembic_version.version_num = 'd8e9f0a1b2c3';

-- Running upgrade e9f0a1b2c3d4 -> f2a3b4c5d6e7

CREATE TABLE learner_memories (
    id SERIAL NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    layer VARCHAR(4) NOT NULL, 
    kind VARCHAR(32) NOT NULL, 
    book_id INTEGER, 
    chapter_number INTEGER, 
    session_id VARCHAR(64), 
    topic_key VARCHAR(255), 
    content_fa TEXT NOT NULL, 
    evidence_count INTEGER DEFAULT '1' NOT NULL, 
    source_type VARCHAR(32), 
    created_by VARCHAR(16) DEFAULT 'system' NOT NULL, 
    edited_by_admin BOOLEAN DEFAULT false NOT NULL, 
    data_json JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE SET NULL
);

CREATE INDEX ix_learner_memories_user_id ON learner_memories (user_id);

CREATE INDEX ix_learner_memories_user_layer ON learner_memories (user_id, layer);

CREATE INDEX ix_learner_memories_book_id ON learner_memories (book_id);

CREATE INDEX ix_learner_memories_session_id ON learner_memories (session_id);

CREATE TABLE concept_links (
    id SERIAL NOT NULL, 
    source_book_id INTEGER NOT NULL, 
    source_chapter INTEGER NOT NULL, 
    target_book_id INTEGER NOT NULL, 
    target_chapter INTEGER NOT NULL, 
    relation VARCHAR(32) NOT NULL, 
    label_fa VARCHAR(255) DEFAULT '' NOT NULL, 
    created_by VARCHAR(64), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_concept_links_pair UNIQUE (source_book_id, source_chapter, target_book_id, target_chapter), 
    FOREIGN KEY(source_book_id) REFERENCES books (id) ON DELETE CASCADE, 
    FOREIGN KEY(target_book_id) REFERENCES books (id) ON DELETE CASCADE
);

CREATE INDEX ix_concept_links_source_book_id ON concept_links (source_book_id);

CREATE INDEX ix_concept_links_target_book_id ON concept_links (target_book_id);

ALTER TABLE chat_sessions ADD COLUMN deleted_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX ix_chat_sessions_deleted_at ON chat_sessions (deleted_at);

UPDATE alembic_version SET version_num='f2a3b4c5d6e7' WHERE alembic_version.version_num = 'e9f0a1b2c3d4';

-- Running upgrade f2a3b4c5d6e7 -> f6a7b8c9d0e1

CREATE TABLE education_cycles (
    id SERIAL NOT NULL, 
    code VARCHAR(40) NOT NULL, 
    title VARCHAR(120) NOT NULL, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (code)
);

CREATE TABLE education_branches (
    id SERIAL NOT NULL, 
    code VARCHAR(64) NOT NULL, 
    title VARCHAR(120) NOT NULL, 
    min_grade INTEGER DEFAULT '10' NOT NULL, 
    max_grade INTEGER DEFAULT '12' NOT NULL, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_branch_grade_range CHECK (min_grade >= 1 AND max_grade <= 12 AND min_grade <= max_grade), 
    UNIQUE (code)
);

CREATE TABLE fields_of_study (
    id SERIAL NOT NULL, 
    branch_id INTEGER NOT NULL, 
    code VARCHAR(64) NOT NULL, 
    title VARCHAR(160) NOT NULL, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(branch_id) REFERENCES education_branches (id), 
    UNIQUE (code)
);

CREATE INDEX ix_fields_of_study_branch_id ON fields_of_study (branch_id);

CREATE TABLE academic_years (
    id SERIAL NOT NULL, 
    code VARCHAR(24) NOT NULL, 
    title VARCHAR(80) NOT NULL, 
    start_date DATE, 
    end_date DATE, 
    is_active BOOLEAN DEFAULT false NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (code)
);

CREATE TABLE subjects (
    id SERIAL NOT NULL, 
    code VARCHAR(80) NOT NULL, 
    title VARCHAR(160) NOT NULL, 
    description TEXT, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (code)
);

ALTER TABLE grades ADD COLUMN cycle_id INTEGER;

ALTER TABLE grades ADD CONSTRAINT fk_grades_cycle_id FOREIGN KEY(cycle_id) REFERENCES education_cycles (id);

ALTER TABLE books ADD COLUMN academic_year_id INTEGER;

ALTER TABLE books ADD COLUMN edition_label VARCHAR(80);

ALTER TABLE books ADD COLUMN print_year INTEGER;

ALTER TABLE books ADD COLUMN publisher VARCHAR(180);

ALTER TABLE books ADD COLUMN official_source_url VARCHAR(1024);

ALTER TABLE books ADD COLUMN source_checksum VARCHAR(128);

ALTER TABLE books ADD COLUMN catalog_status VARCHAR(32) DEFAULT 'legacy_unverified' NOT NULL;

ALTER TABLE books ADD COLUMN approved_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE books ADD CONSTRAINT fk_books_academic_year_id FOREIGN KEY(academic_year_id) REFERENCES academic_years (id);

CREATE INDEX ix_books_academic_year_id ON books (academic_year_id);

ALTER TABLE chat_sessions ADD COLUMN branch_code VARCHAR(64);

ALTER TABLE exam_sessions ADD COLUMN branch_code VARCHAR(64);

CREATE TABLE book_curriculum_links (
    id SERIAL NOT NULL, 
    book_id INTEGER NOT NULL, 
    branch_id INTEGER, 
    field_of_study_id INTEGER, 
    subject_id INTEGER, 
    scope_code VARCHAR(160) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_book_curriculum_scope UNIQUE (book_id, scope_code), 
    CONSTRAINT ck_book_curriculum_field_requires_branch CHECK (field_of_study_id IS NULL OR branch_id IS NOT NULL), 
    FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE, 
    FOREIGN KEY(branch_id) REFERENCES education_branches (id), 
    FOREIGN KEY(field_of_study_id) REFERENCES fields_of_study (id), 
    FOREIGN KEY(subject_id) REFERENCES subjects (id)
);

CREATE INDEX ix_book_curriculum_links_book_id ON book_curriculum_links (book_id);

CREATE INDEX ix_book_curriculum_links_branch_id ON book_curriculum_links (branch_id);

CREATE INDEX ix_book_curriculum_links_field_of_study_id ON book_curriculum_links (field_of_study_id);

CREATE INDEX ix_book_curriculum_links_subject_id ON book_curriculum_links (subject_id);

CREATE TABLE curriculum_units (
    id SERIAL NOT NULL, 
    grade_id INTEGER NOT NULL, 
    subject_id INTEGER NOT NULL, 
    academic_year_id INTEGER, 
    scope_code VARCHAR(24) DEFAULT 'unspecified' NOT NULL, 
    parent_id INTEGER, 
    code VARCHAR(120) NOT NULL, 
    unit_type VARCHAR(24) DEFAULT 'chapter' NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    sort_order INTEGER DEFAULT '0' NOT NULL, 
    source_url VARCHAR(1024), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_curriculum_unit_code UNIQUE (grade_id, subject_id, scope_code, code), 
    FOREIGN KEY(grade_id) REFERENCES grades (id), 
    FOREIGN KEY(subject_id) REFERENCES subjects (id), 
    FOREIGN KEY(academic_year_id) REFERENCES academic_years (id), 
    FOREIGN KEY(parent_id) REFERENCES curriculum_units (id)
);

CREATE INDEX ix_curriculum_units_grade_id ON curriculum_units (grade_id);

CREATE INDEX ix_curriculum_units_subject_id ON curriculum_units (subject_id);

CREATE INDEX ix_curriculum_units_parent_id ON curriculum_units (parent_id);

CREATE INDEX ix_curriculum_units_academic_year_id ON curriculum_units (academic_year_id);

CREATE TABLE learning_objectives (
    id SERIAL NOT NULL, 
    unit_id INTEGER NOT NULL, 
    code VARCHAR(160) NOT NULL, 
    title VARCHAR(255) NOT NULL, 
    description TEXT, 
    competency_type VARCHAR(32) DEFAULT 'knowledge' NOT NULL, 
    assessment_profile VARCHAR(32) DEFAULT 'mixed' NOT NULL, 
    source_url VARCHAR(1024), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(unit_id) REFERENCES curriculum_units (id) ON DELETE CASCADE, 
    UNIQUE (code)
);

CREATE INDEX ix_learning_objectives_unit_id ON learning_objectives (unit_id);

CREATE TABLE objective_prerequisites (
    id SERIAL NOT NULL, 
    objective_id INTEGER NOT NULL, 
    prerequisite_id INTEGER NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_objective_prerequisite UNIQUE (objective_id, prerequisite_id), 
    CONSTRAINT ck_objective_not_own_prerequisite CHECK (objective_id <> prerequisite_id), 
    FOREIGN KEY(objective_id) REFERENCES learning_objectives (id) ON DELETE CASCADE, 
    FOREIGN KEY(prerequisite_id) REFERENCES learning_objectives (id) ON DELETE CASCADE
);

CREATE INDEX ix_objective_prerequisites_objective_id ON objective_prerequisites (objective_id);

CREATE INDEX ix_objective_prerequisites_prerequisite_id ON objective_prerequisites (prerequisite_id);

CREATE TABLE book_page_objectives (
    id SERIAL NOT NULL, 
    book_page_id INTEGER NOT NULL, 
    objective_id INTEGER NOT NULL, 
    relevance INTEGER DEFAULT '100' NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_book_page_objective UNIQUE (book_page_id, objective_id), 
    FOREIGN KEY(book_page_id) REFERENCES book_pages (id) ON DELETE CASCADE, 
    FOREIGN KEY(objective_id) REFERENCES learning_objectives (id) ON DELETE CASCADE
);

CREATE INDEX ix_book_page_objectives_book_page_id ON book_page_objectives (book_page_id);

CREATE INDEX ix_book_page_objectives_objective_id ON book_page_objectives (objective_id);

CREATE TABLE learning_evidence (
    id SERIAL NOT NULL, 
    user_id VARCHAR(36) NOT NULL, 
    objective_id INTEGER NOT NULL, 
    book_id INTEGER, 
    book_page_id INTEGER, 
    source_type VARCHAR(40) NOT NULL, 
    source_ref VARCHAR(128), 
    score FLOAT, 
    qualitative_level VARCHAR(32), 
    rubric_json JSONB DEFAULT '{}' NOT NULL, 
    verification_status VARCHAR(24) DEFAULT 'unverified' NOT NULL, 
    reviewed_at TIMESTAMP WITH TIME ZONE, 
    feedback TEXT, 
    observed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_learning_evidence_score_range CHECK (score IS NULL OR (score >= 0 AND score <= 100)), 
    CONSTRAINT uq_learning_evidence_source UNIQUE (user_id, objective_id, source_type, source_ref), 
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    FOREIGN KEY(objective_id) REFERENCES learning_objectives (id) ON DELETE CASCADE, 
    FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE SET NULL, 
    FOREIGN KEY(book_page_id) REFERENCES book_pages (id) ON DELETE SET NULL
);

CREATE INDEX ix_learning_evidence_user_id ON learning_evidence (user_id);

CREATE INDEX ix_learning_evidence_objective_id ON learning_evidence (objective_id);

CREATE INDEX ix_learning_evidence_book_id ON learning_evidence (book_id);

CREATE INDEX ix_learning_evidence_book_page_id ON learning_evidence (book_page_id);

INSERT INTO education_cycles (code, title, sort_order) VALUES ('primary', 'ابتدایی', 1);

INSERT INTO education_cycles (code, title, sort_order) VALUES ('lower_secondary', 'متوسطهٔ اول', 2);

INSERT INTO education_cycles (code, title, sort_order) VALUES ('upper_secondary', 'متوسطهٔ دوم', 3);

INSERT INTO education_branches (code, title, min_grade, max_grade, sort_order, is_active) VALUES ('theoretical', 'نظری', 10, 12, 1, true);

INSERT INTO education_branches (code, title, min_grade, max_grade, sort_order, is_active) VALUES ('technical_vocational', 'فنی‌وحرفه‌ای', 10, 12, 2, true);

INSERT INTO education_branches (code, title, min_grade, max_grade, sort_order, is_active) VALUES ('kar_danesh', 'کاردانش', 10, 12, 3, true);

SELECT code, id FROM education_cycles;


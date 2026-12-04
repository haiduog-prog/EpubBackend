import os
from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load .env file automatically without overriding explicitly supplied environment variables.
load_dotenv(override=False)


class Settings(BaseModel):
    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    anthropic_api_key: str = Field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    gemini_api_key: str = Field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    
    # Firebase configuration
    firebase_enabled: bool = Field(default_factory=lambda: os.getenv("FIREBASE_ENABLED", "false").lower() in {"1", "true", "yes", "on"})
    firebase_service_account_key: str = Field(default_factory=lambda: os.getenv("FIREBASE_SERVICE_ACCOUNT_KEY", "serviceAccountKey.json"))
    firebase_credentials_json: str = Field(default_factory=lambda: os.getenv("FIREBASE_CREDENTIALS_JSON", ""))
    firebase_storage_bucket: str = Field(default_factory=lambda: os.getenv("FIREBASE_STORAGE_BUCKET", ""))

    # Blob Storage Provider ('supabase' | 'r2' | 'local')
    storage_provider: str = Field(default_factory=lambda: os.getenv("STORAGE_PROVIDER", "supabase").lower())
    local_storage_root: str = Field(default_factory=lambda: os.getenv("LOCAL_STORAGE_ROOT", "storage"))
    # Thư mục chứa latest.json và các APK Android (rỗng = <local_storage_root>/releases/android).
    android_releases_dir: str = Field(default_factory=lambda: os.getenv("ANDROID_RELEASES_DIR", ""))
    # Email (phân tách bằng dấu phẩy) được phép phát hành APK qua trang quản trị; rỗng = không ai được.
    release_admin_emails: str = Field(default_factory=lambda: os.getenv("RELEASE_ADMIN_EMAILS", ""))
    # Nếu đặt, chỉ nhận APK có đúng package này.
    release_admin_user_ids: str = Field(default_factory=lambda: os.getenv("RELEASE_ADMIN_USER_IDS", ""))
    android_package_name: str = Field(default_factory=lambda: os.getenv("ANDROID_PACKAGE_NAME", ""))
    fdroid_incoming_dir: str = Field(default_factory=lambda: os.getenv("FDROID_INCOMING_DIR", ""))
    android_release_max_mb: int = Field(default_factory=lambda: int(os.getenv("ANDROID_RELEASE_MAX_MB", "300")))

    # Supabase Storage Configuration
    supabase_url: str = Field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_key: str = Field(default_factory=lambda: os.getenv("SUPABASE_KEY", os.getenv("SUPABASE_SERVICE_ROLE_KEY", os.getenv("SUPABASE_ANON_KEY", ""))))
    # Keep the browser-safe publishable key separate from the storage key,
    # which may be a service-role secret used only by the backend.
    supabase_publishable_key: str = Field(
        default_factory=lambda: os.getenv(
            "SUPABASE_PUBLISHABLE_KEY",
            os.getenv("SUPABASE_ANON_KEY", ""),
        )
    )
    supabase_jwt_issuer: str = Field(default_factory=lambda: os.getenv("SUPABASE_JWT_ISSUER", ""))
    supabase_jwt_audience: str = Field(default_factory=lambda: os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated"))
    supabase_jwt_secret: str = Field(default_factory=lambda: os.getenv("SUPABASE_JWT_SECRET", ""))
    supabase_jwks_cache_seconds: int = Field(
        default_factory=lambda: int(os.getenv("SUPABASE_JWKS_CACHE_SECONDS", "300"))
    )
    auth_required: bool = Field(
        default_factory=lambda: os.getenv(
            "AUTH_REQUIRED",
            "true" if os.getenv("APP_ENV", "development").lower() not in {"development", "dev", "local", "test"} else "false",
        ).lower() in {"1", "true", "yes", "on"}
    )
    supabase_storage_bucket: str = Field(default_factory=lambda: os.getenv("SUPABASE_STORAGE_BUCKET", "novels"))
    supabase_storage_public_url: str = Field(default_factory=lambda: os.getenv("SUPABASE_STORAGE_PUBLIC_URL", ""))
    # Google Drive API sync. Credentials stay on the backend; Android only
    # calls the authenticated sync endpoints.
    google_drive_sync_enabled: bool = Field(
        default_factory=lambda: os.getenv("GOOGLE_DRIVE_SYNC_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
    )
    google_drive_sync_folder_id: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_SYNC_FOLDER_ID", ""))
    google_drive_project_root: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_PROJECT_ROOT", ""))
    google_drive_credentials_file: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CREDENTIALS_FILE", ""))
    google_drive_credentials_json: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CREDENTIALS_JSON", ""))
    google_drive_refresh_token: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_REFRESH_TOKEN", ""))
    google_drive_client_id: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CLIENT_ID", ""))
    google_drive_client_secret: str = Field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CLIENT_SECRET", ""))

    # Cloudflare R2 Storage Configuration (S3-Compatible Free 10GB Storage)
    cloudflare_account_id: str = Field(default_factory=lambda: os.getenv("CLOUDFLARE_ACCOUNT_ID", ""))
    cloudflare_r2_access_key_id: str = Field(default_factory=lambda: os.getenv("CLOUDFLARE_R2_ACCESS_KEY_ID", ""))
    cloudflare_r2_secret_access_key: str = Field(default_factory=lambda: os.getenv("CLOUDFLARE_R2_SECRET_ACCESS_KEY", ""))
    cloudflare_r2_bucket_name: str = Field(default_factory=lambda: os.getenv("CLOUDFLARE_R2_BUCKET_NAME", ""))
    cloudflare_r2_public_url: str = Field(default_factory=lambda: os.getenv("CLOUDFLARE_R2_PUBLIC_URL", ""))

    # Model defaults. Keep these configurable because model availability and
    # quotas are project-specific; do not hard-code a pool that may not be
    # enabled for every Gemini API key.
    default_provider: str = Field(default="gemini")
    default_translation_model: str = Field(default="gemini-flash-latest")
    default_extraction_model: str = Field(default="gemini-flash-latest")
    default_qa_model: str = Field(default="gemini-flash-latest")
    gemini_review_enabled: bool = Field(
        default_factory=lambda: os.getenv("GEMINI_REVIEW_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    )
    gemini_review_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_REVIEW_MODEL", "gemini-flash-latest")
    )
    gemini_review_min_confidence: float = Field(
        default_factory=lambda: float(os.getenv("GEMINI_REVIEW_MIN_CONFIDENCE", "0.90"))
    )
    gemini_review_max_change_ratio: float = Field(
        default_factory=lambda: float(os.getenv("GEMINI_REVIEW_MAX_CHANGE_RATIO", "0.20"))
    )
    gemini_review_timeout_seconds: float = Field(
        default_factory=lambda: float(os.getenv("GEMINI_REVIEW_TIMEOUT_SECONDS", "45"))
    )
    gemini_review_max_issues: int = Field(
        default_factory=lambda: int(os.getenv("GEMINI_REVIEW_MAX_ISSUES", "20"))
    )
    default_gemini_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_DEFAULT_MODEL", "gemini-flash-latest")
    )
    gemini_model_pool: str = Field(
        default_factory=lambda: os.getenv(
            "GEMINI_MODEL_POOL",
            "gemini-flash-latest,gemini-flash-lite-latest,gemini-pro-latest",
        )
    )
    gemini_candidate_timeout_seconds: float = Field(
        default_factory=lambda: float(os.getenv("GEMINI_CANDIDATE_TIMEOUT_SECONDS", "45"))
    )
    gemini_cooldown_seconds: float = Field(
        default_factory=lambda: float(os.getenv("GEMINI_COOLDOWN_SECONDS", "60"))
    )
    default_anthropic_model: str = Field(
        default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")
    )

    # Local development seeding
    seed_demo_data: bool = Field(
        default_factory=lambda: os.getenv("SEED_DEMO_DATA", "false").lower() in {"1", "true", "yes", "on"}
    )

    max_upload_bytes: int = Field(
        default_factory=lambda: int(os.getenv("MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
    )
    max_sync_package_upload_bytes: int = Field(
        default_factory=lambda: int(os.getenv("MAX_SYNC_PACKAGE_UPLOAD_BYTES", str(512 * 1024 * 1024)))
    )
    max_sync_package_entries: int = Field(
        default_factory=lambda: int(os.getenv("MAX_SYNC_PACKAGE_ENTRIES", "50000"))
    )
    max_sync_package_uncompressed_bytes: int = Field(
        default_factory=lambda: int(
            os.getenv("MAX_SYNC_PACKAGE_UNCOMPRESSED_BYTES", str(2 * 1024 * 1024 * 1024))
        )
    )
    max_sync_package_entry_bytes: int = Field(
        default_factory=lambda: int(
            os.getenv("MAX_SYNC_PACKAGE_ENTRY_BYTES", str(1024 * 1024 * 1024))
        )
    )
    max_text_input_chars: int = Field(
        default_factory=lambda: int(os.getenv("MAX_TEXT_INPUT_CHARS", str(2 * 1024 * 1024)))
    )
    max_epub_entries: int = Field(
        default_factory=lambda: int(os.getenv("MAX_EPUB_ENTRIES", "10000"))
    )
    max_epub_uncompressed_bytes: int = Field(
        default_factory=lambda: int(os.getenv("MAX_EPUB_UNCOMPRESSED_BYTES", str(250 * 1024 * 1024)))
    )
    max_epub_entry_bytes: int = Field(
        default_factory=lambda: int(os.getenv("MAX_EPUB_ENTRY_BYTES", str(100 * 1024 * 1024)))
    )
    
    # Chunking settings
    txt_chunk_min_words: int = 1500
    txt_chunk_max_words: int = 3000
    previous_context_words: int = 150
    
    # Cache settings
    enable_prompt_caching: bool = True
    cache_ttl_seconds: int = 300  # Default 5 min TTL
    cache_max_entries: int = Field(default_factory=lambda: int(os.getenv("CACHE_MAX_ENTRIES", "1000")))

    # In-process background work limits
    max_concurrent_background_jobs: int = Field(
        default_factory=lambda: int(os.getenv("MAX_CONCURRENT_BACKGROUND_JOBS", "2"))
    )

    # Database & Structured Storage configuration
    database_url: str = Field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./data/local_db.sqlite3"))
    structured_storage_backend: str = Field(default_factory=lambda: os.getenv("STRUCTURED_STORAGE_BACKEND", "legacy").lower())
    structured_storage_read_source: str = Field(default_factory=lambda: os.getenv("STRUCTURED_STORAGE_READ_SOURCE", "legacy").lower())
    db_pool_size: int = Field(default_factory=lambda: int(os.getenv("DB_POOL_SIZE", "5")))
    db_max_overflow: int = Field(default_factory=lambda: int(os.getenv("DB_MAX_OVERFLOW", "5")))
    db_pool_timeout_seconds: int = Field(default_factory=lambda: int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "10")))
    book_bible_write_token: str = Field(default_factory=lambda: os.getenv("BOOK_BIBLE_WRITE_TOKEN", ""))

    # EPUB Fast Patch & Retention Configuration
    epub_fast_patch_enabled: bool = Field(
        default_factory=lambda: os.getenv("EPUB_FAST_PATCH_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    )
    epub_build_debounce_seconds: float = Field(
        default_factory=lambda: float(os.getenv("EPUB_BUILD_DEBOUNCE_SECONDS", "3.0"))
    )
    epub_storage_retention_copies: int = Field(
        default_factory=lambda: int(os.getenv("EPUB_STORAGE_RETENTION_COPIES", "2"))
    )

    # Translation Quality Gate Configuration
    semantic_review_mode: str = Field(
        default_factory=lambda: os.getenv("SEMANTIC_REVIEW_MODE", "on_warning").lower()
    )


settings = Settings()


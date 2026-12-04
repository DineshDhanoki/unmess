"""Environment-backed configuration for all pipeline services and thresholds."""

from pathlib import Path

from pydantic import Field, HttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="UNMESS_", env_file=".env", extra="ignore")

    env: str = "development"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    document_max_bytes: int = Field(default=100 * 1024 * 1024, gt=0)
    document_max_pages: int = Field(default=500, gt=0, le=10000)
    document_max_page_pixels: int = Field(default=40_000_000, gt=0)
    document_max_total_pixels: int = Field(default=500_000_000, gt=0)
    document_inspection_timeout_s: float = Field(default=10.0, gt=0, le=300)
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: HttpUrl = HttpUrl("http://localhost:6333")
    qdrant_collection: str = "unmess_chunks"
    qdrant_dense_vector_name: str = "dense"
    qdrant_sparse_vector_name: str = "sparse"
    qdrant_timeout_s: int = Field(default=10, gt=0, le=300)
    retrieval_candidate_limit: int = Field(default=50, gt=0, le=1000)
    retrieval_default_limit: int = Field(default=10, gt=0, le=100)
    retrieval_rrf_k: int = Field(default=60, gt=0, le=1000)
    ollama_url: HttpUrl = HttpUrl("http://localhost:11434")
    text_model: str = "qwen3"
    vision_model: str = "qwen2.5vl"
    docling_artifacts_path: Path = Path.home() / ".cache/docling/models"
    embed_enabled: bool = False
    embed_model: str = "BAAI/bge-m3"
    embed_model_revision: str = "5617a9f61b028005a4858fdac845db406aefb181"
    embed_model_path: Path = Path(".cache/unmess/embeddings/bge-m3")
    embed_dense_dimension: int = Field(default=1024, gt=0)
    embed_sparse_dimension: int = Field(default=250002, gt=0)
    embed_batch_size: int = Field(default=8, gt=0, le=256)
    embed_max_length: int = Field(default=8192, gt=0, le=8192)
    embed_device: str = "cpu"
    embed_use_fp16: bool = False
    rerank_enabled: bool = False
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_model_revision: str = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    rerank_model_path: Path = Path(".cache/unmess/rerankers/bge-reranker-v2-m3")
    rerank_candidate_limit: int = Field(default=20, gt=0, le=100)
    rerank_batch_size: int = Field(default=8, gt=0, le=128)
    rerank_max_length: int = Field(default=512, gt=0, le=8192)
    rerank_device: str = "cpu"
    parser_text_density_threshold: float = Field(default=0.12, ge=0, le=1)
    parser_image_coverage_threshold: float = Field(default=0.70, ge=0, le=1)
    parser_table_likelihood_threshold: float = Field(default=0.55, ge=0, le=1)
    parser_scan_likelihood_threshold: float = Field(default=0.60, ge=0, le=1)
    parser_complex_layout_threshold: float = Field(default=0.90, ge=0, le=1)
    parser_uncovered_ink_threshold: float = Field(default=0.05, ge=0, le=1)
    parser_garbled_ratio_threshold: float = Field(default=0.10, ge=0, le=1)
    parser_max_skew_degrees: float = Field(default=3.0, ge=0, le=90)
    quality_review_threshold: float = Field(default=0.70, ge=0, le=1)
    quality_visual_noise_threshold: float = Field(default=0.85, ge=0, le=1)
    vision_timeout_s: float = Field(default=120.0, gt=0, le=300)
    vision_retries: int = Field(default=1, ge=0, le=5)
    vision_raster_dpi: int = Field(default=110, ge=50, le=300)
    vision_temperature: float = Field(default=0.1, ge=0, le=2)
    vision_repeat_penalty: float = Field(default=1.1, gt=0, le=2)
    vision_repeat_last_n: int = Field(default=64, ge=0, le=4096)
    vision_num_predict: int = Field(default=2048, gt=0, le=32768)
    vision_cache_dir: Path = Path(".cache/unmess/vlm")
    vision_cache_reads: bool = True
    chunk_target_tokens: int = Field(default=600, gt=0)
    chunk_overlap_tokens: int = Field(default=80, ge=0)

    @model_validator(mode="after")
    def valid_chunk_window(self) -> "Settings":
        if self.chunk_overlap_tokens >= self.chunk_target_tokens:
            raise ValueError("chunk overlap must be smaller than target")
        return self

    @field_validator("redis_url")
    @classmethod
    def valid_redis_url(cls, value: str) -> str:
        if not value.startswith(("redis://", "rediss://")):
            raise ValueError("redis_url must use redis:// or rediss://")
        return value

    @field_validator(
        "text_model",
        "vision_model",
        "embed_model",
        "embed_model_revision",
        "embed_device",
        "rerank_model",
        "rerank_model_revision",
        "rerank_device",
        "qdrant_collection",
        "qdrant_dense_vector_name",
        "qdrant_sparse_vector_name",
    )
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must not be empty")
        return value

    @field_validator("log_level")
    @classmethod
    def valid_log_level(cls, value: str) -> str:
        if value not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("unsupported log level")
        return value

    @field_validator("ollama_url")
    @classmethod
    def local_ollama_only(cls, value: HttpUrl) -> HttpUrl:
        if value.host not in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama"}:
            raise ValueError("Ollama must be on the local host or Compose network")
        return value

    @field_validator("qdrant_url")
    @classmethod
    def local_qdrant_only(cls, value: HttpUrl) -> HttpUrl:
        if value.host not in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "qdrant"}:
            raise ValueError("Qdrant must be on the local host or Compose network")
        return value

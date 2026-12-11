from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import computed_field
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent  # → /app/

class EnvSettings(BaseSettings):
    
    db_eng: str
    db_name: str
    db_user: str
    db_password: str
    db_host: str
    db_port: str     
    ragdb_name: str
    ragdb_user: str
    ragdb_password: str
    ragdb_host: str
    ragdb_port: str
    secret_key: str
    openai_api_key: str
    anthropic_api_key: str
    youtube_api_key: str
    redis_url: str
       
    embedding_api_url: str = "http://embeddings:80"
    
    model_config = SettingsConfigDict(
        # env_file=PROJECT_DIR / ".env",  
        env_file_encoding="utf-8",
        extra="ignore"  
        )
    
    # retriever_k:int = 4
    
    @computed_field
    @property
    def ragdb_url(self) -> str:
        return(
            f"postgresql+psycopg://{self.ragdb_user}:{self.ragdb_password}@{self.ragdb_host}:{self.ragdb_port}/{self.ragdb_name}"
        )

env = EnvSettings()
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./neuroroute.db"
    api_token: str = ""
    cors_origin: str = "http://localhost:3000"
    model_api_key: str = ""
    model_base_url: str = "https://api.openai.com/v1"
    small_model: str = ""
    medium_model: str = ""
    strong_model: str = ""
    verifier_model: str = ""
    vision_model: str = ""
    allow_external_models: bool = False
    routing_latency_feedback: bool = True

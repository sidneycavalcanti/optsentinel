from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SQLite só para dev/teste sem Docker; em produção o compose injeta Postgres+TimescaleDB.
    database_url: str = "sqlite:///./optsentinel.db"
    migrate_database_url: str | None = None  # dono do schema (migrations); vazio = DATABASE_URL
    app_db_password: str | None = None  # a migration 0007 cria o papel os_app com esta senha
    encryption_key: str
    # KEKs versionadas: "1:<base64 de 32 bytes>,2:<...>". A maior versão cifra; todas decifram.
    # Vazio = v1 derivada da ENCRYPTION_KEY (HKDF), para o lab subir sem variável nova.
    master_keys: str | None = None
    hibp_enabled: bool = True  # checa senha nova no Have I Been Pwned (k-anonymity)
    google_client_id: str | None = None
    google_client_secret: str | None = None
    public_url: str = "http://localhost:3000"  # base dos links de e-mail e do redirect do Google
    smtp_host: str | None = None  # Brevo: smtp-relay.brevo.com
    smtp_port: int = 587
    smtp_usuario: str | None = None
    smtp_senha: str | None = None
    smtp_remetente: str = "OptSentinel <nao-responda@optsentinel.local>"
    metrics_poll_interval_minutes: int = 5
    scheduler_enabled: bool = True
    ia_analise_cron: str = "0 9 * * *"  # UTC
    auth_enabled: bool = True  # login obrigatório nas rotas /api (desligar só em teste)
    trial_dias: int = 30
    tenant_sem_auth: int = 1  # empresa usada quando AUTH_ENABLED=false (só testes)
    tenant_webhook: int = 1  # empresa do webhook de incidentes com WEBHOOK_TOKEN global (Lab) até o coletor (plano 2)

    # Webhook de incidentes: sem token configurado, o endpoint recusa tudo.
    webhook_token: str | None = None

    # Pull opcional do Zabbix (API token do Zabbix 5.4+). Vazio = desligado.
    zabbix_url: str | None = None
    zabbix_token: str | None = None
    zabbix_verificar_ssl: bool = True


settings = Settings()

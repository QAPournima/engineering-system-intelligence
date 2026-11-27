import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    api_token: str
    gitlab_api_base: str
    gitlab_token: str
    github_token: str
    datadog_site: str
    datadog_api_key: str
    datadog_app_key: str

    @classmethod
    def load(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("DATABASE_URL", "sqlite:///./esi.sqlite"),
            api_token=os.environ.get("ESI_API_TOKEN", ""),
            gitlab_api_base=os.environ.get("GITLAB_API_BASE", ""),
            gitlab_token=os.environ.get("GITLAB_TOKEN", ""),
            github_token=os.environ.get("GITHUB_TOKEN", ""),
            datadog_site=os.environ.get("DATADOG_SITE", ""),
            datadog_api_key=os.environ.get("DATADOG_API_KEY", ""),
            datadog_app_key=os.environ.get("DATADOG_APP_KEY", ""),
        )

    def integration_status(self) -> dict:
        return {
            "gitlab": bool(self.gitlab_api_base and self.gitlab_token),
            "github": bool(self.github_token),
            "datadog": bool(self.datadog_api_key and self.datadog_app_key),
            "api_token_required": bool(self.api_token),
        }


settings = Settings.load()

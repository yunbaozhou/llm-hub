from llm_hub.config import get_settings
from llm_hub.connectors.base import Connector
from llm_hub.connectors.document import OfficialDocumentConnector
from llm_hub.connectors.openai_compatible import OpenAICompatibleConnector
from llm_hub.models import Source


class ConnectorNotConfigured(ValueError):
    pass


def connector_for(source: Source) -> Connector:
    if source.adapter == "official_document":
        return OfficialDocumentConnector(
            url=source.url,
            official_domains=source.official_domains,
        )
    if source.adapter != "openai_compatible":
        raise ConnectorNotConfigured(f"No automated adapter is registered for {source.adapter}.")
    api_key = get_settings().provider_api_keys.get(source.provider.slug)
    if not api_key:
        raise ConnectorNotConfigured(f"No API key configured for {source.provider.slug}.")
    return OpenAICompatibleConnector(
        provider_slug=source.provider.slug,
        url=source.url,
        official_domains=source.official_domains,
        api_key=api_key,
        name_resolver=lambda model_id: model_id.replace("-", " ").replace("_", " ").title(),
    )


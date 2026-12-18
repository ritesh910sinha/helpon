class HelponError(Exception):
    """Base error for the application."""


class IngestionError(HelponError):
    pass


class RetrievalError(HelponError):
    pass


class LLMError(HelponError):
    pass


class MagentoError(IngestionError):
    """Magento API failed or returned an error."""

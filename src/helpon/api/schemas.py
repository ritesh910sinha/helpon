from pydantic import BaseModel, Field

from helpon.retrieval.query_understanding import PageContext


class PageContextIn(BaseModel):
    type: str = Field("other", max_length=30)        # "product", "category", "search", "other"
    sku: str | None = Field(None, max_length=64)
    name: str | None = Field(None, max_length=255)

    def to_context(self) -> PageContext:
        return PageContext(type=self.type, sku=self.sku, name=self.name)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    context: PageContextIn | None = None


class Source(BaseModel):
    index: int
    source: str
    score: float
    snippet: str
    type: str | None = None
    title: str | None = None
    url: str | None = None
    image_url: str | None = None
    price: float | None = None
    in_stock: bool | None = None
    live: bool = False          # True when price/stock came from the store just now


class ChatResponse(BaseModel):
    session_id: str
    answer: str
    sources: list[Source]
    timings: dict[str, int] = {}


class WidgetConfig(BaseModel):
    name: str
    language: str
    theme_color: str
    greeting: str
    currency: str = ""
    theme: dict = {}
    starter_prompts: dict[str, list[str]]

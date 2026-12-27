"""content-draft-pipeline — конвейер генерации черновиков постов с шаблонами и ручным ревью."""

from content_draft_pipeline.models import Draft, GeneratedContent, ImageCandidate, PostTemplate, ReviewStatus, Topic
from content_draft_pipeline.pipeline import DraftPipeline
from content_draft_pipeline.storage import DraftStore
from content_draft_pipeline.templates import TemplateRegistry

__version__ = "1.0.0"

__all__ = [
    "Draft",
    "DraftPipeline",
    "DraftStore",
    "GeneratedContent",
    "ImageCandidate",
    "PostTemplate",
    "ReviewStatus",
    "TemplateRegistry",
    "Topic",
    "__version__",
]

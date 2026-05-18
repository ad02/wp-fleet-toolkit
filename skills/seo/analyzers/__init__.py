from skills.seo.analyzers.base import BaseAnalyzer
from skills.seo.analyzers.response import ResponseAnalyzer
from skills.seo.analyzers.urls import URLAnalyzer
from skills.seo.analyzers.meta import MetaAnalyzer
from skills.seo.analyzers.canonicals import CanonicalAnalyzer
from skills.seo.analyzers.links import LinkAnalyzer
from skills.seo.analyzers.images import ImageAnalyzer
from skills.seo.analyzers.migration import MigrationAnalyzer

ALL_ANALYZERS: list[type[BaseAnalyzer]] = [
    ResponseAnalyzer,
    URLAnalyzer,
    MetaAnalyzer,
    CanonicalAnalyzer,
    LinkAnalyzer,
    ImageAnalyzer,
    MigrationAnalyzer,
]

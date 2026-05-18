from skills.seo.fixers.base import BaseFixer
from skills.seo.fixers.html_fixer import HtmlFixer

ALL_FIXERS: list[type[BaseFixer]] = [
    HtmlFixer,
]

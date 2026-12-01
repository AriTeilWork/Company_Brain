import posixpath
from collections.abc import Callable
from urllib.parse import unquote, urlsplit

from mistune import create_markdown
from mistune.renderers.markdown import MarkdownRenderer


class _GuideMarkdownRenderer(MarkdownRenderer):
    def __init__(
        self,
        source_path: str,
        guide_ids_by_path: dict[str, str],
        guide_url: Callable[[str], str],
    ) -> None:
        super().__init__()
        self.source_path = source_path
        self.guide_ids_by_path = guide_ids_by_path
        self.guide_url = guide_url

    def _resolve(self, url: str) -> str | None:
        try:
            parts = urlsplit(url)
        except ValueError:
            return None
        if parts.scheme == "file" or len(parts.scheme) == 1:
            return None
        if parts.scheme or url.startswith(("//", "#")):
            return url

        path = unquote(parts.path)
        if not path or path.startswith("/") or "\\" in path:
            return None
        target = posixpath.normpath(posixpath.join(posixpath.dirname(self.source_path), path))
        guide_id = self.guide_ids_by_path.get(target)
        if guide_id is None:
            return None
        fragment = f"#{parts.fragment}" if parts.fragment else ""
        return self.guide_url(guide_id) + fragment

    def link(self, token, state) -> str:
        url = self._resolve(token["attrs"]["url"])
        if url is None:
            return self.render_children(token, state)
        inline_token = {**token, "label": None, "attrs": {**token["attrs"], "url": url}}
        prefix = "!" if token["type"] == "image" else ""
        return prefix + super().link(inline_token, state)

    def image(self, token, state) -> str:
        return self.link(token, state)

    def render_referrences(self, state):
        return ()


def render_guide_markdown(
    body: str,
    *,
    source_path: str,
    guide_ids_by_path: dict[str, str],
    guide_url: Callable[[str], str],
) -> str:
    renderer = _GuideMarkdownRenderer(source_path, guide_ids_by_path, guide_url)
    markdown = create_markdown(renderer=renderer, plugins=["table", "strikethrough", "task_lists"])
    return markdown(body)

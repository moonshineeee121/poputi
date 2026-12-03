"""Разбор HTML для проверок видимого текста и элементов страницы."""
from dataclasses import dataclass, field
from html.parser import HTMLParser


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


@dataclass
class Element:
    tag: str
    attributes: dict[str, str | None] = field(default_factory=dict)
    children: list = field(default_factory=list)

    def find(self, tag=None, *, attribute=None, css_class=None, visible=True):
        matches = []
        for child in self.children:
            if not isinstance(child, Element) or (visible and child.is_hidden):
                continue
            attrs = child.attributes
            if (
                (tag is None or child.tag == tag)
                and (attribute is None or attribute in attrs)
                and (css_class is None or css_class in (attrs.get("class") or "").split())
            ):
                matches.append(child)
            matches.extend(child.find(tag, attribute=attribute, css_class=css_class, visible=visible))
        return matches

    @property
    def is_hidden(self):
        return (
            self.tag in {"script", "style", "template"}
            or "hidden" in self.attributes
            or self.attributes.get("aria-hidden") == "true"
            or self.attributes.get("type") == "hidden"
        )

    @property
    def text(self):
        return " ".join(self.raw_text().split())

    def raw_text(self):
        if self.is_hidden:
            return ""
        return "".join(child.raw_text() if isinstance(child, Element) else child for child in self.children)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = Element("document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        self.add_element(tag, attrs, close=tag in VOID_TAGS)

    def handle_startendtag(self, tag, attrs):
        self.add_element(tag, attrs, close=True)

    def add_element(self, tag, attrs, *, close):
        element = Element(tag, dict(attrs))
        self.stack[-1].children.append(element)
        if not close:
            self.stack.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_html(response):
    parser = PageParser()
    parser.feed(response.content.decode(response.charset))
    parser.close()
    return parser.root

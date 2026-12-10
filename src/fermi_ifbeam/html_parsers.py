"""Parsers for the SSO-protected web application pages (docs/API.md §7).

These pages are HTML meant for people, so the parsers are deliberately
tolerant: they look for the structural markers (edit_bundle links, the
del_var: checkboxes, <select name=e>) rather than exact layout.
"""
from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

from .models import BundleDefinition, BundleHistoryEntry, BundleInfo


class _Node:
    __slots__ = ("tag", "attrs", "text", "children", "links", "inputs")

    def __init__(self, tag: str, attrs: Dict[str, str]):
        self.tag = tag
        self.attrs = attrs
        self.text: List[str] = []
        self.children: List["_Node"] = []
        self.links: List[str] = []
        self.inputs: List[Dict[str, str]] = []

    def plain(self) -> str:
        return re.sub(r"\s+", " ", unescape("".join(self.text))).strip()


class _TableParser(HTMLParser):
    """Collect every <tr> as a list of cells; each cell keeps its text,
    hrefs and input/option attributes. Nested tables yield separate rows."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: List[List[_Node]] = []
        self._row_stack: List[List[_Node]] = []
        self._cell_stack: List[_Node] = []
        self.selects: Dict[str, List[Tuple[str, str]]] = {}
        self._select: Optional[str] = None
        self._option: Optional[List[str]] = None
        self.inputs: List[Dict[str, str]] = []
        self.textareas: Dict[str, str] = {}
        self._textarea: Optional[str] = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "tr":
            self._row_stack.append([])
        elif tag in ("td", "th") and self._row_stack:
            node = _Node(tag, a)
            self._row_stack[-1].append(node)
            self._cell_stack.append(node)
        elif tag == "a" and self._cell_stack:
            if a.get("href"):
                self._cell_stack[-1].links.append(a["href"])
        elif tag == "input":
            self.inputs.append(a)
            if self._cell_stack:
                self._cell_stack[-1].inputs.append(a)
        elif tag == "select":
            self._select = a.get("name", "")
            self.selects.setdefault(self._select, [])
        elif tag == "option" and self._select is not None:
            self._option = [a.get("value"), ""] if "value" in a else [None, ""]
            if "selected" in a and self._cell_stack:
                self._cell_stack[-1].inputs.append({"selected": self._select, "value": a.get("value", "")})
        elif tag == "textarea":
            self._textarea = a.get("name", "")
            self.textareas.setdefault(self._textarea, "")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell_stack:
            self._cell_stack.pop()
        elif tag == "tr" and self._row_stack:
            row = self._row_stack.pop()
            self.rows.append(row)
        elif tag == "option" and self._option is not None and self._select is not None:
            val, label = self._option
            label = label.strip()
            self.selects[self._select].append((label if val is None else val, label))
            self._option = None
        elif tag == "select":
            self._select = None
        elif tag == "textarea":
            self._textarea = None

    def handle_data(self, data):
        if self._option is not None:
            self._option[1] += data
        if self._textarea is not None:
            self.textareas[self._textarea] += data
        for node in self._cell_stack:
            node.text.append(data)


def _parse(html: str) -> _TableParser:
    p = _TableParser()
    p.feed(html)
    p.close()
    return p


def _yesno(s: str) -> Optional[bool]:
    s = s.strip().lower()
    if s in ("yes", "true", "1"):
        return True
    if s in ("no", "false", "0"):
        return False
    return None


def is_login_page(html: str) -> bool:
    """True when an SSO login or the app's own login form was returned."""
    return bool(re.search(r"pf\.username|pingprod\.fnal\.gov|/idp/SSO|name=\"j_username\"", html))


def parse_bundle_table(html: str) -> List[BundleInfo]:
    """Bundles page (``/ifbeam/app/GUI/``).

    Cells: name, event, device count, 'user MM/DD/YYYY', group, collectable,
    then for collectable bundles storage, UDP and a space-separated host list.
    """
    out: List[BundleInfo] = []
    for row in _parse(html).rows:
        if len(row) < 5:
            continue
        links = row[0].links
        m = next((re.search(r"edit_bundle\?b=([^&\"']+)", l) for l in links if "edit_bundle" in l), None)
        if not m:
            continue
        cells = [c.plain() for c in row]
        name = unescape(m.group(1))
        mod = cells[3].split()
        try:
            count = int(cells[2])
        except ValueError:
            count = -1
        info = BundleInfo(
            name=name, event=cells[1], device_count=count,
            modified_by=mod[0] if mod else "", modified_date=mod[1] if len(mod) > 1 else "",
            group=cells[4] if len(cells) > 4 else "",
            collectable=_yesno(cells[5]) if len(cells) > 5 else None,
            storage=cells[6] if len(cells) > 6 else "",
            udp=_yesno(cells[7]) if len(cells) > 7 else None,
            hosts=cells[8].split() if len(cells) > 8 else [],
        )
        out.append(info)
    return out


def parse_bundle_definition(html: str, name: str = "") -> BundleDefinition:
    """Bundle editor page (``GUI/edit_bundle?b=NAME``), read only."""
    p = _parse(html)
    devices: List[str] = []
    event = ""
    hosts: List[str] = []
    for a in p.inputs:
        n = a.get("name", "")
        if n.startswith("del_var:"):
            devices.append(n[len("del_var:"):])
        elif n.startswith("del_host:"):
            hosts.append(n[len("del_host:"):])
        elif n == "event" and not event:
            event = a.get("value", "")
        elif n == "name" and not name:
            name = a.get("value", "")

    def selected(sel: str) -> str:
        m = re.search(r"(?s)<select[^>]*name=\"?%s\"?[^>]*>(.*?)</select>" % re.escape(sel), html)
        if not m:
            return ""
        s = re.search(r"<option[^>]*selected[^>]*>([^<]*)", m.group(1))
        if not s:
            s = re.search(r"<option[^>]*value=\"?([^\" >]*)\"?[^>]*selected", m.group(1))
        return s.group(1).strip() if s else ""

    if not hosts:
        hosts = [h for h in re.findall(r"del_host[^\"]*\"[^>]*>\s*&nbsp;\s*([\w.-]+)", html)]
    return BundleDefinition(name=name, event=event, devices=devices,
                            collectable=_yesno(selected("writable")),
                            storage=selected("storage").lower(),
                            udp=_yesno(selected("udp")), hosts=hosts)


_HISTORY_COLS = ["updated", "updated_by", "event", "deleted", "device_count", "collectable",
                 "storage", "udp", "hosts", "group", "comment"]


def parse_bundle_history(html: str) -> List[BundleHistoryEntry]:
    out: List[BundleHistoryEntry] = []
    header_seen = False
    for row in _parse(html).rows:
        cells = [c.plain() for c in row]
        if cells and cells[0] == "Updated":
            header_seen = True
            continue
        if not header_seen or len(cells) < 6 or not re.match(r"\d{4}-\d\d-\d\d", cells[0]):
            continue
        # The server emits one more cell than there are headers (the device
        # count appears twice); keep the layout robust by aligning from the
        # left for the first five columns and from the right for the rest.
        if len(cells) > len(_HISTORY_COLS):
            cells = cells[:5] + cells[-(len(_HISTORY_COLS) - 5):]
        cells += [""] * (len(_HISTORY_COLS) - len(cells))
        out.append(BundleHistoryEntry(**dict(zip(_HISTORY_COLS, cells))))
    return out


def parse_event_list(html: str) -> List[str]:
    """Event names from the Data Browser's ``<select name=e>``."""
    p = _parse(html)
    seen, out = set(), []
    for val, _label in p.selects.get("e", []):
        if val and val != "None" and val not in seen:
            seen.add(val)
            out.append(val)
    return out


def logged_in_user(html: str) -> Optional[str]:
    m = re.search(r"Logged in as\s+([\w.@-]+)", html)
    return m.group(1) if m else None

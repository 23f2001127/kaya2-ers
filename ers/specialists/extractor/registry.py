"""What the extractor may link to: items, POs and vendors of the live project (no hidden truth)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ers.common.io import read_json
from ers.schema import Item, Vendor


def vendor_domain(v: Vendor) -> str:
    """Contact domain from the vendor master ("Vendor-D (synthetic)" → "vendor-d")."""
    base = re.sub(r"\(synthetic\)", "", v.display_name).strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


@dataclass
class Registry:
    items: list[Item]
    vendors: list[Vendor]
    by_tag: dict[str, Item] = field(init=False)
    by_po_line: dict[tuple[str, str], Item] = field(init=False)
    by_domain: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self.by_tag = {it.item_id: it for it in self.items}
        self.by_po_line = {(it.po_id, str(it.po_line)): it for it in self.items if it.po_id and it.po_line}
        self.by_domain = {vendor_domain(v): v.vendor_id for v in self.vendors}

    @classmethod
    def from_world(cls, world: str | Path) -> Registry:
        w = Path(world)
        return cls([Item.model_validate(i) for i in read_json(w / "items.json")],
                   [Vendor.model_validate(v) for v in read_json(w / "vendors.json")])

    def vendor_of_sender(self, sender: str | None) -> str | None:
        if not sender:
            return None
        m = re.search(r"@([a-z0-9-]+)\.", sender.lower())
        return self.by_domain.get(m.group(1)) if m else None

    def open_items(self) -> list[Item]:
        return [it for it in self.items if not any(r.stage.value == "ON_SITE" and r.status == "COMPLETE"
                                                     for r in it.stages)]

    def summary(self) -> str:
        """Compact registry text for the prompt (tags, POs, descriptions, halls, vendor names)."""
        names = {v.vendor_id: v.display_name for v in self.vendors}
        lines = ["tag | PO line | vendor | hall | description"]
        for it in self.items:
            po = f"{it.po_id} line {it.po_line}" if it.po_id else "-"
            lines.append(f"{it.item_id} | {po} | {names.get(it.vendor_id or '', 'not awarded')} | "
                         f"{it.attributes.get('hall', '-')} | {it.description}")
        return "\n".join(lines)

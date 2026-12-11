"""Cursor pagination for list methods."""

from __future__ import annotations

from typing import Any, Callable, Dict, Generic, Iterator, List, Optional, TypeVar

T = TypeVar("T")

__all__ = ["ListPage"]


class ListPage(Generic[T]):
    """One page of a list, newest first.

    - ``data``: the items on this page (``[]`` when none).
    - ``has_more``: whether another page follows.
    - ``next_cursor``: pass it as ``cursor=`` to get the next page (``None`` on the last page).
    - ``auto_paging_iter()``: yields every item on this page and all following pages, fetching them
      as needed.

    Iterating a ``ListPage`` directly (``for p in page``) yields this page's items only.
    """

    def __init__(
        self,
        data: List[T],
        has_more: bool,
        next_cursor: Optional[str],
        request_id: Optional[str],
        fetch_next: Optional[Callable[[str], "ListPage[T]"]] = None,
    ) -> None:
        self.data: List[T] = data
        self.has_more: bool = has_more
        self.next_cursor: Optional[str] = next_cursor
        self.request_id: Optional[str] = request_id
        self._fetch_next = fetch_next

    def next_page(self) -> Optional["ListPage[T]"]:
        """The next page, or ``None`` when this is the last one."""
        if not self.has_more or not self.next_cursor or self._fetch_next is None:
            return None
        return self._fetch_next(self.next_cursor)

    def auto_paging_iter(self) -> Iterator[T]:
        page: Optional[ListPage[T]] = self
        while page is not None:
            yield from page.data
            page = page.next_page()

    def __iter__(self) -> Iterator[T]:
        return iter(self.data)

    def __len__(self) -> int:
        return len(self.data)

    def __repr__(self) -> str:
        return f"ListPage(len={len(self.data)}, has_more={self.has_more!r}, next_cursor={self.next_cursor!r})"


def page_from_envelope(
    envelope: Dict[str, Any], fetch_next: Optional[Callable[[str], "ListPage[Any]"]]
) -> "ListPage[Any]":
    data = envelope.get("data")
    meta = envelope.get("meta") if isinstance(envelope.get("meta"), dict) else {}
    pagination = meta.get("pagination") if isinstance(meta.get("pagination"), dict) else {}
    next_cursor = pagination.get("next_cursor")
    return ListPage(
        data=list(data) if isinstance(data, list) else [],
        has_more=bool(pagination.get("has_more", False)),
        next_cursor=next_cursor if isinstance(next_cursor, str) and next_cursor else None,
        request_id=meta.get("request_id") if isinstance(meta.get("request_id"), str) else None,
        fetch_next=fetch_next,
    )

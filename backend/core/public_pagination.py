"""Bounded pagination for public discovery result sets."""

from rest_framework import status
from rest_framework.response import Response


DEFAULT_PAGE_SIZE = 12
MAX_PAGE_SIZE = 50


def page_window(request, *, default_page_size=DEFAULT_PAGE_SIZE):
    raw_page = request.query_params.get("page", "1")
    raw_size = request.query_params.get("page_size", str(default_page_size))
    if not raw_page.isdecimal() or not raw_size.isdecimal():
        return None, Response({"error": "Page and page_size must be positive integers."}, status=status.HTTP_400_BAD_REQUEST)
    page, size = int(raw_page), int(raw_size)
    if page < 1 or size < 1 or size > MAX_PAGE_SIZE:
        return None, Response({"error": f"Page must be positive and page_size must be between 1 and {MAX_PAGE_SIZE}."}, status=status.HTTP_400_BAD_REQUEST)
    return (page, size), None


def paginate_rows(rows, page, page_size):
    total = len(rows)
    start = (page - 1) * page_size
    return rows[start:start + page_size], {
        "count": total,
        "page": page,
        "page_size": page_size,
        "has_next": start + page_size < total,
        "has_previous": page > 1 and start < total,
    }

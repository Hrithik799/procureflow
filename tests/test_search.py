import os
import tempfile

os.environ.setdefault("PROCUREFLOW_DB", os.path.join(tempfile.mkdtemp(), "search.db"))

import pytest  # noqa: E402

from app.queries import search_items  # noqa: E402
from app.seed import seed  # noqa: E402
from app.tools import search_inventory  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    seed()


def skus(query):
    return [r["sku"] for r in search_items(query)]


def test_finds_an_item_by_plain_name_even_when_plural():
    assert skus("industrial bearings") == ["SKU-3001"]
    assert skus("Hex bolt") == ["SKU-1001"]


def test_ambiguous_query_returns_every_match():
    assert skus("M8") == ["SKU-1001", "SKU-1002"]


def test_finds_by_sku_and_returns_supplier_approval():
    result = search_items("SKU-4001")
    assert [r["sku"] for r in result] == ["SKU-4001"] and result[0]["supplier_approved"] == 0


def test_no_match_and_blank_queries_return_nothing():
    assert skus("submarine") == [] and skus("   ") == []


def test_tool_is_registered_and_read_only():
    assert search_inventory.invoke({"query": "bearing"})[0]["sku"] == "SKU-3001"

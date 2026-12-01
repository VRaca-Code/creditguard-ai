"""API validation must preserve original source document content."""
import hashlib

import pytest
from pydantic import ValidationError

from creditguard.api.schemas import AssessmentIn, CaseStartIn, DocumentIn
from creditguard.demo_data import ATLAS_DOCS, ATLAS_TASK, POLICY
from creditguard.documents import Document


@pytest.mark.parametrize("schema", [AssessmentIn, CaseStartIn])
def test_atlas_policy_hash_preserved(schema):
    docs = [{"id": d["id"], "text": d["text"]} for d in ATLAS_DOCS]
    request = schema(task=ATLAS_TASK, documents=docs)
    uploaded = next(
        d.text for d in request.documents
        if d.id == "creditguard-policy"
    )
    assert uploaded == POLICY
    expected = hashlib.sha256(POLICY.encode("utf-8")).hexdigest()
    assert Document.parse("creditguard-policy", uploaded).sha256 == expected


@pytest.mark.parametrize("content", [
    "  Financial statement  ",
    "\nFinancial statement\n",
    "Line one\r\nLine two\r\n",
    "\tRevenue: 26000\n",
])
def test_document_text_preserved_exactly(content):
    doc = DocumentIn(id="  atlas-doc  ", text=content)
    assert doc.id == "atlas-doc"
    assert doc.text == content


@pytest.mark.parametrize("content", ["", " ", "\n\t"])
def test_blank_documents_rejected(content):
    with pytest.raises(ValidationError):
        DocumentIn(id="atlas-doc", text=content)


def test_document_length_limit_preserved():
    with pytest.raises(ValidationError):
        DocumentIn(id="atlas-doc", text="x" * 2_000_001)


@pytest.mark.parametrize("identifier", ["", " ", "invalid id"])
def test_invalid_document_ids_rejected(identifier):
    with pytest.raises(ValidationError):
        DocumentIn(id=identifier, text="Financial statement")


def test_unknown_document_fields_rejected():
    with pytest.raises(ValidationError):
        DocumentIn(id="atlas-doc", text="Financial statement", unexpected=True)

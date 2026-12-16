"""Keep legacy fixture tokens confined to tests of the original transport contract."""
import os
import pytest
from fastapi import Header, HTTPException, Request


@pytest.fixture(autouse=True)
def fixture_transport(request,monkeypatch):
    if request.module.__name__.split(".")[-1] not in {
        "test_case_upload","test_intake","test_support","test_history","test_resilience","test_bailian_runtime"
    }:
        yield
        return
    from app import accounts, api

    def fixture_user(req: Request,authorization: str = Header("")):
        if authorization != "Bearer "+os.environ["AUDIT_API_TOKEN"]:
            raise HTTPException(401)
        review = request.module.__name__.endswith("test_resilience") or req.url.path.endswith("/trace")
        return dict(id="fixture",merchant_id=None,role="reviewer" if review else "merchant")

    if request.module.__name__.endswith("test_bailian_runtime"):
        monkeypatch.setattr(api,"check_case",lambda *_:None)
    api.app.dependency_overrides[accounts.require_access] = fixture_user
    yield
    api.app.dependency_overrides.pop(accounts.require_access)

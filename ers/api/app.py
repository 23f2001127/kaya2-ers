"""FastAPI backend for the dashboard (T6.1, MD §11). Thin routes over `ers.api.service.ProjectAPI`.

Every response body is an Envelope. Unknown ids → 404, bad parameters → 422, anything else → 500 with the error
text (never a stack trace). Writes (run, approve, resolve, ingest) are serialized.
"""

from __future__ import annotations

import os
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ers.api.service import ProjectAPI
from ers.audit.log import set_caller


class ApprovalBody(BaseModel):
    approver: str = Field(min_length=1)
    decision: Literal["APPROVE", "REJECT"]
    idempotency_key: str = Field(min_length=1)
    project_id: str | None = None
    rerun: bool = True


class ResolveBody(BaseModel):
    resolution: str = Field(min_length=1)
    resolver: str = Field(min_length=1)
    dismiss: bool = False
    item_id: str | None = None
    project_id: str | None = None


class DocumentBody(BaseModel):
    text: str = Field(min_length=1)
    sender: str | None = None
    subject: str | None = None
    kind: Literal["EMAIL", "CALL_TRANSCRIPT", "VENDOR_LETTER"] = "EMAIL"


class RunBody(BaseModel):
    profile: Literal["fast", "full"] | None = None


class WhatIfBody(BaseModel):
    overrides: dict[str, float]


def create_app(api: ProjectAPI | None = None) -> FastAPI:
    app = FastAPI(title="FirstPower API (Energization Risk Suite)", version="0.1.0",
                  description="Read models and actions for the FirstPower dashboard. Every body is an Envelope.")
    origins = os.environ.get("ERS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    app.state.api = api
    set_caller(os.environ.get("ERS_CALLER") or "dashboard")

    def svc() -> ProjectAPI:
        if app.state.api is None:
            app.state.api = ProjectAPI(profile=os.environ.get("ERS_API_PROFILE", "fast"))
        return app.state.api

    @app.exception_handler(KeyError)
    async def _not_found(_: Request, exc: KeyError):
        return JSONResponse(status_code=404, content={"detail": str(exc.args[0]) if exc.args else "not found"})

    @app.exception_handler(ValueError)
    async def _bad(_: Request, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/projects")
    def projects():
        return svc().projects()

    @app.get("/projects/{pid}/status")
    def status(pid: str):
        return svc().status(pid)

    @app.get("/projects/{pid}/risk")
    def risk(pid: str, mode: Literal["copula", "independent"] = "copula", as_of: str | None = None):
        return svc().risk(pid, mode, as_of)

    @app.get("/projects/{pid}/timeline")
    def timeline(pid: str):
        return svc().timeline(pid)

    @app.get("/projects/{pid}/items")
    def items(pid: str):
        return svc().items(pid)

    @app.get("/projects/{pid}/items/{item_id}")
    def item(pid: str, item_id: str):
        return svc().item(pid, item_id)

    @app.get("/projects/{pid}/vendors")
    def vendors(pid: str):
        return svc().vendors(pid)

    @app.get("/projects/{pid}/plan")
    def plan(pid: str):
        return svc().plan(pid)

    @app.post("/approvals/{approval_id}")
    def approve(approval_id: str, body: ApprovalBody):
        return svc().approve(approval_id, body.approver, body.decision, body.idempotency_key, body.project_id,
                             body.rerun)

    @app.get("/projects/{pid}/chases")
    def chases(pid: str):
        return svc().chases(pid)

    @app.get("/projects/{pid}/award")
    def award(pid: str, risk_aversion: float = Query(0.0, ge=0.0, le=5.0)):
        return svc().award(pid, risk_aversion)

    @app.get("/projects/{pid}/review-tasks")
    def review_tasks(pid: str, status: Literal["OPEN", "RESOLVED", "DISMISSED", "ALL"] = "OPEN"):
        return svc().review_tasks(pid, status)

    @app.post("/review-tasks/{task_id}/resolve")
    def resolve(task_id: str, body: ResolveBody):
        return svc().resolve(task_id, body.resolution, body.resolver, body.dismiss, body.item_id, body.project_id)

    @app.get("/projects/{pid}/audit")
    def audit(pid: str, limit: int = Query(200, ge=1, le=5000)):
        return svc().audit(pid, limit)

    @app.get("/documents/{doc_id}")
    def document(doc_id: str, project_id: str | None = None):
        return svc().document(doc_id, project_id)

    @app.post("/projects/{pid}/run")
    def run(pid: str, body: RunBody | None = None):
        return svc().run_now(pid, body.profile if body else None)

    @app.post("/projects/{pid}/documents")
    def ingest(pid: str, body: DocumentBody):
        return svc().ingest(pid, body.text, body.sender, body.subject, body.kind)

    @app.post("/projects/{pid}/what-if")
    def what_if(pid: str, body: WhatIfBody):
        if not body.overrides:
            raise HTTPException(422, "overrides must name at least one item")
        return svc().what_if(pid, body.overrides)

    return app


app = create_app()

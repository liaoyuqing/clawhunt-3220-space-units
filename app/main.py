"""FastAPI application factory for the space-unit service."""
from __future__ import annotations

from fastapi import FastAPI

from app.api import router as space_units_router
from app.errors import install_error_handlers


def create_app() -> FastAPI:
    """Build the ASGI app; routers stay importable without a database."""
    app = FastAPI(
        title="Member Space Platform - Space Units API",
        version="1.0.0",
        description=(
            "S2-SPACE-004 空间单元增删改查接口：筛选分页、实时工位占用、"
            "有效租约停用保护、基于 S2-IAM 接口桩的角色权限。"
        ),
    )
    install_error_handlers(app)
    app.include_router(space_units_router)

    @app.get("/healthz", tags=["ops"], summary="Liveness probe")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()

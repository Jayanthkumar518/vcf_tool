import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from app.handler.dependencies import verify_active_user
from app.service import civic_service

router = APIRouter(prefix="/civic", tags=["CIViC Clinical"])


@router.get("/gene/{symbol}")
async def lookup_civic_gene_endpoint(
    symbol: str,
    current_user: dict = Depends(verify_active_user),
):
    async with httpx.AsyncClient() as client:
        result, error_msg = await civic_service.fetch_civic_gene_info(client, symbol)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=error_msg or f"Gene '{symbol}' not found in CIViC.",
        )
    return result
from typing import Annotated, Any

from fastapi import APIRouter, Body

from ..errors import ApiError
from ..security import PrincipalDependency

router = APIRouter(prefix="/v1/vega", tags=["已退役的腾讯云点播接口"])


@router.post("/{action}")
async def resources(action: str, principal: PrincipalDependency,
                    raw: Annotated[dict[str, Any], Body()]):
    raise ApiError("腾讯云点播渠道已退役；素材与活体接口不再提供", 410, "legacy_vod_retired")

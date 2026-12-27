from pydantic import BaseModel, ConfigDict


class RoleMatrixItemResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    code: str
    name: str
    description: str
    permissions: list[str]


class PermissionMatrixResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    roles: list[RoleMatrixItemResponse]

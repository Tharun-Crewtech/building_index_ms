from __future__ import annotations

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field


class CreateOrganizationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class PatchOrganizationRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)


class CreateBuildingRequest(BaseModel):
    organizationId: str
    name: str
    pincode: str | None = None
    timezone: str
    address: str
    buildingType: str
    state: str | None = Field(default=None, min_length=1, max_length=100)
    city: str | None = Field(default=None, min_length=1, max_length=100)


class PatchBuildingRequest(BaseModel):
    organizationId: str | None = None
    name: str | None = None
    pincode: str | None = None
    lifecycleState: str | None = None
    timezone: str | None = None
    buildingType: str | None = None
    address: str | None = None
    state: str | None = None
    city: str | None = None
    propertyDisplayType: str | None = None
    facilityCount: int | None = None
    parkingSlotTotal: int | None = None
    setupComplete: bool | None = None
    isActive: bool | None = None
    numberOfFloors: int | None = Field(default=None, ge=0)
    numberOfGates: int | None = Field(default=None, ge=0)
    parkingLevels: list[str] | None = None
    twoWheelerParking: int | None = Field(default=None, ge=0)
    fourWheelerParking: int | None = Field(default=None, ge=0)
    floorName: str | None = Field(default=None, min_length=1, max_length=200)
    totalArea: float | None = Field(default=None, ge=0)


class PostFirstBuildingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=200, alias="Building Name")
    location: str = Field(
        min_length=1,
        max_length=300,
        validation_alias=AliasChoices("location", "Location", "address"),
    )


class CreateSpaceRequest(BaseModel):
    floorId: str | None = None
    floorName: str | None = None
    blockId: str | None = None
    spaceCode: str | None = None
    label: str
    areaSqft: float | None = None
    kind: str


class PatchSpaceRequest(BaseModel):
    floorId: str | None = None
    floorName: str | None = None
    blockId: str | None = None
    spaceCode: str | None = None
    label: str | None = None
    areaSqft: float | None = None
    kind: str | None = None
    archivedAt: str | None = None


class BulkUpsertSpacesRequest(BaseModel):
    items: list[dict[str, Any]]


class CreateTenantRequest(BaseModel):
    legalName: str
    primaryContactEmail: EmailStr | None = None
    requestedSpaceIds: list[str]


class PatchTenantRequest(BaseModel):
    expectedVersion: int
    legalName: str | None = None
    primaryContactEmail: EmailStr | None = None
    spaceAllocations: list[dict[str, Any]] | None = None


class TenantTransitionRequest(BaseModel):
    command: str
    reason: str | None = None


class ParkingAllocateRequest(BaseModel):
    expectedVersion: int
    tenantId: str
    zoneId: str
    deltaSlots: int = Field(ge=1)


class ParkingReleaseRequest(BaseModel):
    expectedVersion: int
    tenantId: str
    zoneId: str
    releaseSlots: int = Field(ge=1)

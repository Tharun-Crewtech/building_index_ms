-- Module 1 — Building Index (PostgreSQL 14+ suggested)
-- Tenant column: saas_tenant_id = customer workspace from SaaS JWT / routing (not the commercial "building_tenant" rows below).

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------------------
-- Organizations (Property Ops registry)
-- ---------------------------------------------------------------------------
CREATE TABLE org_organization (
  saas_tenant_id UUID NOT NULL,
  id VARCHAR(128) NOT NULL,
  name TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (saas_tenant_id, id)
);

CREATE INDEX idx_org_organization_tenant ON org_organization (saas_tenant_id);

-- ---------------------------------------------------------------------------
-- Building shell (PATCH /buildings)
-- ---------------------------------------------------------------------------
CREATE TABLE bld_building (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  saas_tenant_id UUID NOT NULL,
  organization_id VARCHAR(128) NOT NULL,
  name TEXT NOT NULL,
  pincode VARCHAR(32),
  lifecycle_state TEXT NOT NULL DEFAULT 'CONFIGURATION',
  config_version BIGINT NOT NULL DEFAULT 0,
  timezone TEXT NOT NULL,
  building_type TEXT NOT NULL CHECK (building_type IN ('SINGLE_BLOCK', 'MULTI_BLOCK')),
  address TEXT,
  state TEXT,
  city TEXT,
  property_display_type TEXT,
  facility_count INT,
  parking_slot_total INT,
  number_of_floors INT,
  number_of_gates INT,
  parking_levels JSONB,
  two_wheeler_parking INT,
  four_wheeler_parking INT,
  floor_name TEXT,
  total_area DOUBLE PRECISION,
  setup_complete BOOLEAN NOT NULL DEFAULT false,
  is_active BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_bld_organization
    FOREIGN KEY (saas_tenant_id, organization_id)
    REFERENCES org_organization (saas_tenant_id, id)
);

CREATE INDEX idx_bld_building_tenant_org ON bld_building (saas_tenant_id, organization_id);

-- Keep updated_at fresh on changes
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = CURRENT_TIMESTAMP;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS set_updated_at ON bld_building;
CREATE TRIGGER set_updated_at
BEFORE UPDATE ON bld_building
FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

-- ---------------------------------------------------------------------------
-- Migration safety for existing databases
-- - Rename bld_building.code -> bld_building.pincode when needed
-- - Add bld_building.address when missing
-- ---------------------------------------------------------------------------
DO $$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'bld_building'
      AND column_name = 'code'
  ) AND NOT EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'bld_building'
      AND column_name = 'pincode'
  ) THEN
    ALTER TABLE bld_building RENAME COLUMN code TO pincode;
  END IF;
END $$;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS address TEXT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS state TEXT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS city TEXT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS number_of_floors INT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS number_of_gates INT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS parking_levels JSONB;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS two_wheeler_parking INT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS four_wheeler_parking INT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS floor_name TEXT;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS total_area DOUBLE PRECISION;

ALTER TABLE bld_building
  ALTER COLUMN created_at SET DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE bld_building
  ALTER COLUMN updated_at SET DEFAULT CURRENT_TIMESTAMP;

-- ---------------------------------------------------------------------------
-- Building config blob (GET/PUT …/config ; optimistic If-Match = config_version on bld_building)
-- Align response body shape with BuildingConfigReadPayload / BuildingConfigPayload
-- ---------------------------------------------------------------------------
CREATE TABLE bld_building_config (
  building_id UUID NOT NULL PRIMARY KEY REFERENCES bld_building (id) ON DELETE CASCADE,
  saas_tenant_id UUID NOT NULL,
  payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_bld_building_config_tenant ON bld_building_config (saas_tenant_id);

-- ---------------------------------------------------------------------------
-- API users for login
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_user (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email TEXT NOT NULL UNIQUE,
  password TEXT NOT NULL,
  saas_tenant_id UUID NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO app_user (email, password, saas_tenant_id)
VALUES ('admin@buildingindex.local', 'admin123', '00000000-0000-0000-0000-000000000001')
ON CONFLICT (email) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Space catalog (CRUD / bulk-upsert ; soft-archive)
-- ---------------------------------------------------------------------------
CREATE TABLE bld_space (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  building_id UUID NOT NULL REFERENCES bld_building (id) ON DELETE CASCADE,
  saas_tenant_id UUID NOT NULL,
  floor_id UUID,
  floor_name TEXT,
  block_id VARCHAR(128),
  space_code TEXT,
  label TEXT NOT NULL,
  area_sqft DOUBLE PRECISION,
  kind TEXT NOT NULL,
  archived_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_bld_space_building_floor ON bld_space (building_id, floor_name) WHERE archived_at IS NULL;
CREATE INDEX idx_bld_space_building_block ON bld_space (building_id, block_id) WHERE archived_at IS NULL;

-- ---------------------------------------------------------------------------
-- Wizard draft (single active draft per building; optional etag for If-Match)
-- ---------------------------------------------------------------------------
CREATE TABLE bld_building_setup_draft (
  building_id UUID NOT NULL PRIMARY KEY REFERENCES bld_building (id) ON DELETE CASCADE,
  saas_tenant_id UUID NOT NULL,
  draft_json JSONB NOT NULL,
  etag TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Commercial / occupancy tenants (nested under building in API paths)
-- ---------------------------------------------------------------------------
CREATE TABLE bld_occ_tenant (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  building_id UUID NOT NULL REFERENCES bld_building (id) ON DELETE CASCADE,
  saas_tenant_id UUID NOT NULL,
  legal_name TEXT NOT NULL,
  primary_contact_email TEXT,
  onboarding_state TEXT NOT NULL DEFAULT 'DRAFT',
  optimistic_version BIGINT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_occ_tenant_building ON bld_occ_tenant (building_id);

CREATE TABLE bld_occ_tenant_space_allocation (
  tenant_id UUID NOT NULL REFERENCES bld_occ_tenant (id) ON DELETE CASCADE,
  space_id UUID NOT NULL REFERENCES bld_space (id) ON DELETE RESTRICT,
  effective_from DATE NOT NULL,
  effective_to DATE,
  PRIMARY KEY (tenant_id, space_id, effective_from)
);

-- ---------------------------------------------------------------------------
-- Parking entitlement rows — one optimistic version per (building, occupancy tenant)
-- breakdown stored as JSON array matching API "breakdown" items
-- ---------------------------------------------------------------------------
CREATE TABLE bld_parking_entitlement (
  building_id UUID NOT NULL REFERENCES bld_building (id) ON DELETE CASCADE,
  occupancy_tenant_id UUID NOT NULL REFERENCES bld_occ_tenant (id) ON DELETE CASCADE,
  saas_tenant_id UUID NOT NULL,
  allocated_slots BIGINT NOT NULL DEFAULT 0,
  breakdown_json JSONB NOT NULL DEFAULT '[]'::jsonb,
  optimistic_version BIGINT NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (building_id, occupancy_tenant_id)
);

-- ---------------------------------------------------------------------------
-- Idempotency ledger (recommended for mutations marked **R** in OpenAPI)
-- ---------------------------------------------------------------------------
CREATE TABLE api_idempotency_key (
  saas_tenant_id UUID NOT NULL,
  principal_sub TEXT NOT NULL,
  route_key TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  locked_until TIMESTAMPTZ,
  response_http_status INT,
  response_headers_json JSONB,
  response_body_json JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (saas_tenant_id, principal_sub, route_key, idempotency_key)
);

COMMIT;

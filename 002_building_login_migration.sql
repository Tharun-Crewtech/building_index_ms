BEGIN;

ALTER TABLE bld_building
  ADD COLUMN IF NOT EXISTS number_of_floors INT,
  ADD COLUMN IF NOT EXISTS number_of_gates INT,
  ADD COLUMN IF NOT EXISTS parking_levels JSONB,
  ADD COLUMN IF NOT EXISTS two_wheeler_parking INT,
  ADD COLUMN IF NOT EXISTS four_wheeler_parking INT,
  ADD COLUMN IF NOT EXISTS floor_name TEXT,
  ADD COLUMN IF NOT EXISTS total_area DOUBLE PRECISION;

ALTER TABLE bld_building
  ALTER COLUMN created_at SET DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE bld_building
  ALTER COLUMN updated_at SET DEFAULT CURRENT_TIMESTAMP;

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

COMMIT;

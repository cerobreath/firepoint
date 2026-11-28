CREATE TABLE surface_cells (
    h3          text PRIMARY KEY,
    p           double precision NOT NULL CHECK (p BETWEEN 0 AND 1),
    per_sensor  jsonb NOT NULL,
    geom        geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX surface_cells_geom_gix ON surface_cells USING gist (geom);
CREATE INDEX surface_cells_p_ix ON surface_cells (p DESC);

CREATE TABLE surface_meta (
    id           integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    version      bigint NOT NULL,
    res          integer NOT NULL,
    cell_area_m2 double precision NOT NULL,
    cells        integer NOT NULL,
    evidence     integer NOT NULL,
    seconds      double precision NOT NULL,
    computed_at  timestamptz NOT NULL DEFAULT now()
);

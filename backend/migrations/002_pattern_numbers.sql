-- Stable pattern numbers carried across retrained observation versions.
CREATE TABLE pattern_numbers (
    number integer PRIMARY KEY CHECK (number > 0),
    status text NOT NULL DEFAULT 'in_use' CHECK (status IN ('in_use', 'retired')),
    run_id uuid REFERENCES runs(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE pattern_handoffs (
    run_id uuid PRIMARY KEY REFERENCES runs(id),
    sequence bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    previous_run_id uuid REFERENCES runs(id),
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object'),
    snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX pattern_handoffs_sequence ON pattern_handoffs (sequence DESC);

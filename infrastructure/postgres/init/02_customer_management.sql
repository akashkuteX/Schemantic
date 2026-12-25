BEGIN;

-- Create application schemas
CREATE SCHEMA IF NOT EXISTS business;
CREATE SCHEMA IF NOT EXISTS semantic;
CREATE SCHEMA IF NOT EXISTS audit;


-- Customer segments
CREATE TABLE business.customer_segments (
    segment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    segment_name VARCHAR(50) NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- Customers
CREATE TABLE business.customers (
    customer_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    segment_id BIGINT NOT NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    email VARCHAR(254) NOT NULL UNIQUE,
    phone VARCHAR(25),
    date_of_birth DATE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_customers_segment
        FOREIGN KEY (segment_id)
        REFERENCES business.customer_segments(segment_id)
        ON DELETE RESTRICT
);


-- Customer addresses
CREATE TABLE business.addresses (
    address_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    address_line_1 VARCHAR(255) NOT NULL,
    address_line_2 VARCHAR(255),
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100),
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL,
    is_default_shipping BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_addresses_customer
        FOREIGN KEY (customer_id)
        REFERENCES business.customers(customer_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_country_code
        CHECK (country_code ~ '^[A-Z]{2}$')
);


-- Foreign key indexes
CREATE INDEX idx_customers_segment_id
    ON business.customers(segment_id);

CREATE INDEX idx_addresses_customer_id
    ON business.addresses(customer_id);


-- Allow at most one default shipping address per customer
CREATE UNIQUE INDEX uq_customer_default_shipping
    ON business.addresses(customer_id)
    WHERE is_default_shipping = TRUE;


-- Automatically maintain updated_at
CREATE OR REPLACE FUNCTION business.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_customers_updated_at
BEFORE UPDATE ON business.customers
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_addresses_updated_at
BEFORE UPDATE ON business.addresses
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


-- Initial reference data
INSERT INTO business.customer_segments (
    segment_name,
    description
)
VALUES
    ('Regular', 'Standard customers'),
    ('Premium', 'Premium membership customers'),
    ('VIP', 'High-value customers'),
    ('Enterprise', 'Business customers');

COMMIT;
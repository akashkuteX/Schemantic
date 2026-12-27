BEGIN;

-- Shipment status
CREATE TYPE business.shipment_status AS ENUM (
    'pending',
    'shipped',
    'in_transit',
    'delivered',
    'delivery_failed',
    'cancelled'
);


-- Shipping carriers
CREATE TABLE business.carriers (
    carrier_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    carrier_code VARCHAR(30) NOT NULL UNIQUE,
    carrier_name VARCHAR(150) NOT NULL,
    website VARCHAR(500),
    contact_phone VARCHAR(25),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- Shipments
CREATE TABLE business.shipments (
    shipment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL,
    warehouse_id BIGINT NOT NULL,
    carrier_id BIGINT NOT NULL,

    shipment_number VARCHAR(50) NOT NULL UNIQUE,
    tracking_number VARCHAR(150),
    shipping_method VARCHAR(30) NOT NULL,
    status business.shipment_status NOT NULL DEFAULT 'pending',
    shipping_cost NUMERIC(12, 2) NOT NULL DEFAULT 0,

    promised_delivery_at TIMESTAMPTZ NOT NULL,
    shipped_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_shipment_order
        FOREIGN KEY (order_id)
        REFERENCES business.orders(order_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_shipment_warehouse
        FOREIGN KEY (warehouse_id)
        REFERENCES business.warehouses(warehouse_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_shipment_carrier
        FOREIGN KEY (carrier_id)
        REFERENCES business.carriers(carrier_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_carrier_tracking
        UNIQUE (carrier_id, tracking_number),

    CONSTRAINT chk_shipping_method
        CHECK (shipping_method IN (
            'standard',
            'express',
            'overnight'
        )),

    CONSTRAINT chk_shipment_cost
        CHECK (shipping_cost >= 0),

    CONSTRAINT chk_promised_delivery
        CHECK (promised_delivery_at >= created_at),

    CONSTRAINT chk_shipped_at
        CHECK (shipped_at >= created_at),

    CONSTRAINT chk_delivered_at
        CHECK (delivered_at >= shipped_at),

    CONSTRAINT chk_shipment_status_timestamps
        CHECK (
            (
                status IN ('pending', 'cancelled')
                AND shipped_at IS NULL
                AND delivered_at IS NULL
            )
            OR
            (
                status IN ('shipped', 'in_transit', 'delivery_failed')
                AND shipped_at IS NOT NULL
                AND delivered_at IS NULL
                AND tracking_number IS NOT NULL
            )
            OR
            (
                status = 'delivered'
                AND shipped_at IS NOT NULL
                AND delivered_at IS NOT NULL
                AND tracking_number IS NOT NULL
            )
        )
);


-- Indexes
CREATE INDEX idx_shipments_order_id
    ON business.shipments(order_id);

CREATE INDEX idx_shipments_warehouse_id
    ON business.shipments(warehouse_id);

CREATE INDEX idx_shipments_carrier_status
    ON business.shipments(carrier_id, status);

CREATE INDEX idx_shipments_delivered_at
    ON business.shipments(delivered_at);

CREATE INDEX idx_shipments_promised_delivery
    ON business.shipments(promised_delivery_at);


-- Maintain timestamps
CREATE TRIGGER trg_carriers_updated_at
BEFORE UPDATE ON business.carriers
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_shipments_updated_at
BEFORE UPDATE ON business.shipments
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


-- Initial reference data
INSERT INTO business.carriers (
    carrier_code,
    carrier_name
)
VALUES
    ('UPS', 'United Parcel Service'),
    ('FEDEX', 'FedEx'),
    ('USPS', 'United States Postal Service'),
    ('DHL', 'DHL Express');

COMMIT;
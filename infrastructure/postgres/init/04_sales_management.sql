BEGIN;

-- Order status enumeration
CREATE TYPE business.order_status AS ENUM (
    'pending',
    'confirmed',
    'processing',
    'shipped',
    'delivered',
    'cancelled'
);


-- Orders
CREATE TABLE business.orders (
    order_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id BIGINT NOT NULL,
    order_number VARCHAR(50) NOT NULL UNIQUE,
    status business.order_status NOT NULL DEFAULT 'pending',

    ordered_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status_changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    shipping_fee NUMERIC(12, 2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,

    -- Historical shipping address snapshot
    shipping_address_line_1 VARCHAR(255) NOT NULL,
    shipping_address_line_2 VARCHAR(255),
    shipping_city VARCHAR(100) NOT NULL,
    shipping_state VARCHAR(100),
    shipping_postal_code VARCHAR(20) NOT NULL,
    shipping_country_code CHAR(2) NOT NULL,

    CONSTRAINT fk_order_customer
        FOREIGN KEY (customer_id)
        REFERENCES business.customers(customer_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_shipping_fee
        CHECK (shipping_fee >= 0),

    CONSTRAINT chk_tax_amount
        CHECK (tax_amount >= 0),

    CONSTRAINT chk_shipping_country
        CHECK (shipping_country_code ~ '^[A-Z]{2}$'),

    CONSTRAINT chk_status_changed_at
        CHECK (status_changed_at >= ordered_at)
);


-- Order items
CREATE TABLE business.order_items (
    order_item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    quantity INTEGER NOT NULL,

    -- Historical pricing snapshots
    unit_price NUMERIC(12, 2) NOT NULL,
    unit_cost NUMERIC(12, 2) NOT NULL,
    discount_amount NUMERIC(22, 2) NOT NULL DEFAULT 0,

    line_total NUMERIC(22, 2)
        GENERATED ALWAYS AS (
            quantity * unit_price - discount_amount
        ) STORED,

    line_cost NUMERIC(22, 2)
        GENERATED ALWAYS AS (
            quantity * unit_cost
        ) STORED,

    CONSTRAINT fk_order_item_order
        FOREIGN KEY (order_id)
        REFERENCES business.orders(order_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_order_item_product
        FOREIGN KEY (product_id)
        REFERENCES business.products(product_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_order_item_quantity
        CHECK (quantity > 0),

    CONSTRAINT chk_order_item_price
        CHECK (unit_price >= 0),

    CONSTRAINT chk_order_item_cost
        CHECK (unit_cost >= 0),

    CONSTRAINT chk_order_item_discount
        CHECK (
            discount_amount >= 0
            AND discount_amount <= quantity * unit_price
        )
);


-- Order status history
CREATE TABLE business.order_status_history (
    history_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL,
    previous_status business.order_status,
    new_status business.order_status NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_status_history_order
        FOREIGN KEY (order_id)
        REFERENCES business.orders(order_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_status_change
        CHECK (previous_status <> new_status)
);


-- Indexes
CREATE INDEX idx_orders_customer_date
    ON business.orders(customer_id, ordered_at);

CREATE INDEX idx_orders_ordered_at
    ON business.orders(ordered_at);

CREATE INDEX idx_order_items_order_id
    ON business.order_items(order_id);

CREATE INDEX idx_order_items_product_id
    ON business.order_items(product_id);

CREATE INDEX idx_order_history_order_date
    ON business.order_status_history(order_id, changed_at);


-- Maintain order updated_at
CREATE TRIGGER trg_orders_updated_at
BEFORE UPDATE ON business.orders
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


-- Maintain status change timestamp
CREATE FUNCTION business.prepare_order_status_change()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN

        IF NEW.status_changed_at = OLD.status_changed_at THEN
            NEW.status_changed_at = statement_timestamp();
        END IF;

        IF NEW.status_changed_at < OLD.status_changed_at THEN
            RAISE EXCEPTION
                'Status change timestamp cannot move backwards';
        END IF;

    ELSIF NEW.status_changed_at IS DISTINCT FROM OLD.status_changed_at THEN
        RAISE EXCEPTION
            'Status timestamp cannot change without a status change';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_prepare_order_status_change
BEFORE UPDATE ON business.orders
FOR EACH ROW
EXECUTE FUNCTION business.prepare_order_status_change();


-- Automatically record order status history
CREATE FUNCTION business.record_order_status()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO business.order_status_history (
            order_id,
            previous_status,
            new_status,
            changed_at
        )
        VALUES (
            NEW.order_id,
            NULL,
            NEW.status,
            NEW.status_changed_at
        );

    ELSIF OLD.status IS DISTINCT FROM NEW.status THEN
        INSERT INTO business.order_status_history (
            order_id,
            previous_status,
            new_status,
            changed_at
        )
        VALUES (
            NEW.order_id,
            OLD.status,
            NEW.status,
            NEW.status_changed_at
        );
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_record_order_status
AFTER INSERT OR UPDATE OF status
ON business.orders
FOR EACH ROW
EXECUTE FUNCTION business.record_order_status();

COMMIT;
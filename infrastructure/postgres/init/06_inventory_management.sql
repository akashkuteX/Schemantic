BEGIN;

-- Inventory movement types
CREATE TYPE business.inventory_movement_type AS ENUM (
    'restock',
    'sale',
    'customer_return',
    'supplier_return',
    'transfer_in',
    'transfer_out',
    'adjustment_in',
    'adjustment_out'
);


-- Warehouses
CREATE TABLE business.warehouses (
    warehouse_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    warehouse_code VARCHAR(30) NOT NULL UNIQUE,
    warehouse_name VARCHAR(150) NOT NULL,
    address_line_1 VARCHAR(255) NOT NULL,
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100),
    postal_code VARCHAR(20) NOT NULL,
    country_code CHAR(2) NOT NULL,
    capacity_units BIGINT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_warehouse_capacity
        CHECK (capacity_units > 0),

    CONSTRAINT chk_warehouse_country
        CHECK (country_code ~ '^[A-Z]{2}$')
);


-- Current inventory balances
CREATE TABLE business.inventory (
    inventory_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    warehouse_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    quantity_on_hand BIGINT NOT NULL DEFAULT 0,
    reorder_level INTEGER NOT NULL DEFAULT 10,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_inventory_warehouse
        FOREIGN KEY (warehouse_id)
        REFERENCES business.warehouses(warehouse_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_inventory_product
        FOREIGN KEY (product_id)
        REFERENCES business.products(product_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_warehouse_product
        UNIQUE (warehouse_id, product_id),

    CONSTRAINT chk_inventory_quantity
        CHECK (quantity_on_hand >= 0),

    CONSTRAINT chk_reorder_level
        CHECK (reorder_level >= 0)
);


-- Inventory movement history
CREATE TABLE business.inventory_movements (
    movement_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    inventory_id BIGINT NOT NULL,
    order_item_id BIGINT,
    movement_reference VARCHAR(100) NOT NULL UNIQUE,
    movement_type business.inventory_movement_type NOT NULL,
    quantity_delta INTEGER NOT NULL,
    transfer_reference VARCHAR(100),
    notes TEXT,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_movement_inventory
        FOREIGN KEY (inventory_id)
        REFERENCES business.inventory(inventory_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_movement_order_item
        FOREIGN KEY (order_item_id)
        REFERENCES business.order_items(order_item_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_movement_direction
        CHECK (
            (
                movement_type IN (
                    'restock',
                    'customer_return',
                    'transfer_in',
                    'adjustment_in'
                )
                AND quantity_delta > 0
            )
            OR
            (
                movement_type IN (
                    'sale',
                    'supplier_return',
                    'transfer_out',
                    'adjustment_out'
                )
                AND quantity_delta < 0
            )
        ),

    CONSTRAINT chk_transfer_reference
        CHECK (
            (movement_type IN ('transfer_in', 'transfer_out'))
            = (transfer_reference IS NOT NULL)
        ),

    CONSTRAINT chk_movement_order_item
        CHECK (
            (movement_type IN ('sale', 'customer_return'))
            = (order_item_id IS NOT NULL)
        ),

    CONSTRAINT uq_transfer_direction
        UNIQUE (transfer_reference, movement_type)
);


-- Indexes
CREATE INDEX idx_inventory_product_id
    ON business.inventory(product_id);

CREATE INDEX idx_movements_inventory_date
    ON business.inventory_movements(inventory_id, occurred_at);

CREATE INDEX idx_movements_order_item
    ON business.inventory_movements(order_item_id);

CREATE INDEX idx_movements_occurred_at
    ON business.inventory_movements(occurred_at);


-- Automatically update inventory balances
CREATE FUNCTION business.apply_inventory_movement()
RETURNS TRIGGER AS $$
DECLARE
    inventory_product_id BIGINT;
BEGIN
    SELECT product_id
    INTO inventory_product_id
    FROM business.inventory
    WHERE inventory_id = NEW.inventory_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Inventory record does not exist';
    END IF;

    -- Validate order item product
    IF NEW.order_item_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM business.order_items
        WHERE order_item_id = NEW.order_item_id
          AND product_id = inventory_product_id
    ) THEN
        RAISE EXCEPTION 'Order item product does not match inventory';
    END IF;

    -- Atomically update stock balance
    UPDATE business.inventory
    SET quantity_on_hand = quantity_on_hand + NEW.quantity_delta
    WHERE inventory_id = NEW.inventory_id
      AND quantity_on_hand + NEW.quantity_delta >= 0;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Insufficient inventory stock';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_apply_inventory_movement
AFTER INSERT ON business.inventory_movements
FOR EACH ROW
EXECUTE FUNCTION business.apply_inventory_movement();


-- Protect historical inventory movements
CREATE FUNCTION business.protect_inventory_movement()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Inventory movements cannot be modified or deleted';
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_protect_inventory_movement
BEFORE UPDATE OR DELETE ON business.inventory_movements
FOR EACH ROW
EXECUTE FUNCTION business.protect_inventory_movement();


-- Maintain timestamps
CREATE TRIGGER trg_warehouses_updated_at
BEFORE UPDATE ON business.warehouses
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_inventory_updated_at
BEFORE UPDATE ON business.inventory
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();

COMMIT;
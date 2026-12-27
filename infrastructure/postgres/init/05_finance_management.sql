BEGIN;

-- Shared transaction status
CREATE TYPE business.transaction_status AS ENUM (
    'pending',
    'succeeded',
    'failed'
);


-- Payments
CREATE TABLE business.payments (
    payment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL,
    payment_method VARCHAR(30) NOT NULL,
    amount NUMERIC(22, 2) NOT NULL,
    status business.transaction_status NOT NULL DEFAULT 'pending',
    provider_reference VARCHAR(150) UNIQUE,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_payment_order
        FOREIGN KEY (order_id)
        REFERENCES business.orders(order_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_payment_amount
        CHECK (amount > 0),

    CONSTRAINT chk_payment_method
        CHECK (payment_method IN (
            'credit_card',
            'debit_card',
            'paypal',
            'bank_transfer',
            'gift_card',
            'cash_on_delivery'
        )),

    CONSTRAINT chk_payment_processed_at
        CHECK (processed_at >= attempted_at),

    CONSTRAINT chk_payment_status_timestamp
        CHECK (
            (status = 'pending' AND processed_at IS NULL)
            OR
            (status <> 'pending' AND processed_at IS NOT NULL)
        )
);


-- Refunds
CREATE TABLE business.refunds (
    refund_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    payment_id BIGINT NOT NULL,
    order_item_id BIGINT,
    amount NUMERIC(22, 2) NOT NULL,
    reason VARCHAR(30) NOT NULL,
    status business.transaction_status NOT NULL DEFAULT 'pending',
    provider_reference VARCHAR(150) UNIQUE,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_refund_payment
        FOREIGN KEY (payment_id)
        REFERENCES business.payments(payment_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_refund_order_item
        FOREIGN KEY (order_item_id)
        REFERENCES business.order_items(order_item_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_refund_amount
        CHECK (amount > 0),

    CONSTRAINT chk_refund_reason
        CHECK (reason IN (
            'product_return',
            'damaged_product',
            'order_cancellation',
            'price_adjustment',
            'duplicate_payment',
            'other'
        )),

    CONSTRAINT chk_refund_processed_at
        CHECK (processed_at >= requested_at),

    CONSTRAINT chk_refund_status_timestamp
        CHECK (
            (status = 'pending' AND processed_at IS NULL)
            OR
            (status <> 'pending' AND processed_at IS NOT NULL)
        )
);


-- Indexes
CREATE INDEX idx_payments_order_id
    ON business.payments(order_id);

CREATE INDEX idx_payments_status_date
    ON business.payments(status, attempted_at);

CREATE INDEX idx_refunds_payment_id
    ON business.refunds(payment_id);

CREATE INDEX idx_refunds_order_item_id
    ON business.refunds(order_item_id);

CREATE INDEX idx_refunds_status_date
    ON business.refunds(status, requested_at);


-- Protect payment integrity
CREATE FUNCTION business.protect_payment()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.amount IS DISTINCT FROM OLD.amount
        OR NEW.order_id IS DISTINCT FROM OLD.order_id THEN
        RAISE EXCEPTION 'Payment amount and order cannot be modified';
    END IF;

    IF OLD.status <> 'pending'
        AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION 'Finalized payment status cannot be modified';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_protect_payment
BEFORE UPDATE ON business.payments
FOR EACH ROW
EXECUTE FUNCTION business.protect_payment();


-- Validate refunds
CREATE FUNCTION business.validate_refund()
RETURNS TRIGGER AS $$
DECLARE
    payment_amount NUMERIC;
    payment_order_id BIGINT;
    payment_status business.transaction_status;
    allocated_amount NUMERIC;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.payment_id IS DISTINCT FROM OLD.payment_id
            OR NEW.amount IS DISTINCT FROM OLD.amount
            OR NEW.order_item_id IS DISTINCT FROM OLD.order_item_id THEN
            RAISE EXCEPTION 'Refund financial details cannot be modified';
        END IF;

        IF OLD.status <> 'pending'
            AND NEW.status IS DISTINCT FROM OLD.status THEN
            RAISE EXCEPTION 'Finalized refund status cannot be modified';
        END IF;
    END IF;

    -- Lock the payment to serialize concurrent refund validation
    SELECT order_id, amount, status
    INTO payment_order_id, payment_amount, payment_status
    FROM business.payments
    WHERE payment_id = NEW.payment_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Payment does not exist';
    END IF;

    IF payment_status <> 'succeeded' THEN
        RAISE EXCEPTION 'Only successful payments can be refunded';
    END IF;

    -- Verify that the refunded item belongs to the same order
    IF NEW.order_item_id IS NOT NULL AND NOT EXISTS (
        SELECT 1
        FROM business.order_items
        WHERE order_item_id = NEW.order_item_id
          AND order_id = payment_order_id
    ) THEN
        RAISE EXCEPTION 'Refund item belongs to a different order';
    END IF;

    -- Pending and successful refunds reserve refundable funds
    IF NEW.status IN ('pending', 'succeeded') THEN
        SELECT COALESCE(SUM(amount), 0)
        INTO allocated_amount
        FROM business.refunds
        WHERE payment_id = NEW.payment_id
          AND refund_id IS DISTINCT FROM NEW.refund_id
          AND status IN ('pending', 'succeeded');

        IF allocated_amount + NEW.amount > payment_amount THEN
            RAISE EXCEPTION 'Refund exceeds available payment balance';
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;


CREATE TRIGGER trg_validate_refund
BEFORE INSERT OR UPDATE ON business.refunds
FOR EACH ROW
EXECUTE FUNCTION business.validate_refund();


-- Maintain timestamps
CREATE TRIGGER trg_payments_updated_at
BEFORE UPDATE ON business.payments
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_refunds_updated_at
BEFORE UPDATE ON business.refunds
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();

COMMIT;
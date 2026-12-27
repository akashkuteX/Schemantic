BEGIN;

-- Marketing campaigns
CREATE TABLE business.campaigns (
    campaign_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_code VARCHAR(50) NOT NULL UNIQUE,
    campaign_name VARCHAR(150) NOT NULL,
    description TEXT,
    channel VARCHAR(30) NOT NULL,
    budget NUMERIC(14, 2) NOT NULL DEFAULT 0,
    actual_spend NUMERIC(14, 2) NOT NULL DEFAULT 0,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_campaign_channel
        CHECK (channel IN (
            'email',
            'paid_search',
            'social_media',
            'affiliate',
            'display',
            'organic'
        )),

    CONSTRAINT chk_campaign_budget
        CHECK (budget >= 0),

    CONSTRAINT chk_campaign_spend
        CHECK (actual_spend >= 0),

    CONSTRAINT chk_campaign_dates
        CHECK (ends_at > starts_at)
);


-- Promotional discounts
CREATE TABLE business.discounts (
    discount_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_id BIGINT,
    discount_code VARCHAR(50) NOT NULL UNIQUE,
    discount_name VARCHAR(150) NOT NULL,
    discount_type VARCHAR(20) NOT NULL,
    discount_value NUMERIC(12, 2) NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_discount_campaign
        FOREIGN KEY (campaign_id)
        REFERENCES business.campaigns(campaign_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_discount_type
        CHECK (discount_type IN (
            'percentage',
            'fixed_amount'
        )),

    CONSTRAINT chk_discount_value
        CHECK (
            (discount_type = 'percentage'
                AND discount_value > 0
                AND discount_value <= 100)
            OR
            (discount_type = 'fixed_amount'
                AND discount_value > 0)
        ),

    CONSTRAINT chk_discount_dates
        CHECK (ends_at > starts_at)
);


-- Product reviews
CREATE TABLE business.product_reviews (
    review_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_item_id BIGINT NOT NULL UNIQUE,
    rating SMALLINT NOT NULL,
    review_title VARCHAR(255),
    review_text TEXT,
    is_published BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_review_order_item
        FOREIGN KEY (order_item_id)
        REFERENCES business.order_items(order_item_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_review_rating
        CHECK (rating BETWEEN 1 AND 5)
);


-- Associate orders with marketing campaigns
ALTER TABLE business.orders
ADD COLUMN campaign_id BIGINT;

ALTER TABLE business.orders
ADD CONSTRAINT fk_order_campaign
    FOREIGN KEY (campaign_id)
    REFERENCES business.campaigns(campaign_id)
    ON DELETE RESTRICT;


-- Associate order items with discounts
ALTER TABLE business.order_items
ADD COLUMN discount_id BIGINT;

ALTER TABLE business.order_items
ADD CONSTRAINT fk_order_item_discount
    FOREIGN KEY (discount_id)
    REFERENCES business.discounts(discount_id)
    ON DELETE RESTRICT;

ALTER TABLE business.order_items
ADD CONSTRAINT chk_applied_discount
    CHECK (discount_id IS NULL OR discount_amount > 0);


-- Indexes
CREATE INDEX idx_campaigns_channel
    ON business.campaigns(channel);

CREATE INDEX idx_discounts_campaign_id
    ON business.discounts(campaign_id);

CREATE INDEX idx_orders_campaign_id
    ON business.orders(campaign_id);

CREATE INDEX idx_order_items_discount_id
    ON business.order_items(discount_id);

CREATE INDEX idx_reviews_created_at
    ON business.product_reviews(created_at);


-- Maintain timestamps
CREATE TRIGGER trg_campaigns_updated_at
BEFORE UPDATE ON business.campaigns
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_discounts_updated_at
BEFORE UPDATE ON business.discounts
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_reviews_updated_at
BEFORE UPDATE ON business.product_reviews
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();

COMMIT;
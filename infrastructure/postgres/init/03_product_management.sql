BEGIN;

-- Product categories
CREATE TABLE business.categories (
    category_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parent_category_id BIGINT,
    category_name VARCHAR(100) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_category_parent
        FOREIGN KEY (parent_category_id)
        REFERENCES business.categories(category_id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_category_sibling
        UNIQUE NULLS NOT DISTINCT (parent_category_id, category_name),

    CONSTRAINT chk_category_self_reference
        CHECK (parent_category_id <> category_id)
);


-- Brands
CREATE TABLE business.brands (
    brand_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    brand_name VARCHAR(150) NOT NULL UNIQUE,
    description TEXT,
    website VARCHAR(500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- Suppliers
CREATE TABLE business.suppliers (
    supplier_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    supplier_name VARCHAR(150) NOT NULL UNIQUE,
    contact_email VARCHAR(254),
    phone VARCHAR(25),
    country_code CHAR(2) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_supplier_country_code
        CHECK (country_code ~ '^[A-Z]{2}$')
);


-- Products
CREATE TABLE business.products (
    product_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id BIGINT NOT NULL,
    brand_id BIGINT NOT NULL,
    supplier_id BIGINT NOT NULL,
    sku VARCHAR(50) NOT NULL UNIQUE,
    product_name VARCHAR(255) NOT NULL,
    description TEXT,
    unit_price NUMERIC(12, 2) NOT NULL,
    unit_cost NUMERIC(12, 2) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_product_category
        FOREIGN KEY (category_id)
        REFERENCES business.categories(category_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_product_brand
        FOREIGN KEY (brand_id)
        REFERENCES business.brands(brand_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_product_supplier
        FOREIGN KEY (supplier_id)
        REFERENCES business.suppliers(supplier_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_product_price
        CHECK (unit_price > 0),

    CONSTRAINT chk_product_cost
        CHECK (unit_cost >= 0)
);


-- Foreign key indexes
CREATE INDEX idx_products_category_id
    ON business.products(category_id);

CREATE INDEX idx_products_brand_id
    ON business.products(brand_id);

CREATE INDEX idx_products_supplier_id
    ON business.products(supplier_id);


-- Automatically maintain updated_at timestamps
CREATE TRIGGER trg_categories_updated_at
BEFORE UPDATE ON business.categories
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_brands_updated_at
BEFORE UPDATE ON business.brands
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_suppliers_updated_at
BEFORE UPDATE ON business.suppliers
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();


CREATE TRIGGER trg_products_updated_at
BEFORE UPDATE ON business.products
FOR EACH ROW
EXECUTE FUNCTION business.set_updated_at();

COMMIT;
-- Run once against canteen_db before starting the updated application.
-- Existing orders are classified as pickup to preserve the previous default.
ALTER TABLE canteen_db.orders
    ADD COLUMN fulfillment_type ENUM('pickup', 'dine_in')
    NOT NULL DEFAULT 'pickup' AFTER status;
